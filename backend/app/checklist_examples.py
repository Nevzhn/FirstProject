"""Run manual demo observations through the real retrieval + Qwen stage."""
import argparse
import json
from pathlib import Path

from app.application.checklist import BuildChecklist
from app.bootstrap import build_documentation_index
from app.domain.inspection import ProcessingResult
from app.domain.checklist import DEMO_PROFILE
from app.infrastructure.vision.checklist import QwenChecklistWriter


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('cases',type=Path)
    args=parser.parse_args()
    builder=BuildChecklist(build_documentation_index(),QwenChecklistWriter())
    results=[]
    for case in json.loads(args.cases.read_text(encoding='utf-8')):
        statement=case['observations']['statement']
        if case['observations'].get('evidence'):
            statement += '. Ручное описание учебного примера: ' + case['observations']['evidence']
        event={'event_id':case['id'],'statement':statement,
               'statement_start_seconds':None,'statement_end_seconds':None,
               'status':case['observations']['visual_assessment'],'frame_assessments':[]}
        # These are manual fixtures, not a fabricated audio/video recording.
        result=builder(ProcessingResult('',event_observations=[event]),DEMO_PROFILE if case['model_id']=='DEMO-HINGE-01' else None)
        results.append({'case':case['id'],'input_kind':'manual_demo_case','checklist':result.checklist_data})
    print(json.dumps(results,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
