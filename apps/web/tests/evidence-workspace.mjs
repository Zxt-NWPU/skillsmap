import assert from 'node:assert/strict';
import { chromium } from 'playwright';
import { goal as originalGoal, graph as originalGraph } from './candidate-review-fixture.mjs';
import { learningAdviceFixture } from './learning-advice-fixture.mjs';
import {mkdir,writeFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
const reportDir=(process.env.SKILLSMAP_TEST_ARTIFACT_DIR||fileURLToPath(new URL('../../../artifacts/reports/agent-b-bridge-20261011/browser/',import.meta.url))).replace(/[\\/]?$/, '/');
const goal=structuredClone(originalGoal),graph=structuredClone(originalGraph);
const scope={capability_id:'math-vector-dot',coverage:['two-dimensional-dot-product'],depth:'basic',context:'线性代数基础'};
graph.nodes[0].scope=scope;
const sourceGoal={...goal,goal_id:'source-goal',spec:{...goal.spec,title:'来源目标'}},sourceGraph={...graph,goal_id:'source-goal'};
const goals=[goal,sourceGoal],graphs={[goal.goal_id]:graph,'source-goal':sourceGraph};
let records=[],links=[],events=[],releasePending=false;
const external=[],errors=[],writes=[];
const browser=await chromium.launch({executablePath:process.env.SKILLSMAP_BROWSER_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const p=await browser.newPage({viewport:{width:1600,height:1000},reducedMotion:'reduce'});
p.on('pageerror',e=>errors.push(e.message));
const base=process.env.SKILLSMAP_TEST_URL||'http://127.0.0.1:5173/',origin=new URL(base).origin;
await p.addInitScript(()=>localStorage.setItem('skillsmap.ui.data-mode.v1','account'));
await p.route('**/*',route=>{
 const request=route.request(),url=new URL(request.url()),path=url.pathname.slice(7),json=value=>route.fulfill({json:value});
 if(url.origin!==origin){external.push(url.href);return route.abort();}
 if(!url.pathname.startsWith('/api/v1/'))return route.continue();
 if(request.method()!=='GET'){
  const body=request.postDataJSON();writes.push({path,body});assert(request.headers()['x-csrf-token']);assert(request.headers()['idempotency-key']);
  if(path===`/goals/${goal.goal_id}/evidence-next-step/start`){
   assert.equal(body.base_goal_version,goal.goal_version);assert.equal(body.base_graph_version,goal.graph_version);
   assert.equal(body.node_id,graph.nodes[0].node_id);assert.equal(body.proposal_token,'a'.repeat(64));
   assert.equal(body.scope,undefined,'Scope is server-derived, not supplied by the browser');
   const record={check_id:'check-test',check_version:1,goal_id:goal.goal_id,node_id:graph.nodes[0].node_id,goal_version:goal.goal_version,graph_version:goal.graph_version,
    check:{check_id:'check-test',scope,question:'[1,2]与[3,4]的点积是多少？',choices:[],rubric_version:'fixture-v1',status:'offered',grading_mode:'deterministic'},
    answer:null,outcome:null,event_ids:[],observer_assigned:false,can_review:false,review_materials:null,created_at:'2026-10-09T00:00:00Z',updated_at:'2026-10-09T00:00:00Z',warnings:[]};
   records=[record];return json(record);
  }
  if(path==='/checks/check-test/answers'){
   const r=records[0];r.answer=body;r.check.status='answered';r.check_version=2;
   r.outcome={check_id:r.check_id,rubric_version:'fixture-v1',result:'passed',grading_mode:'deterministic',independence:'unknown',coverage:scope.coverage};r.event_ids=['event-test'];
   events=[{event_id:'event-test',goal_id:goal.goal_id,node_id:r.node_id,scope,kind:'assessment',note:'合成检查结果',occurred_at:r.created_at,recorded_at:r.created_at,supersedes_event_id:null,assessment:r.outcome}];
   return json(events[0]);
  }
  if(path==='/capability-transfers'){
   links=[{...body,transfer_id:'transfer-test',source_scope:scope,target_scope:scope,status:'active',reviewed_equivalence:false,warning:'仅复用自述',created_at:'2026-10-09T00:00:00Z',updated_at:'2026-10-09T00:00:00Z'}];return json(links[0]);
  }
  if(path==='/capability-transfers/transfer-test/revoke'){links[0].status='revoked';return json(links[0]);}
  throw Error('Unexpected evidence write '+path);
 }
 if(path==='/auth/session')return json({user:{user_id:'owner',username:'synthetic'},csrf_token:'synthetic',algorithm_mode:'member_b_offline'});
 if(path==='/ai/status')return json({enabled:false,text_ready:false,vision_ready:false,search_ready:false,warnings:[]});
 if(path==='/user-memories'||path==='/agent-conversations/catalog'||path==='/agent-conversations'||path.endsWith('/rule-practices'))return json([]);
 if(path.endsWith('/learning-workspace'))return json({ledger:{current_graph_targets:[],entries:[],unmapped:[]},agent_plan:null,agent_practices:[],agent_abilities:[],resources:[],wiki:null,capability_transfers:[]});
 if(path==='/goals')return json(goals);
 if(path==='/learner-events')return json({items:events,next_cursor:null});
 if(path==='/checks')return json(records);
 if(path==='/checks/check-test')return json(records[0]);
 if(path.endsWith('/evidence-next-step'))return json({status:releasePending?'needs_review':records.length?'waiting':'proposal_ready',
   message:releasePending?'当前地图或证据尚不满足正式检查条件，请先完成对应审核。':records.length?'已有检查或地图任务正在处理，请先恢复已有记录。':'有一道匹配当前范围的检查，可以开始作答。',
   goal_id:goal.goal_id,node_id:graph.nodes[0].node_id,goal_version:goal.goal_version,graph_version:goal.graph_version,
   proposal_token:!releasePending&&!records.length?'a'.repeat(64):null,existing_check_id:records[0]?.check_id??null,
   evidence_status:events.length?'assessment_unknown_independence':'unknown',warnings:['独立性需要实际授权观察。'],proposal_only:true});
 if(path==='/capability-transfers')return json(links);
 if(path.endsWith('/learning-history')){const include=url.searchParams.get('include_records')==='true';return json({goal_id:goal.goal_id,goal_version:goal.goal_version,graph_version:goal.graph_version,exported_at:'2026-10-09T00:00:00Z',records_included:include,learner_events:include?events:[],formal_checks:include?records:[],rule_practices:[]});}
 const id=path.split('/')[2],g=goals.find(g=>g.goal_id===id),map=graphs[id];
 if(g&&path.endsWith('/learning-advice'))return json(learningAdviceFixture(g,map,events));
 if(g&&path.endsWith('/graph'))return json(map);
 if(g&&path.endsWith('/view-state'))return json({view_version:0,layout:'map',positions:[],viewport:{x:0,y:0,zoom:.65},focused_node_id:map.nodes[0].node_id});
 if(g&&['/jobs','/patch-proposals','/graph-versions'].some(s=>path.endsWith(s)))return json([]);
 throw Error('Unexpected evidence read '+path);
});
const button=name=>p.getByRole('button',{name,exact:true});
try {
 await p.goto(base);await p.locator('.app[data-storage="account"]').waitFor();await p.getByRole('button',{name:'账号空间',exact:true}).click();await p.locator('.advanced-tools summary').click();await button('记录与复用').click();
 await button('开始正式检查').click();await p.getByRole('textbox',{name:'正式检查答案'}).fill('11');
 await button('提交检查答案').click();await p.getByText('本题通过 · 独立性尚未核验。结果仅覆盖题目范围。',{exact:true}).waitFor();
 assert.equal(writes.filter(w=>w.path.endsWith('/evidence-next-step/start')).length,1);
 assert.equal(await button('开始正式检查').isDisabled(),true,'Existing check prevents duplicate creation');
 assert.equal(writes.filter(w=>w.path==='/checks/check-test/answers').length,1);
 await p.getByRole('combobox',{name:'能力来源目标'}).selectOption('source-goal');
 await p.getByRole('combobox',{name:'能力来源节点'}).selectOption(graph.nodes[0].node_id);
 await button('确认复用相同范围的自述').click();await button('撤销这项复用').click();await p.getByText(/revoked · 仅复用自述/).waitFor();
 await button('读取完整学习记录').click();assert.equal(events.length,1);
 await p.getByRole('checkbox',{name:'包含学习记录、练习答案与个人说明'}).uncheck();await button('读取完整学习记录').click();
 await p.getByText('自述/检查事件 0，正式检查 0，规则练习 0。',{exact:true}).waitFor();
 const downloaded=p.waitForEvent('download');await button('下载学习记录 JSON').click();const d=await downloaded;assert.equal(d.suggestedFilename(),'skillsmap-learning-history.json');
 await button('关闭弹窗').click();await p.getByRole('button',{name:'账号空间',exact:true}).click();await p.locator('.advanced-tools summary').click();await button('记录与复用').click();
 await button('恢复当前节点检查').click();await p.getByText('本题通过 · 独立性尚未核验。结果仅覆盖题目范围。',{exact:true}).waitFor();
 await button('关闭弹窗').click();releasePending=true;await p.getByRole('button',{name:'账号空间',exact:true}).click();await p.locator('.advanced-tools summary').click();await button('记录与复用').click();
 await p.getByText('当前地图或证据尚不满足正式检查条件，请先完成对应审核。',{exact:true}).waitFor();
 assert.equal(await button('开始正式检查').isDisabled(),true,'Unreviewed graph cannot create a check');
 assert.equal(writes.filter(w=>w.path.endsWith('/evidence-next-step/start')).length,1);
 assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
 await mkdir(reportDir,{recursive:true});
 await p.screenshot({path:reportDir+'evidence-pending.png',fullPage:true});
 await writeFile(reportDir+'evidence-result.json',JSON.stringify({status:'passed',checks:['scoped_creation','answer_unknown_independence','restore_check','duplicate_block','pending_release_block','transfer_revoke','private_history_export'],external_requests:external.length,model_calls:0,search_calls:0,writes},null,2));
 console.log('PASS scoped check, restoration, duplicate/pending release blocks, unknown independence, transfer/revocation and private history export; zero external requests');
}catch(error){
 await mkdir(reportDir,{recursive:true});
 await p.screenshot({path:reportDir+'evidence-failure.png',fullPage:true});
 await writeFile(reportDir+'evidence-failure.json',JSON.stringify({errors,external,writes,text:await p.locator('body').innerText(),error:String(error)},null,2));
 throw error;
}finally{await browser.close();}
