"""Frozen policy comparison. Synthetic invariants do not measure learning gains."""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'algorithms/src'))
from skillsmap_algorithms.assessment.review import review_plan

NOW='2026-10-13T12:00:00Z'


def record(id,node='n',day=10,outcome='looks_correct',coverage='列表',question=None,help=False):
    return dict(record_id=id,node_id=node,question_id=question or id,conversation_id='c',
        coverage=[coverage],created_at=f'2026-10-{day:02d}T00:00:00Z',outcome=outcome,
        independence='assisted' if help else 'unknown')


def recency_baseline(records):
    """Explicit baseline: latest per node, fixed one-day review, newest first.

    Both methods receive the same server-authorized records. This comparator
    neither represents a trained spaced-repetition model nor member B's planner.
    """
    clock=lambda r:datetime.fromisoformat(r['created_at'].replace('Z','+00:00'))
    records=sorted(records,key=lambda r:(clock(r),r['record_id']),reverse=True)
    seen=set();items=[]
    for r in records:
        if r['node_id'] in seen or clock(r)>datetime.fromisoformat(NOW.replace('Z','+00:00')):continue
        seen.add(r['node_id']);items.append(dict(r,mode='repair' if r['outcome']=='needs_work' else 'review',
            interval_days=0 if r['outcome']=='needs_work' else 1))
    return items


def evaluate():
    cases=[
        ('due-repair-first',[record('weak','a',outcome='needs_work'),record('recent','b',day=13)],'record_id','weak'),
        ('coverage-not-erased',[record('weak',outcome='needs_work'),record('other',day=12,coverage='循环')],'record_id','weak'),
        ('spaced-success',[record('first'),record('second',day=12)],'interval_days',3),
        ('assisted-needs-clarification',[record('hinted',help=True)],'mode','clarify'),
        ('same-question-not-counted-twice',[record('first',question='q'),record('regraded',day=12,question='q')],'interval_days',1),
        ('same-day-not-spaced',[record('first'),record('second')],'interval_days',1),
    ]
    results=[]
    for name,records,field,expected in cases:
        current=review_plan(records,now=NOW)['items'];baseline=recency_baseline(records)
        results.append(dict(case=name,expected={field:expected},current=current[0][field],baseline=baseline[0][field],
            current_pass=current[0][field]==expected,baseline_pass=baseline[0][field]==expected))
    return dict(synthetic=True,model_calls=0,search_calls=0,learning_gain='not_measured',
        comparator='latest-per-node-fixed-one-day-v1',case_count=len(results),
        current_failures=sum(not r['current_pass'] for r in results),
        baseline_failures=sum(not r['baseline_pass'] for r in results),cases=results)


if __name__=='__main__':
    result=evaluate()
    out=ROOT/'artifacts/reports'/('review-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    out.mkdir(parents=True);(out/'report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='cases'},ensure_ascii=False));print(out.relative_to(ROOT))
    raise SystemExit(bool(result['current_failures']))
