import unittest
from unittest.mock import AsyncMock, patch
import httpx
from support import main
from app import agent
from test_workflow import PLAN

class ToolValidationTests(unittest.IsolatedAsyncioTestCase):
    def tools(self):
        return agent.InterviewTools('Backend engineer','Python API design and SQL tuning.','Built Python services.',{'history':[]})

    async def test_rejects_invented_outline_source(self):
        schema=agent.outline_schema(['role-1'],['resume-1'])
        draft=schema(items=[{'skill':'API design','role_source_id':'role-1','question':'Describe a Python API.','resume_source_ids':[]}])
        draft.items[0].role_source_id='invented'
        model=AsyncMock();model.generate.return_value=draft
        with self.assertRaises(agent.AgentUnavailable): await agent.plan_interview(model,self.tools())

    async def test_rejects_unapproved_question_selection(self):
        model=AsyncMock();model.generate.return_value=agent.Selection(question_id=123456)
        with self.assertRaises(agent.AgentUnavailable): await agent.select_question(model,self.tools(),[{'id':1,'text':'Describe API work','requirement_id':'python'}])

    async def test_rejects_missing_skill_question(self):
        schema=agent.outline_schema(['role-1'],[])
        with self.assertRaises(ValueError):schema.model_validate({'items':[{'skill':'API design','role_source_id':'role-1'}]})

    async def test_source_ids_are_constrained_and_skill_links_assigned_by_application(self):
        schema=agent.outline_schema(['role-1'],['resume-1'])
        with self.assertRaises(ValueError):schema.model_validate({'items':[{'skill':'APIs','role_source_id':'resume-1','question':'Explain an API.','resume_source_ids':[]}]})
        model=AsyncMock();model.generate.return_value=schema(items=[{'skill':'API design','role_source_id':'role-1','question':'Describe your Python API.','resume_source_ids':[]}])
        plan=await agent.plan_interview(model,self.tools())
        self.assertEqual(plan.questions[0].requirement_id,plan.requirements[0].id)
        self.assertEqual(plan.requirements[0].id,'skill-1')
        self.assertEqual(plan.questions[0].source_ids,['role-1'])

    async def test_ai_engineer_role_only_is_valid_context(self):
        tools=agent.InterviewTools('AI Engineer','','',{'history':[]})
        schema=agent.outline_schema(['role-1'],[])
        model=AsyncMock();model.generate.return_value=schema(items=[{'skill':'AI engineering','role_source_id':'role-1','question':'Describe an AI system you built.','resume_source_ids':[]}])
        plan=await agent.plan_interview(model,tools)
        self.assertEqual(plan.requirements[0].source_id,'role-1')
        payload=model.generate.call_args.args[1]
        self.assertEqual(payload['role_passages'],[{'id':'role-1','text':'AI Engineer'}])
        self.assertEqual(payload['resume_passages'],[])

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

    async def test_provider_failures_have_specific_redacted_diagnostics(self):
        client_class=httpx.AsyncClient
        for failure,expected in [('missing','ollama_model_missing'),('timeout','ollama_timeout'),('invalid','invalid_model_output')]:
            def respond(request):
                if failure=='missing':return httpx.Response(404,json={'error':'model missing'})
                if failure=='timeout':raise httpx.ReadTimeout('private provider detail',request=request)
                return httpx.Response(200,json={'message':{'content':'{"question_id":"invalid"}'}})
            with self.subTest(failure=failure),patch.object(agent.httpx,'AsyncClient',side_effect=lambda **kwargs:client_class(transport=httpx.MockTransport(respond),**kwargs)):
                model=agent.Ollama()
                with self.assertRaises(agent.AgentUnavailable) as error:await model.generate('Choose a question',{},agent.Selection)
                self.assertEqual(error.exception.code,expected)
                self.assertEqual(len(model.calls),2)
                self.assertNotIn('private provider detail',str(model.calls))
