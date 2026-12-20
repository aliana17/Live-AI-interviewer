import unittest
from unittest.mock import AsyncMock
from support import main
from app import agent
from test_workflow import PLAN

class ToolValidationTests(unittest.IsolatedAsyncioTestCase):
    def tools(self):
        return agent.InterviewTools('Backend engineer','Python API design and SQL tuning.','Built Python services.',{'history':[]})

    async def test_rejects_invented_outline_source(self):
        plan=PLAN.model_copy(deep=True);plan.questions[0].source_ids=['invented']
        model=AsyncMock();model.generate.return_value=plan
        with self.assertRaises(agent.AgentUnavailable): await agent.plan_interview(model,self.tools())

    async def test_rejects_unapproved_question_selection(self):
        model=AsyncMock();model.generate.return_value=agent.Selection(question_id=123456)
        with self.assertRaises(agent.AgentUnavailable): await agent.select_question(model,self.tools(),[{'id':1,'text':'Describe API work','requirement_id':'python'}])

    async def test_rejects_missing_role_skill_coverage(self):
        plan=PLAN.model_copy(deep=True);plan.questions.pop()
        model=AsyncMock();model.generate.return_value=plan
        with self.assertRaises(agent.AgentUnavailable): await agent.plan_interview(model,self.tools())

    async def test_application_caps_followups(self):
        model=AsyncMock();model.generate.return_value=agent.Reflection(action='ask_followup',requirement_id='python',follow_up='Please explain more.',reason_code='probe_depth')
        analysis=agent.Analysis(requirement_id='python',answer_quality='incomplete',criteria=[agent.Criterion(criterion=c,assessment='insufficient',quote='',suggestion='Provide an example.') for c in agent.RUBRIC],feedback='Add an example.',missing_evidence='An example')
        reflection=await agent.select_follow_up(model,self.tools(),{'text':'Why this API?','requirement_id':'python','kind':'followup'},'An answer',analysis)
        self.assertEqual(reflection.action,'next_question');self.assertEqual(reflection.follow_up,'')

    async def test_rejects_inconsistent_action_reason(self):
        with self.assertRaises(ValueError): agent.Reflection(action='ask_followup',requirement_id='python',follow_up='Why?',reason_code='followup_limit')

    async def test_strong_assessment_advances_even_if_reflection_asks_more(self):
        model=AsyncMock();model.generate.return_value=agent.Reflection(action='ask_followup',requirement_id='python',follow_up='One more detail?',reason_code='probe_depth')
        analysis=agent.Analysis(requirement_id='python',answer_quality='strong',criteria=[agent.Criterion(criterion=c,assessment='supported',quote='API results',suggestion='Retain this example.') for c in agent.RUBRIC],feedback='Concrete result.',missing_evidence='')
        result=await agent.select_follow_up(model,self.tools(),{'text':'Describe an API','requirement_id':'python','kind':'primary'},'API results',analysis)
        self.assertEqual(result.action,'next_question');self.assertEqual(result.reason_code,'sufficient_evidence')

    async def test_scoped_retrieval_returns_known_source_ids(self):
        tools=self.tools();role=tools.get_role_requirements('SQL');resume=tools.get_resume_evidence('Python')
        self.assertTrue(all(p['id'].startswith('role-') for p in role));self.assertTrue(all(p['id'].startswith('resume-') for p in resume))
