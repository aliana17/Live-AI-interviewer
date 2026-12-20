import time
from fastapi.testclient import TestClient
from support import BaseCase, main
from app.security import digest

class AuthTests(BaseCase):
    def signup(self):
        r=self.client.post('/auth/signup',json={'email':'Alice@Example.com','password':'A long password 123!'})
        self.assertEqual(r.status_code,200,r.text)
        self.csrf={'X-CSRF-Token':r.json()['csrf_token']}
        return r

    def test_cookie_csrf_logout_and_no_local_bearer(self):
        response=self.signup()
        self.assertIn('HttpOnly',response.headers['set-cookie'])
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
        r=self.client.options('/sessions',headers={'Origin':'http://localhost:3000','Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'x-csrf-token,content-type'})
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.headers['access-control-allow-credentials'],'true')
        r=TestClient(main.app).get('/sessions',headers={'Origin':'http://localhost:3000'})
        self.assertEqual(r.status_code,401)
        self.assertEqual(r.headers['access-control-allow-origin'],'http://localhost:3000')

    def test_login_throttle(self):
        for _ in range(15):
            self.assertEqual(self.client.post('/auth/login',json={'email':'missing@example.com','password':'long wrong password'}).status_code,401)
        self.assertEqual(self.client.post('/auth/login',json={'email':'missing@example.com','password':'long wrong password'}).status_code,429)

    def test_consent_is_required_and_recorded(self):
        self.assertEqual(self.client.post('/sessions',headers=self.headers,json={'role':'Engineer'}).status_code,422)
        r=self.client.post('/sessions',headers=self.headers,json={'role':'Engineer','consent':True})
        self.assertEqual(r.status_code,200)
        with main.DB() as db: self.assertTrue(db.get(main.Interview,r.json()['id']).consented_at)
