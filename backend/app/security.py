"""Revocable opaque sessions. Only a hash of each random session token is stored."""
import base64
import hashlib
import hmac
import os
import re
import secrets
import time

from fastapi import HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

COOKIE = 'coach_session'
SESSION_SECONDS = 8 * 60 * 60

def password_hash(password: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    return f'pbkdf2_sha256$600000${base64.urlsafe_b64encode(salt).decode()}$'+hashlib.pbkdf2_hmac('sha256', password.encode(), salt, 600000).hex()

def password_matches(password: str, stored: str) -> bool:
    try:
        if stored.startswith('pbkdf2_sha256$'):
            _, rounds, salt, expected = stored.split('$')
            actual = hashlib.pbkdf2_hmac('sha256', password.encode(), base64.urlsafe_b64decode(salt), int(rounds)).hex()
        else:  # Upgrade old local accounts on successful login.
            salt, expected = stored.split('.')
            actual = hashlib.pbkdf2_hmac('sha256', password.encode(), base64.urlsafe_b64decode(salt), 240000).hex()
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError): return False

def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()

class AuthIn(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=10, max_length=200)

    @field_validator('email', mode='before')
    @classmethod
    def normalize_email(cls, value):
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator('email')
    @classmethod
    def valid_email(cls, value):
        value = value.strip().lower()
        if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', value): raise ValueError('Enter a valid email address')
        return value

def install_auth(app, DB, User, LoginSession, AuthAttempt):
    secure = os.getenv('APP_ENV') == 'production'
    dummy_hash = password_hash('dummy-password-for-timing')

    @app.exception_handler(RequestValidationError)
    async def auth_validation_error(request: Request, exc: RequestValidationError):
        if request.url.path not in ('/auth/signup', '/auth/login'):
            return await request_validation_exception_handler(request, exc)
        details = []
        for error in exc.errors():
            location = error.get('loc', ())
            field = location[-1] if location else None
            kind = error.get('type')
            if field == 'password':
                message = {'missing': 'Password is required.', 'string_too_short': 'Password must contain at least 10 characters.',
                           'string_too_long': 'Password must contain no more than 200 characters.'}.get(kind, 'Enter a valid password.')
            elif field == 'email':
                message = 'Email is required.' if kind == 'missing' else 'Enter a valid email address, such as name@example.com.'
            else:
                message = 'Send email and password as a JSON object.'
            # Default validation responses can echo the submitted password via input/ctx.
            details.append({'loc': list(location), 'type': kind, 'msg': message})
        return JSONResponse({'detail': details}, status_code=422, headers={'Cache-Control': 'no-store'})

    def issue_token(user_id):
        token = secrets.token_urlsafe(48)
        with DB() as db:
            db.add(LoginSession(token_hash=digest(token), user_id=user_id, csrf_token=secrets.token_urlsafe(32), expires_at=int(time.time())+SESSION_SECONDS))
            db.commit()
        return token

    def resolve(token):
        with DB() as db:
            session = db.get(LoginSession, digest(token)) if token else None
            if not session or session.expires_at <= time.time() or not db.get(User, session.user_id): return None
            return {'user_id': session.user_id, 'csrf_token': session.csrf_token, 'token_hash': session.token_hash}

    def throttle(request, email):
        # Persistent buckets work across restarts/workers. Do not trust forwarded client-IP headers.
        now = int(time.time()); window = now // 900
        keys = [digest(f'ip:{request.client.host if request.client else "unknown"}:{window}'), digest(f'email:{email}:{window}')]
        with DB() as db:
            for key in keys:
                row = db.get(AuthAttempt, key)
                if row and row.attempts >= 15: raise HTTPException(429, 'Too many attempts. Try again in 15 minutes.')
            for key in keys:
                row = db.get(AuthAttempt, key)
                if row:
                    result=db.execute(update(AuthAttempt).where(AuthAttempt.key==key,AuthAttempt.attempts<15).values(attempts=AuthAttempt.attempts+1))
                    if result.rowcount!=1: raise HTTPException(429,'Too many attempts. Try again in 15 minutes.')
                else: db.add(AuthAttempt(key=key, attempts=1))
            try: db.commit()
            except IntegrityError as exc: raise HTTPException(429,'Concurrent authentication attempt; please retry.') from exc

    def login_response(user, response, request):
        token = issue_token(user.id); session = resolve(token)
        response.set_cookie(COOKIE, token, httponly=True, secure=secure or request.url.scheme=='https', samesite='lax', max_age=SESSION_SECONDS, path='/')
        response.headers['Cache-Control'] = 'no-store'
        return {'user': {'id': user.id, 'email': user.email}, 'csrf_token': session['csrf_token']}

    @app.post('/auth/signup')
    def signup(payload: AuthIn, request: Request, response: Response):
        throttle(request, payload.email)
        with DB() as db:
            if db.scalar(select(User).where(User.email == payload.email)): raise HTTPException(409, 'Account could not be created with these details.')
            user = User(email=payload.email, password_hash=password_hash(payload.password))
            db.add(user)
            try: db.commit()
            except IntegrityError as exc: raise HTTPException(409, 'Account could not be created with these details.') from exc
            return login_response(user, response, request)

    @app.post('/auth/login')
    def login(payload: AuthIn, request: Request, response: Response):
        throttle(request, payload.email)
        with DB() as db:
            user = db.scalar(select(User).where(User.email == payload.email))
            valid = password_matches(payload.password, user.password_hash if user else dummy_hash)
            if not user or not valid: raise HTTPException(401, 'Invalid email or password')
            if not user.password_hash.startswith('pbkdf2_sha256$'):
                user.password_hash = password_hash(payload.password); db.commit()
            return login_response(user, response, request)

    @app.get('/auth/me')
    def me(request: Request, response: Response):
        with DB() as db:
            user = db.get(User, request.state.user_id)
            response.headers['Cache-Control'] = 'no-store'
            return {'user': {'id': user.id, 'email': user.email}, 'csrf_token': request.state.csrf_token}

    @app.post('/auth/logout')
    def logout(request: Request, response: Response):
        with DB() as db:
            session = db.get(LoginSession, request.state.token_hash)
            if session: db.delete(session); db.commit()
        response.delete_cookie(COOKIE, path='/', secure=secure or request.url.scheme=='https', httponly=True, samesite='lax')
        return {'logged_out': True}

    return issue_token, resolve
