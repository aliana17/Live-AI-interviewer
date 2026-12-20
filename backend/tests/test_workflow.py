import json
from unittest.mock import patch
from support import BaseCase, main
from app import agent

PLAN=agent.Plan(requirements=[agent.Requirement(id='skill-1',skill='Python API design',source_id='role-1'),agent.Requirement(id='skill-2',skill='SQL query optimization',source_id='role-1')],questions=[agent.PlannedQuestion(text='Describe a Python API you built.',requirement_id='skill-1',source_ids=['role-1']),agent.PlannedQuestion(text='How did you optimize a SQL query?',requirement_id='skill-2',source_ids=['role-1'])])

class FakeModel:
    calls=[]
    payloads=[]
    quality='incomplete'
    fail=False
    invalid_quote=False
    async def generate(self, task, payload, schema):
        self.payloads.append((schema.__name__,payload))
        if self.fail: raise agent.AgentUnavailable('Model unavailable')
        if schema.__name__=='OutlineDraft': return schema(items=[{'skill':r.skill,'role_source_id':r.source_id,'question':q.text,'resume_source_ids':[]} for r,q in zip(PLAN.requirements,PLAN.questions)])
        if schema==agent.Selection:
            return agent.Selection(question_id=payload['eligible_questions'][0]['id'])
        if schema==agent.EvidenceAnalysis:
            return agent.EvidenceAnalysis(requirement_id=payload['question']['requirement_id'],answer_quality=self.quality,
                criteria=[agent.EvidenceCriterion(criterion=c,assessment='partial',evidence_ids=[999] if self.invalid_quote else [0],suggestion='Explain the specific design decision.') for c in agent.RUBRIC],feedback='Discuss the API design decision in more detail.',missing_evidence='Tradeoff between sync and async API handling')
        if schema==agent.Reflection:
            strong=self.quality=='strong'
            return agent.Reflection(action='next_question' if strong else 'ask_followup',requirement_id=payload['question']['requirement_id'],follow_up='' if strong else 'You mentioned your Python API. Why did you choose synchronous rather than asynchronous handling?',reason_code='sufficient_evidence' if strong else 'redirect' if self.quality=='off_topic' else 'probe_depth')

class WorkflowTests(BaseCase):
    def setUp(self):
        super().setUp();FakeModel.payloads=[];FakeModel.fail=False;FakeModel.invalid_quote=False;FakeModel.quality='incomplete'
        self.patch=patch.object(agent,'Ollama',FakeModel);self.patch.start();self.addCleanup(self.patch.stop)
        self.sid=self.client.post('/sessions',headers=self.headers,json={'consent':True,'role':'Backend engineer','context':'Python API design and SQL query optimization.','resume_text':'PRIVATE_RESUME_MARKER worked on services.'}).json()['id']

    def start(self):
        r=self.client.post(f'/sessions/{self.sid}/outline',headers=self.headers);self.assertEqual(r.status_code,200,r.text)
        r=self.client.post(f'/sessions/{self.sid}/questions',headers=self.headers,json={'questions':[q.text for q in PLAN.questions]});self.assertEqual(r.status_code,200,r.text)
        r=self.client.post(f'/sessions/{self.sid}/next',headers=self.headers);self.assertEqual(r.status_code,200,r.text)
        return r.json()['question_id']

    def submit(self,qid,text='I built a Python API but have not explained my tradeoffs.'):
        return self.client.post(f'/questions/{qid}/answers',headers=self.headers,json={'transcript':text,'segments':[{'start':0,'end':2,'text':text}]})

    def test_health_identifies_loaded_planner_version(self):
        self.assertEqual(self.client.get('/health').json()['outline_planner'],'source-bound-outline-v2')

    def test_reflection_has_role_history_and_skill_direction(self):
        qid=self.start();r=self.submit(qid);self.assertEqual(r.status_code,200,r.text)
        reflection=next(p for schema,p in FakeModel.payloads if schema=='Reflection')
        self.assertEqual(reflection['question']['requirement_id'],'skill-1')
        self.assertIn('coverage',reflection['session_state'])
        self.assertIn('role_evidence',reflection)
        nxt=self.client.post(f'/sessions/{self.sid}/next',headers=self.headers).json()
        self.assertEqual(nxt['kind'],'followup');self.assertIn('synchronous',nxt['question'])
        self.assertEqual(self.submit(nxt['question_id']).status_code,200)
        nxt=self.client.post(f'/sessions/{self.sid}/next',headers=self.headers).json()
        self.assertEqual(nxt['requirement_id'],'skill-2')
        self.assertEqual(len([p for schema,p in FakeModel.payloads if schema=='Selection'][-1]['session_state']['history']),2)

    def test_strong_answer_moves_to_uncovered_skill(self):
        FakeModel.quality='strong';qid=self.start();self.assertEqual(self.submit(qid).status_code,200)
        nxt=self.client.post(f'/sessions/{self.sid}/next',headers=self.headers).json()
        self.assertEqual(nxt['kind'],'primary');self.assertEqual(nxt['requirement_id'],'skill-2')

    def test_off_topic_answer_redirects(self):
        FakeModel.quality='off_topic';qid=self.start();self.submit(qid,'I enjoy cooking on weekends.')
        with main.DB() as db:
            t=db.scalars(main.select(main.Trace).where(main.Trace.event=='followup_decision')).first()
            self.assertEqual(json.loads(t.detail)['reason_code'],'redirect')

    def test_saved_checkpoint_survives_model_failure(self):
        qid=self.start();FakeModel.fail=True;r=self.submit(qid);self.assertEqual(r.status_code,503,r.text)
        d=self.client.get(f'/sessions/{self.sid}',headers=self.headers).json();self.assertEqual(d['status'],'evaluation_pending');self.assertEqual(d['questions'][0]['answers'][0]['state'],'pending')
        self.assertEqual(self.client.post(f'/sessions/{self.sid}/next',headers=self.headers).status_code,409)
        FakeModel.fail=False;r=self.client.post(f'/sessions/{self.sid}/retry',headers=self.headers);self.assertEqual(r.status_code,200,r.text)
        with main.DB() as db:
            self.assertEqual(len(db.get(main.Question,qid).answers),1)

    def test_invalid_model_evidence_does_not_get_committed(self):
        qid=self.start();FakeModel.invalid_quote=True;r=self.submit(qid);self.assertEqual(r.status_code,503,r.text)
        with main.DB() as db:
            a=db.get(main.Question,qid).answers[0];self.assertEqual(a.state,'pending');self.assertEqual(a.evidence,'')

    def test_idempotent_submission_and_one_followup(self):
        qid=self.start();self.submit(qid);self.submit(qid)
        with main.DB() as db:
            x=db.get(main.Interview,self.sid);self.assertEqual(x.turns_used,1);self.assertEqual(len([q for q in x.questions if q.kind=='followup']),1)

    def test_resume_returns_same_active_question(self):
        qid=self.start();again=self.client.post(f'/sessions/{self.sid}/next',headers=self.headers)
        self.assertEqual(again.json()['question_id'],qid);self.assertTrue(again.json()['resumed'])

    def test_transitions_and_invalid_outline_ids(self):
        self.assertEqual(self.client.post(f'/sessions/{self.sid}/next',headers=self.headers).status_code,409)
        self.start();self.assertEqual(self.client.post(f'/sessions/{self.sid}/outline',headers=self.headers).status_code,409)

    def test_outline_failure_is_recorded_and_saved_session_can_retry(self):
        FakeModel.fail=True
        response=self.client.post(f'/sessions/{self.sid}/outline',headers=self.headers)
        self.assertEqual(response.status_code,503)
        saved=self.client.get(f'/sessions/{self.sid}',headers=self.headers).json()
        self.assertEqual(saved['status'],'setup');self.assertEqual(saved['questions'],[])
        events=self.client.get(f'/sessions/{self.sid}/traces',headers=self.headers).json()
        self.assertTrue(any(e['event']=='outline_failed' and e['detail']['failure_code']=='model_unavailable' for e in events))
        FakeModel.fail=False
        self.assertEqual(self.client.post(f'/sessions/{self.sid}/outline',headers=self.headers).status_code,200)

    def test_redacted_traces_and_complete_deletion(self):
        qid=self.start();self.submit(qid,'PRIVATE_ANSWER_MARKER Python API project')
        traces=self.client.get(f'/sessions/{self.sid}/traces',headers=self.headers).text
        self.assertNotIn('PRIVATE_RESUME_MARKER',traces);self.assertNotIn('PRIVATE_ANSWER_MARKER',traces)
        self.client.delete(f'/sessions/{self.sid}',headers=self.headers)
        with main.DB() as db:
            self.assertEqual(list(db.scalars(main.select(main.Trace))),[])
            self.assertEqual(list(db.scalars(main.select(main.Question))),[])
            self.assertEqual(list(db.scalars(main.select(main.Answer))),[])

    def test_completed_report_contains_role_criteria_and_timestamps(self):
        FakeModel.quality='strong';qid=self.start();self.submit(qid)
        nxt=self.client.post(f'/sessions/{self.sid}/next',headers=self.headers).json();self.submit(nxt['question_id'])
        self.assertTrue(self.client.post(f'/sessions/{self.sid}/next',headers=self.headers).json()['complete'])
        report=self.client.get(f'/sessions/{self.sid}/evidence-report',headers=self.headers).json()
        self.assertEqual([r['criterion'] for r in report['criteria']],['Python API design','SQL query optimization'])
        self.assertNotIn('camera',json.dumps(report))
        saved=self.client.get(f'/sessions/{self.sid}',headers=self.headers).json();self.assertEqual(saved['questions'][0]['answers'][0]['segments'][0]['end'],2)

    def test_human_correction_is_traced_and_reassessed(self):
        FakeModel.quality='strong';qid=self.start();self.submit(qid)
        r=self.client.patch(f'/questions/{qid}/answer',headers=self.headers,json={'transcript':'I built a corrected Python API example.'})
        self.assertEqual(r.status_code,200,r.text)
        traces=self.client.get(f'/sessions/{self.sid}/traces',headers=self.headers).text
        self.assertIn('human_correction',traces);self.assertNotIn('corrected Python',traces)
