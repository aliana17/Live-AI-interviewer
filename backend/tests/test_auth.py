import time
from fastapi.testclient import TestClient
from support import BaseCase, main
from app.security import digest
from app.security import password_hash, password_matches

class AuthTests(BaseCase):
    def signup(self):
        r=self.client.post('/auth/signup',json={'email':'Alice@Example.com','password':'A long password 123!'})
        self.assertEqual(r.status_code,200,r.text)
        self.csrf={'X-CSRF-Token':r.json()['csrf_token']}
        return r

    def test_cookie_csrf_logout_and_no_local_bearer(self):
        response=self.signup()
        self.assertIn('HttpOnly',response.headers['set-cookie'])
        self.assertIn('Secure',response.headers['set-cookie'])
        self.assertIn('SameSite=lax',response.headers['set-cookie'])
        self.assertNotIn('access_token',response.json())
        token=self.client.cookies.get('coach_session')
        self.assertEqual(self.client.post('/sessions',json={'consent':True,'role':'Engineer'}).status_code,403)
        self.assertEqual(self.client.post('/sessions',headers=self.csrf,json={'consent':True,'role':'Engineer'}).status_code,200)
        self.assertEqual(self.client.post('/auth/logout',headers=self.csrf).status_code,200)
        self.assertEqual(self.client.get('/sessions',headers={'Authorization':'Bearer '+token}).status_code,401)
        self.assertEqual(self.client.get('/auth/me').status_code,401)

    def test_invalid_login_and_hashing(self):
        self.signup()
        with main.DB() as db:
            user=db.scalar(main.select(main.User).where(main.User.email=='alice@example.com'))
            self.assertTrue(user.password_hash.startswith('pbkdf2_sha256$'))
            self.assertNotIn('A long password',user.password_hash)
        for email in ('alice@example.com','absent@example.com'):
            r=self.client.post('/auth/login',json={'email':email,'password':'wrong password'})
            self.assertEqual(r.status_code,401)
            self.assertEqual(r.json()['detail'],'Invalid email or password')
        self.assertEqual(self.client.post('/auth/login',json={'email':'alice@example.com','password':'A long password 123!'}).status_code,200)

    def test_invalid_email_and_duplicate(self):
        self.assertEqual(self.client.post('/auth/signup',json={'email':'abcde','password':'1234567890'}).status_code,422)
        self.signup()
        self.assertEqual(self.client.post('/auth/signup',json={'email':'alice@example.com','password':'1234567890'}).status_code,409)

    def test_signup_validation_identifies_field_without_echoing_password(self):
        for password, message in [('tiny-123','at least 10'), ('x'*201,'no more than 200')]:
            r=self.client.post('/auth/signup',json={'email':'new@example.com','password':password})
            self.assertEqual(r.status_code,422,r.text)
            error=r.json()['detail'][0]
            self.assertEqual(error['loc'],['body','password'])
            self.assertIn(message,error['msg'])
            self.assertNotIn('input',error)
            self.assertNotIn('ctx',error)
            self.assertNotIn(password,r.text)

    def test_signup_normalizes_email_and_accepts_minimum_password(self):
        r=self.client.post('/auth/signup',json={'email':'  Alice@Example.com  ','password':'0123456789'})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['user']['email'],'alice@example.com')
        self.assertEqual(self.client.get('/auth/me').status_code,200)

    def test_missing_and_invalid_credentials_have_actionable_errors(self):
        r=self.client.post('/auth/signup',json={})
        self.assertEqual(r.status_code,422)
        errors={e['loc'][-1]:e['msg'] for e in r.json()['detail']}
        self.assertEqual(errors,{'email':'Email is required.','password':'Password is required.'})
        r=self.client.post('/auth/signup',json={'email':'invalid.email','password':'valid-password-123'})
        self.assertEqual(r.status_code,422)
        self.assertEqual(r.json()['detail'][0]['loc'],['body','email'])
        self.assertNotIn('input',r.json()['detail'][0])

    def test_expired_tampered_and_deleted_user_tokens(self):
        token=self.headers['Authorization'][7:]
        with main.DB() as db:
            row=db.get(main.LoginSession,digest(token));row.expires_at=int(time.time())-1;db.commit()
        self.assertEqual(self.client.get('/sessions',headers=self.headers).status_code,401)
        self.assertEqual(self.client.get('/sessions',headers={'Authorization':'Bearer '+token+'tampered'}).status_code,401)
        token=main.issue_token('ghost')
        self.assertEqual(self.client.get('/sessions',headers={'Authorization':'Bearer '+token}).status_code,401)

    def test_cross_account_scope_every_route(self):
        sid=self.client.post('/sessions',headers=self.headers,json={'consent':True,'role':'Private role'}).json()['id']
        other={'Authorization':'Bearer '+main.issue_token('other')}
        for path,method in [('', 'get'),('/outline','post'),('/questions','post'),('/next','post'),('/retry','post'),('/traces','get'),('/evidence-report','get'),('', 'delete')]:
            r=getattr(self.client,method)('/sessions/'+sid+path,headers=other)
            self.assertEqual(r.status_code,404,(path,r.text))
        self.assertEqual(self.client.get('/sessions',headers=other).json(),[])
        self.assertEqual(self.client.get('/patterns',headers=other).json()['answer_count'],0)

    def test_csrf_origin_and_preflight(self):
        self.signup()
        self.assertEqual(self.client.post('/sessions',json={},headers={**self.csrf,'Origin':'https://attacker.example'}).status_code,403)
        self.assertEqual(self.client.post('/auth/login',json={},headers={'Origin':'https://attacker.example'}).status_code,403)
        r=self.client.options('/sessions',headers={'Origin':'https://localhost:3000','Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'x-csrf-token,content-type'})
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.headers['access-control-allow-credentials'],'true')
        r=TestClient(main.app,base_url='https://testserver').get('/sessions',headers={'Origin':'https://localhost:3000'})
        self.assertEqual(r.status_code,401)
        self.assertEqual(r.headers['access-control-allow-origin'],'https://localhost:3000')

    def test_login_throttle(self):
        for _ in range(15):
            self.assertEqual(self.client.post('/auth/login',json={'email':'missing@example.com','password':'long wrong password'}).status_code,401)
        self.assertEqual(self.client.post('/auth/login',json={'email':'missing@example.com','password':'long wrong password'}).status_code,429)

    def test_consent_is_required_and_recorded(self):
        self.assertEqual(self.client.post('/sessions',headers=self.headers,json={'role':'Engineer'}).status_code,422)
        r=self.client.post('/sessions',headers=self.headers,json={'role':'Engineer','consent':True})
        self.assertEqual(r.status_code,200)
        with main.DB() as db: self.assertTrue(db.get(main.Interview,r.json()['id']).consented_at)

    def test_credentials_are_post_only_and_require_https(self):
        self.assertEqual(self.client.get('/auth/signup').status_code,405)
        self.assertEqual(self.client.get('/auth/login').status_code,405)
        insecure=TestClient(main.app,base_url='http://testserver')
        r=insecure.post('/auth/signup',json={'email':'insecure@example.com','password':'valid-password-123'})
        self.assertEqual(r.status_code,426)
        with main.DB() as db:
            self.assertIsNone(db.scalar(main.select(main.User).where(main.User.email=='insecure@example.com')))

    def test_passwords_have_unique_salted_hashes_and_verify(self):
        first=password_hash('same long password')
        second=password_hash('same long password')
        self.assertNotEqual(first,second)
        self.assertTrue(password_matches('same long password',first))
        self.assertTrue(password_matches('same long password',second))
        self.assertFalse(password_matches('wrong password',first))
