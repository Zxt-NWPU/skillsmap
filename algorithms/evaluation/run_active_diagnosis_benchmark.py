"""Frozen, synthetic decision checks; never loads credentials or calls providers."""
import argparse
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'algorithms/src'))
from skillsmap_algorithms.active_diagnosis.api import rank_questions,question_key


def evaluate(config):
    rows=[]
    for case in config['cases']:
        candidates=[]
        for index,(id,seconds,matrix) in enumerate([
            ('interest',10,[[.5,.5],[.5,.5]]),('task',30,[[1,0],[0,1]]),('extended',240,[[.9,.1],[.1,.9]])]):
            candidates.append(dict(candidate_id=id,question=case['questions'][index],dimension='合成任务维度',node_ids=[],importance=case.get('task_importance',1) if id=='task' else 1,
                answer_seconds=seconds,hypotheses=[dict(label='H0',probability=.5),dict(label='H1',probability=.5)],
                outcomes=[dict(label='O0',likelihoods=matrix[0]),dict(label='O1',likelihoods=matrix[1])]))
        result=rank_questions(candidates,case['asked']);chosen=result['ranked'][0]['candidate_id'] if result['ranked'] else None
        eligible=[q for q in candidates if question_key(q['question']) not in {question_key(q) for q in case['asked']}]
        first=eligible[0]['candidate_id'] if eligible else None
        shortest=min(eligible,key=lambda q:q['answer_seconds'])['candidate_id'] if eligible else None
        rows.append(dict(case_id=case['id'],domain=case['domain'],expected=case['expected'],selected=chosen,first_question=first,
            shortest_question=shortest,passed=chosen==case['expected'],excluded=result['excluded']))
    return dict(version=config['version'],evidence_status=config['evidence_status'],cases=rows,
        expected_decision_matches=sum(r['passed'] for r in rows),total_cases=len(rows),
        first_question_matches=sum(r['first_question']==r['expected'] for r in rows),
        shortest_question_matches=sum(r['shortest_question']==r['expected'] for r in rows),
        limitation='手工冻结问题、假设和回答概率，只验算决策与排重；不是实际模型质量、独立诊断准确率或学习收益。')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path);args=parser.parse_args()
    config=json.loads((ROOT/'algorithms/configs/active-diagnosis-benchmark.json').read_text(encoding='utf-8'))
    result=evaluate(config);text=json.dumps(result,ensure_ascii=False,indent=2)
    if args.output:
        path=args.output.resolve()
        if not path.is_relative_to(ROOT/'artifacts/reports'):raise SystemExit('Output must stay inside artifacts/reports')
        path.parent.mkdir(parents=True,exist_ok=True);path.write_text(text+'\n',encoding='utf-8')
    print(text)
    return int(result['expected_decision_matches']!=result['total_cases'])


if __name__=='__main__':raise SystemExit(main())
