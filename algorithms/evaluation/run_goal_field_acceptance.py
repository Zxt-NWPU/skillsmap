"""Small no-search multi-turn WorkBuddy acceptance; explicitly opt in with --live."""
import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from time import perf_counter
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'apps/api/src'));sys.path.insert(0,str(ROOT/'algorithms/src'))


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--live',action='store_true');args=parser.parse_args()
    if not args.live:raise SystemExit('Use --live to authorize up to four bounded WorkBuddy calls; this script never searches')
    from skillsmap.core.config import Settings
    from skillsmap.integrations.ai_provider import AIRuntime, WORKBUDDY_MODEL
    from skillsmap.services.goal_conversations import GoalConversationService
    settings=Settings.environment()
    runtime=AIRuntime(settings)
    if (settings.algorithm_mode!='member_b_live' or not settings.ai_enabled
            or not settings.workbuddy_api_key or runtime.text_model!=WORKBUDDY_MODEL):
        raise SystemExit('Configured WorkBuddy member_b_live required')
    service=GoalConversationService(settings)
    started=perf_counter();calls=[];requests=[]
    original_chat=AIRuntime.chat;original_post=AIRuntime._post
    def counted_chat(selected,*positional,**kwargs):
        if len(calls)>=4:raise RuntimeError('WorkBuddy goal-field call budget exhausted')
        row={'turn':active_turn[0],'provider':selected.provider_id,'model':selected.text_model,
             'status':'attempted','input_tokens':None,'output_tokens':None}
        calls.append(row);time=perf_counter()
        try:
            content,usage=original_chat(selected,*positional,**kwargs)
            row.update(status='response_received',input_tokens=usage.get('input_tokens'),output_tokens=usage.get('output_tokens'))
            return content,usage
        except Exception as error:
            row.update(status='failed',error_type=type(error).__name__,error_code=getattr(error,'code',None));raise
        finally:row['elapsed_seconds']=round(perf_counter()-time,3)
    def counted_post(selected,endpoint,key,payload,**kwargs):
        if len(requests)>=4:raise RuntimeError('WorkBuddy goal-field HTTP budget exhausted')
        expected=selected.settings.workbuddy_base_url+'/chat/completions'
        matches=endpoint==expected and payload.get('model')==WORKBUDDY_MODEL
        row={'turn':active_turn[0],'endpoint':endpoint,'model':payload.get('model'),
             'identity_matches_runtime':matches,'transport_started':False,
             'status':'attempted' if matches else 'blocked_identity'}
        requests.append(row)
        if not matches:raise RuntimeError('unexpected WorkBuddy request identity')
        row['transport_started']=True;time=perf_counter()
        try:
            value=original_post(selected,endpoint,key,payload,**kwargs);row['status']='response_received';return value
        except Exception as error:
            row.update(status='failed',error_type=type(error).__name__,error_code=getattr(error,'code',None));raise
        finally:row['elapsed_seconds']=round(perf_counter()-time,3)
    active_turn=[None]
    turns=[];states={};rows=[]
    messages=['目标：学习 Python。领域：编程。用途：处理表格。',
              '基础：零基础。范围：列表、字典。排除：爬虫。深度：应用。',
              '用途：整理自己的 CSV。清空基础。',
              '基础：会使用电子表格，但不会 Python。']
    with patch.object(AIRuntime,'chat',counted_chat),patch.object(AIRuntime,'_post',counted_post), \
         patch.object(AIRuntime,'search',side_effect=AssertionError('goal-field acceptance does not search')):
      for i,message in enumerate(messages):
        active_turn[0]=i;call_start=len(calls);request_start=len(requests)
        snapshot=dict(message=message,current_message=message,base_version=i,draft={},old={'turns':deepcopy(turns)} if turns else None,field_state=deepcopy(states))
        try:out=service.clarify(snapshot)
        except Exception as error:
            rows.append(dict(turn=i,input=message,status='failed',failure_type=type(error).__name__,
                model_calls=deepcopy(calls[call_start:]),provider_requests=deepcopy(requests[request_start:])))
            break
        c=out['clarification'];proposals={p['field_path']:p for p in c.get('field_proposals',[])}
        failed=any(any(word in w for word in ['provider 不可用','模型暂不可用','模型忙碌','模型响应超时']) for w in c['warnings'])
        call_delta=calls[call_start:];request_delta=requests[request_start:]
        real_call_ok=(len(call_delta)==1 and call_delta[0]['status']=='response_received' and
                      len(request_delta)==1 and request_delta[0]['status']=='response_received' and
                      request_delta[0]['identity_matches_runtime'] and out.get('mode')=='model' and not failed)
        checks={'real_model_call_succeeded':real_call_ok,'user_fact_not_invented':all(p.get('evidence') for p in proposals.values() if p['status']=='explicit')}
        if i>=1:checks['exclusion_retained']=proposals.get('spec.boundary.excluded_topics',{}).get('value')==['爬虫']
        if i==2:checks['clear_not_revived']=out['field_state_updates'].get('spec.current_level',{}).get('status')=='cleared'
        if i==3:checks['negation_preserved']='不会 Python' in str(proposals.get('spec.current_level',{}).get('value',''))
        rows.append(dict(turn=i,input=message,checks=checks,output=out,
            model_calls=deepcopy(call_delta),provider_requests=deepcopy(request_delta)));states.update(out['field_state_updates'])
        turns.append(dict(message=message,clarification=c,created_at='2026-10-09T00:00:00Z'))
        print(('PASS ' if all(checks.values()) else 'FAIL ')+'turn '+str(i),flush=True)
        if not real_call_ok:break
    folder=ROOT/'artifacts/reports'/('goal-field-acceptance-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'));folder.mkdir(parents=True)
    report=dict(provider=runtime.provider_id,model=runtime.text_model,
        maximum_model_calls=4,actual_model_calls=len(calls),actual_http_requests=len(requests),
        transport_responses_received=sum(row['status']=='response_received' for row in calls),
        search_calls=0,automatic_retries=0,daily_database_written=False,
        calls=calls,provider_requests=requests,
        token_totals={'input_tokens':sum(r['input_tokens'] for r in calls) if calls and all(r['input_tokens'] is not None for r in calls) else None,
                      'output_tokens':sum(r['output_tokens'] for r in calls) if calls and all(r['output_tokens'] is not None for r in calls) else None},
        evidence_scope='synthetic text; field consistency only, not general-domain understanding',rows=rows)
    report['elapsed_seconds']=round(perf_counter()-started,3)
    (folder/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(folder)
    return int(any(not all(row['checks'].values()) for row in rows))


if __name__=='__main__':raise SystemExit(main())
