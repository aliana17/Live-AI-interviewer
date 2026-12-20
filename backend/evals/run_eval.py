"""Live Ollama evaluation. Model errors are reported as errors, never as fallback passes."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import sys
import time
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / '.env')

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import agent

async def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',default=str(Path(__file__).with_name('results.json')))
    parser.add_argument('--case',default='')
    args=parser.parse_args()
    cases=json.loads(Path(__file__).with_name('followup_cases.json').read_text())
    if args.case: cases=[c for c in cases if c['name']==args.case]
    results=[]
    report={'mode':'live_ollama','model':os.getenv('OLLAMA_MODEL','qwen2.5:7b'),'results':results,
            'scope':'Hand-authored follow-up examples; usefulness needs independent human review.',
            'cost':{'api_charge_usd':0,'hardware_energy_cost':'not measured'}}
    for case in cases:
        model=agent.Ollama()
        tools=agent.InterviewTools('Backend engineer','Improve deployment reliability with staged rollouts, automated checks and incident response.','',{
            'requirements':[{'id':'reliability','skill':'Deployment reliability','source_id':'role-1'}],
            'rubric':agent.RUBRIC,'history':[],'coverage':[{'requirement_id':'reliability','answers':0}]})
        question={'text':case['question'],'requirement_id':'reliability','kind':'primary'}
        start=time.perf_counter()
        row={'name':case['name'],'expected':case['expected_action'],'status':'error'}
        try:
            analysis=await agent.submit_answer_feedback(model,tools,question,case['answer'])
            reflection=await agent.select_follow_up(model,tools,question,case['answer'],analysis)
            row.update(status='ok',actual=reflection.action,reason_code=reflection.reason_code,
                       follow_up=reflection.follow_up,quality=analysis.answer_quality,
                       passed=reflection.action==case['expected_action'],
                       evidence_quotes_valid=all(not c.quote or c.quote in case['answer'] for c in analysis.criteria))
        except Exception as exc: row.update(error_type=type(exc).__name__,error=str(exc),passed=False)
        row['latency_ms']=round((time.perf_counter()-start)*1000);row['model_calls']=model.calls
        results.append(row)
        report['passed']=sum(r.get('passed',False) for r in results);report['completed']=len(results);report['total']=len(cases)
        report['action_agreement']=report['passed']/len(results)
        Path(args.output).write_text(json.dumps(report,indent=2))
        print(json.dumps(row),flush=True)
    return 0 if report['passed']==len(cases) else 1

if __name__=='__main__': raise SystemExit(asyncio.run(main()))
