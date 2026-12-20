"""Interview practice API. SQLite is the local default; set DATABASE_URL for Postgres."""
from __future__ import annotations

import os
import re
import uuid
import json
import time
from fastapi import Request
from datetime import datetime, timezone
from typing import Optional

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from fastapi.responses import Response
from fastapi.concurrency import run_in_threadpool
from .speech import MAX_AUDIO_BYTES, transcribe_audio, synthesize_question
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, create_engine, func, select, inspect, text, delete, update
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker
from . import agent
from .security import install_auth, COOKIE
import secrets

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./interview_coach.db")
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {})
DB = sessionmaker(engine, expire_on_commit=False)

class Base(DeclarativeBase): pass

class Interview(Base):
    __tablename__ = "interviews"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    owner_id: Mapped[str] = mapped_column(String(36), index=True, default="")
    role: Mapped[str] = mapped_column(String(300), default="")
    consented_at: Mapped[str] = mapped_column(String(40), default='')
    context: Mapped[str] = mapped_column(Text, default="")
    resume_text: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(30), default="setup")
    requirements_json: Mapped[str] = mapped_column(Text, default="[]")
    version: Mapped[int] = mapped_column(Integer, default=0)
    outline_json: Mapped[str] = mapped_column(Text, default="[]")
    current_question_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    turns_used: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    questions: Mapped[list["Question"]] = relationship(back_populates="interview", cascade="all, delete-orphan", order_by="Question.position")

class Question(Base):
    __tablename__ = "questions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    interview_id: Mapped[str] = mapped_column(ForeignKey("interviews.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(20), default="primary")
    requirement_id: Mapped[str] = mapped_column(String(80), default="general")
    source_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    parent_answer_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    interview: Mapped[Interview] = relationship(back_populates="questions")
    answers: Mapped[list["Answer"]] = relationship(back_populates="question", cascade="all, delete-orphan")

class Answer(Base):
    __tablename__ = "answers"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), index=True)
    analysis_json: Mapped[str] = mapped_column(Text, default="{}")
    segments_json: Mapped[str] = mapped_column(Text, default="[]")
    state: Mapped[str] = mapped_column(String(30), default="pending")
    transcript: Mapped[str] = mapped_column(Text)
    feedback: Mapped[str] = mapped_column(Text)
    evidence: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    question: Mapped[Question] = relationship(back_populates="answers")

class Trace(Base):
    __tablename__ = "traces"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    interview_id: Mapped[str] = mapped_column(ForeignKey("interviews.id", ondelete="CASCADE"), index=True)
    event: Mapped[str] = mapped_column(String(60))
    detail: Mapped[str] = mapped_column(Text, default="{}")
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(256))

class LoginSession(Base):
    __tablename__ = "login_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[int] = mapped_column(Integer)

class AuthAttempt(Base):
    __tablename__ = "auth_attempts"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)

Base.metadata.create_all(engine)
# Additive migration for local prototype databases; preserve existing user data.
with engine.begin() as conn:
    additions = {
        'interviews': {'owner_id': "VARCHAR(36) NOT NULL DEFAULT ''", 'requirements_json': "TEXT NOT NULL DEFAULT '[]'", 'version': 'INTEGER NOT NULL DEFAULT 0', 'consented_at': "VARCHAR(40) NOT NULL DEFAULT ''"},
        'questions': {'requirement_id': "VARCHAR(80) NOT NULL DEFAULT 'general'", 'source_ids_json': "TEXT NOT NULL DEFAULT '[]'"},
        'answers': {'analysis_json': "TEXT NOT NULL DEFAULT '{}'", 'segments_json': "TEXT NOT NULL DEFAULT '[]'", 'state': "VARCHAR(30) NOT NULL DEFAULT 'evaluated'"},
    }
    for table, columns in additions.items():
        existing = {c['name'] for c in inspect(conn).get_columns(table)}
        for column, declaration in columns.items():
            if column not in existing: conn.execute(text(f'ALTER TABLE {table} ADD COLUMN {column} {declaration}'))

app = FastAPI(title="Interview Coach API", version="0.2.0")
origins = [o.strip() for o in os.getenv('FRONTEND_ORIGINS', 'https://localhost:3000').split(',')]
issue_token, resolve_token = install_auth(app, DB, User, LoginSession, AuthAttempt)

@app.middleware('http')
async def require_owner(request: Request, call_next):
    if request.method == 'OPTIONS': return await call_next(request)
    path = request.url.path
    if request.url.scheme != 'https' and (path.startswith('/auth/') or path.startswith('/sessions') or path.startswith('/questions/') or path in ('/patterns','/documents/extract')):
        return JSONResponse({'detail': 'HTTPS is required for credentials and private interview data. Use the HTTPS startup commands.'}, status_code=426)
    origin = request.headers.get('origin')
    if request.method not in ('GET', 'HEAD') and origin and origin not in origins:
        return JSONResponse({'detail': 'Origin is not allowed'}, status_code=403)
    public = {'/auth/signup', '/auth/login', '/health', '/docs', '/docs/oauth2-redirect', '/openapi.json', '/redoc'}
    if path in public: return await call_next(request)
    header = request.headers.get('authorization', '')
    bearer = header.startswith('Bearer ')
    session = resolve_token(header[7:] if bearer else request.cookies.get(COOKIE, ''))
    if not session: return JSONResponse({'detail': 'Sign in required'}, status_code=401)
    if not bearer and request.method not in ('GET', 'HEAD'):
        if not secrets.compare_digest(request.headers.get('x-csrf-token', ''), session['csrf_token']):
            return JSONResponse({'detail': 'Invalid CSRF token'}, status_code=403)
    request.state.user_id = session['user_id']
    request.state.csrf_token = session['csrf_token']
    request.state.token_hash = session['token_hash']
    with DB() as db:
        obj = None
        if path.startswith('/sessions/'):
            obj = db.get(Interview, path.split('/')[2])
            if not obj or obj.owner_id != session['user_id']: return JSONResponse({'detail': 'Session not found'}, status_code=404)
        elif path.startswith('/questions/'):
            try:
                q = db.get(Question, int(path.split('/')[2])); obj = db.get(Interview, q.interview_id) if q else None
            except ValueError: pass
            if not obj or obj.owner_id != session['user_id']: return JSONResponse({'detail': 'Question not found'}, status_code=404)
    response = await call_next(request)
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response

# Wrap authorization responses as well, so browsers can read 401/403 responses.
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=True, allow_methods=['GET','POST','PATCH','DELETE','OPTIONS'], allow_headers=['Content-Type','Authorization','X-CSRF-Token'])

class SessionIn(BaseModel):
    role: str = Field(default="", max_length=300)
    context: str = Field(default="", max_length=12000)
    resume_text: str = Field(default="", max_length=24000)
    consent: bool = False

class QuestionIn(BaseModel):
    questions: list[str] = Field(min_length=1, max_length=20)

class SegmentIn(BaseModel):
    start: float = Field(ge=0)
    end: float = Field(ge=0)
    text: str = Field(max_length=1000)

class AnswerIn(BaseModel):
    transcript: str = Field(min_length=1, max_length=10000, pattern=r'\S')
    segments: list[SegmentIn] = Field(default_factory=list,max_length=500)

class OutlineIn(BaseModel):
    questions: list[str] = Field(min_length=1, max_length=20)

def controller_tools(x):
    history = [{'question_id': q.id, 'question': q.text, 'requirement_id': q.requirement_id,
                'answer': a.transcript[:500], 'analysis': {'answer_quality': json.loads(a.analysis_json).get('answer_quality'),
                    'criteria': [{'criterion':c['criterion'],'assessment':c['assessment']} for c in json.loads(a.analysis_json).get('criteria',[])]},
                '_created_at': a.created_at.isoformat()} for q in x.questions for a in q.answers if a.state == 'evaluated']
    history=sorted(history,key=lambda a:a['_created_at'])[-4:]
    for item in history: item.pop('_created_at')
    return agent.InterviewTools(x.role, x.context, x.resume_text, {'requirements': json.loads(x.requirements_json),
        'rubric': agent.RUBRIC, 'history': history, 'coverage': coverage(x),
        'approved_questions': [{'id': q.id, 'text': q.text[:200], 'requirement_id': q.requirement_id} for q in x.questions if q.kind == 'primary']})

def coverage(x):
    return [{'requirement': r, 'answers': sum(a.state == 'evaluated' for q in x.questions if q.requirement_id == r['id'] for a in q.answers),
             'supported_criteria': sum(c['assessment'] == 'supported' for q in x.questions if q.requirement_id == r['id'] for a in q.answers for c in json.loads(a.analysis_json).get('criteria', []))}
            for r in json.loads(x.requirements_json)]

def log_controller(db, x, model, tools):
    for call in model.calls: trace(db, x.id, 'model_call', {**call, 'model': os.getenv('OLLAMA_MODEL','qwen2.5:7b')}, call['duration_ms'])
    for tool in tools.used: trace(db, x.id, 'tool_call', tool)

@app.post('/sessions/{session_id}/outline')
async def generate_outline(session_id: str):
    with DB() as db:
        x = get_interview(db, session_id)
        if x.status not in ('setup','outline_review'): raise HTTPException(409,'An active interview outline cannot be replaced')
        model = agent.Ollama(); tools = controller_tools(x)
        try: plan = await agent.plan_interview(model, tools)
        except agent.AgentUnavailable as exc:
            log_controller(db,x,model,tools); trace(db,x.id,'outline_failed',{'failure_code':exc.code}); db.commit(); raise HTTPException(503,str(exc)) from exc
        for q in list(x.questions): db.delete(q)
        x.questions = [Question(position=i,text=q.text,requirement_id=q.requirement_id,source_ids_json=json.dumps(q.source_ids)) for i,q in enumerate(plan.questions)]
        x.requirements_json=json.dumps([r.model_dump() for r in plan.requirements]); x.outline_json=json.dumps([q.model_dump() for q in plan.questions]); x.status='outline_review'
        log_controller(db,x,model,tools); trace(db,x.id,'outline_generated',{'question_count':len(plan.questions)}); db.commit()
        return {'questions':[q.text for q in plan.questions], 'plan':plan.model_dump(),'source':'ollama','rubric':agent.RUBRIC}

def trace(db, session_id: str, event: str, detail: dict, duration_ms: int = 0):
    db.add(Trace(interview_id=session_id,event=event,detail=json.dumps(detail),duration_ms=duration_ms))

def get_interview(db, interview_id: str) -> Interview:
    item = db.get(Interview, interview_id)
    if not item: raise HTTPException(404, "Interview not found")
    return item

@app.get("/health")
def health(): return {"status": "ok", "database": "connected", "outline_planner": agent.OUTLINE_PLANNER_VERSION}

@app.post('/questions/{question_id}/speech')
async def question_speech(question_id: int):
    with DB() as db:
        question = db.get(Question, question_id)
        if not question: raise HTTPException(404, 'Question not found')
        text = question.text
    try:
        audio = await synthesize_question(text)
        return Response(audio, media_type='audio/mpeg', headers={'Cache-Control': 'no-store'})
    except Exception as exc:
        raise HTTPException(503, 'Question audio unavailable. Retry or read the displayed question.') from exc

@app.post('/questions/{question_id}/transcribe')
async def transcribe_answer(question_id: int, file: UploadFile = File(...)):
    with DB() as db:
        question = db.get(Question, question_id)
        if not question: raise HTTPException(404, 'Question not found')
        interview = db.get(Interview, question.interview_id)
        if interview.current_question_id != question_id: raise HTTPException(409, 'Question is not active')
    data = await file.read(MAX_AUDIO_BYTES + 1)
    await file.close()
    if len(data) > MAX_AUDIO_BYTES: raise HTTPException(413, 'Recording exceeds 15 MB')
    if not data: raise HTTPException(422, 'Recording is empty')
    try: return await run_in_threadpool(transcribe_audio, data)
    except ValueError as exc: raise HTTPException(422, str(exc)) from exc
    except Exception as exc: raise HTTPException(503, 'Transcription unavailable. Retry the recording or type your answer.') from exc

@app.post("/sessions")
def create_session(payload: SessionIn, request: Request):
    if not payload.consent: raise HTTPException(422,'Consent to session storage is required')
    with DB() as db:
        item = Interview(owner_id=request.state.user_id, role=payload.role, context=payload.context, resume_text=payload.resume_text,consented_at=datetime.now(timezone.utc).isoformat())
        db.add(item); db.commit(); db.refresh(item)
        return {"id": item.id, "status": item.status, "created_at": item.created_at}

@app.get("/sessions")
def list_sessions(request: Request):
    with DB() as db:
        items = db.scalars(select(Interview).where(Interview.owner_id==request.state.user_id).order_by(Interview.created_at.desc())).all()
        return [{"id": x.id, "role": x.role, "status": x.status, "created_at": x.created_at, "answer_count": sum(len(q.answers) for q in x.questions)} for x in items]

@app.get("/sessions/{session_id}")
def read_session(session_id: str):
    with DB() as db:
        x = get_interview(db, session_id)
        return {"id": x.id, "role": x.role, "context": x.context, "status": x.status,"consented_at":x.consented_at, "current_question_id":x.current_question_id,"requirements":json.loads(x.requirements_json),"sources":[p.model_dump() for p in controller_tools(x).role+controller_tools(x).resume],"coverage":coverage(x),"rubric":agent.RUBRIC,"questions": [{"id": q.id, "position": q.position, "text": q.text, "kind": q.kind,"requirement_id":q.requirement_id,"source_ids":json.loads(q.source_ids_json),"answers": [{"id": a.id, "transcript": a.transcript, "feedback": a.feedback, "evidence": a.evidence,"state":a.state,"analysis":json.loads(a.analysis_json),"segments":json.loads(a.segments_json)} for a in q.answers]} for q in x.questions]}

@app.delete("/sessions/{session_id}")
def delete_session(session_id: str):
    with DB() as db:
        x = get_interview(db, session_id); db.execute(delete(Trace).where(Trace.interview_id==x.id)); db.delete(x); db.commit(); return {"deleted": True}

@app.post("/sessions/{session_id}/questions")
def create_questions(session_id: str, payload: OutlineIn):
    with DB() as db:
        x = get_interview(db, session_id)
        if x.status != 'outline_review': raise HTTPException(409,'Generate and review an outline first')
        original=list(x.questions)
        if len(payload.questions)!=len(original) or any(not t.strip() for t in payload.questions): raise HTTPException(422,'Retain the skill coverage of the generated outline')
        for q, edited in zip(original,payload.questions): q.text=edited[:500]
        x.outline_json = json.dumps(payload.questions); x.status = "ready"; trace(db, x.id, "outline_approved", {"question_count": len(payload.questions)}); db.commit()
        return {"questions": [{"id": q.id, "position": q.position, "text": q.text} for q in x.questions]}

def question_payload(q):
    return {'id':q.id,'question_id':q.id,'question':q.text,'text':q.text,'kind':q.kind,'requirement_id':q.requirement_id}

@app.post('/sessions/{session_id}/next')
async def next_question(session_id: str):
    with DB() as db:
        x=get_interview(db,session_id)
        if x.status == 'complete': return {'complete':True}
        if x.status not in ('ready','interviewing','evaluation_pending'): raise HTTPException(409,'Review and approve the outline first')
        if x.status == 'evaluation_pending': raise HTTPException(409,'Retry evaluation of the saved answer before continuing')
        if x.current_question_id:
            active=db.get(Question,x.current_question_id)
            if active and not active.answers: return {**question_payload(active),'resumed':True}
        eligible=[q for q in x.questions if not q.answers]
        if not eligible:
            x.status='complete'; x.current_question_id=None; trace(db,x.id,'completed',{'turns':x.turns_used}); db.commit(); return {'complete':True}
        followups=[q for q in eligible if q.kind=='followup']
        if followups: selected=followups[0]
        else:
            model=agent.Ollama();tools=controller_tools(x)
            try: selected_id=await agent.select_question(model,tools,[{'id':q.id,'text':q.text,'requirement_id':q.requirement_id} for q in eligible])
            except agent.AgentUnavailable as exc:
                log_controller(db,x,model,tools);db.commit();raise HTTPException(503,str(exc)) from exc
            selected=next(q for q in eligible if q.id==selected_id);log_controller(db,x,model,tools)
        claimed=db.execute(update(Interview).where(Interview.id==x.id,Interview.version==x.version).values(current_question_id=selected.id,status='interviewing',version=x.version+1))
        if claimed.rowcount!=1: db.rollback();raise HTTPException(409,'Session changed while selecting a question; retry')
        trace(db,x.id,'question_selected',{'question_id':selected.id,'requirement_id':selected.requirement_id});db.commit()
        return {**question_payload(selected),'source':'ollama' if not followups else 'approved_followup'}

@app.post('/questions/{question_id}/answers')
async def submit_answer(question_id: int, payload: AnswerIn):
    # Serialize competing answer submissions through a conditional database checkpoint.
    with DB() as db:
        q=db.get(Question,question_id)
        if not q: raise HTTPException(404,'Question not found')
        x=get_interview(db,q.interview_id)
        existing=q.answers[0] if q.answers else None
        if existing:
            if existing.transcript != payload.transcript: raise HTTPException(409,'Answer already saved. Use correction endpoint to revise it.')
            if existing.state=='evaluated': return answer_payload(existing)
            a=existing
        else:
            if x.current_question_id!=q.id or x.status!='interviewing': raise HTTPException(409,'Question is not active')
            claimed=db.execute(update(Interview).where(Interview.id==x.id,Interview.version==x.version,Interview.status=='interviewing').values(status='evaluation_pending',version=x.version+1))
            if claimed.rowcount!=1: db.rollback();raise HTTPException(409,'Another request already saved this answer; reload the session')
            a=Answer(question_id=q.id,transcript=payload.transcript,feedback='',evidence='',state='pending',segments_json=json.dumps([seg.model_dump() for seg in payload.segments]))
            db.add(a);x.status='evaluation_pending';db.commit();db.refresh(a)
        answer_id=a.id
    return await evaluate_saved_answer(answer_id)

def answer_payload(a):
    analysis=json.loads(a.analysis_json)
    return {'answer_id':a.id,'feedback':a.feedback,'evidence':a.evidence,'analysis':analysis,'state':a.state,'source':'ollama'}

async def evaluate_saved_answer(answer_id: int):
    with DB() as db:
        a=db.get(Answer,answer_id);q=a.question;x=q.interview
        version=x.version
        locked=db.execute(update(Interview).where(Interview.id==x.id,Interview.version==version).values(version=version+1))
        if locked.rowcount!=1: raise HTTPException(409,'Session updated by another request; retry')
        db.commit()
        model=agent.Ollama();tools=controller_tools(x);question={'text':q.text,'requirement_id':q.requirement_id,'kind':q.kind}
        try:
            analysis=await agent.submit_answer_feedback(model,tools,question,a.transcript)
            reflection=await agent.select_follow_up(model,tools,question,a.transcript,analysis)
        except agent.AgentUnavailable as exc:
            log_controller(db,x,model,tools);trace(db,x.id,'evaluation_retryable',{'answer_id':a.id});db.commit();raise HTTPException(503,str(exc)) from exc
        # Compare-and-swap prevents duplicate follow-ups if two workers evaluate a checkpoint.
        changed=db.execute(update(Interview).where(Interview.id==x.id,Interview.version==version+1).values(version=version+2,current_question_id=None,status='interviewing',turns_used=Interview.turns_used+1))
        if changed.rowcount!=1: db.rollback();raise HTTPException(409,'Session changed during evaluation; retry')
        a.analysis_json=analysis.model_dump_json();a.feedback=analysis.feedback;a.evidence=next((c.quote for c in analysis.criteria if c.quote),'');a.state='evaluated'
        if reflection.action=='ask_followup' and q.kind=='primary':
            db.add(Question(interview_id=x.id,position=len(x.questions),kind='followup',parent_answer_id=a.id,requirement_id=q.requirement_id,source_ids_json=q.source_ids_json,text=reflection.follow_up))
        log_controller(db,x,model,tools);trace(db,x.id,'followup_decision',{'action':reflection.action,'reason_code':reflection.reason_code,'requirement_id':q.requirement_id,'answer_id':a.id});db.commit()
        return {**answer_payload(a),'decision':reflection.action}

@app.post('/sessions/{session_id}/retry')
async def retry_evaluation(session_id: str):
    with DB() as db:
        x=get_interview(db,session_id)
        pending=next((a for q in x.questions for a in q.answers if a.state=='pending'),None)
        if not pending: raise HTTPException(409,'No pending evaluation')
        answer_id=pending.id
    return await evaluate_saved_answer(answer_id)

@app.patch('/questions/{question_id}/answer')
async def correct_answer(question_id: int, payload: AnswerIn):
    with DB() as db:
        q=db.get(Question,question_id)
        if not q or not q.answers: raise HTTPException(404,'Answer not found')
        x=q.interview
        # Corrections are explicit and invalidate prior analysis and unasked follow-ups.
        if x.current_question_id and x.current_question_id != q.id:
            raise HTTPException(409,'Finish the active question before correcting earlier answers')
        a=q.answers[0]
        children=db.scalars(select(Question).where(Question.parent_answer_id==a.id)).all()
        if any(child.answers for child in children): raise HTTPException(409,'This answer has an answered follow-up; retain the original interview record')
        for child in children: db.delete(child)
        trace(db,x.id,'human_correction',{'answer_id':a.id,'previous_characters':len(a.transcript),'new_characters':len(payload.transcript)})
        a.transcript=payload.transcript;a.analysis_json='{}';a.feedback='';a.evidence='';a.state='pending';a.segments_json=json.dumps([s.model_dump() for s in payload.segments])
        x.status='evaluation_pending';x.current_question_id=q.id;x.turns_used=max(0,x.turns_used-1);x.version+=1;db.commit();aid=a.id
    return await evaluate_saved_answer(aid)

@app.get("/sessions/{session_id}/traces")
def get_traces(session_id: str):
    with DB() as db:
        get_interview(db, session_id)
        return [{"event": t.event, "detail": json.loads(t.detail), "duration_ms": t.duration_ms, "created_at": t.created_at} for t in db.scalars(select(Trace).where(Trace.interview_id == session_id).order_by(Trace.id)).all()]

@app.get("/sessions/{session_id}/evidence-report")
def evidence_report(session_id: str):
    """Human review view: response evidence only; no face, posture, ranking, or hiring recommendation."""
    with DB() as db:
        x=get_interview(db,session_id)
        return {"session_id":x.id,"role":x.role,"notice":"Practice evidence for human review only. Not a hiring recommendation.","coverage":coverage(x),"criteria":[{"criterion":r['skill'],"requirement_id":r['id'],"items":[{"question_id":q.id,"question":q.text,"transcript":a.transcript,"answer_excerpt":a.evidence,"feedback":a.feedback,"rubric":json.loads(a.analysis_json).get('criteria',[])} for q in x.questions if q.requirement_id==r['id'] for a in q.answers if a.state=='evaluated']} for r in json.loads(x.requirements_json)]}


@app.get("/patterns")
def patterns(request: Request):
    """Aggregate coaching themes over retained transcripts; no hiring score is computed."""
    with DB() as db:
        answers = db.scalars(select(Answer).join(Question).join(Interview).where(Interview.owner_id==request.state.user_id,Answer.state=='evaluated')).all()
        gaps={};skills={}
        for a in answers:
            analysis=json.loads(a.analysis_json)
            for criterion in analysis.get('criteria',[]):
                if criterion['assessment']!='supported': gaps[criterion['criterion']]=gaps.get(criterion['criterion'],0)+1
            requirement=next((r for r in json.loads(a.question.interview.requirements_json) if r['id']==a.question.requirement_id),None)
            if requirement:
                skill=requirement['skill'];skills[skill]=skills.get(skill,0)+1
        return {'answer_count':len(answers),'common_gaps':[{'criterion':k,'count':v} for k,v in gaps.items()],
                'skill_practice':[{'skill':k,'answer_count':v} for k,v in skills.items()],
                'notice':'Descriptive practice patterns from retained evidence; no hiring prediction or ranking.'}

@app.post("/documents/extract")
async def extract_document(file: UploadFile = File(...)):
    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024: raise HTTPException(413, "Maximum file size is 5 MB")
    name = (file.filename or "").lower()
    try:
        if name.endswith(".txt"): text = data.decode("utf-8")
        elif name.endswith(".pdf"):
            from pypdf import PdfReader
            import io
            text = " ".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages)
        elif name.endswith(".docx"):
            from docx import Document
            import io
            text = " ".join(p.text for p in Document(io.BytesIO(data)).paragraphs)
        else: raise HTTPException(415, "Use PDF, DOCX or TXT")
    except HTTPException: raise
    except Exception as exc: raise HTTPException(422, "Could not extract document text") from exc
    text = re.sub(r"\s+", " ", text).strip()
    if not text: raise HTTPException(422, "No readable text found")
    return {"text": text[:24000]}
