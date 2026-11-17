import assert from 'node:assert/strict';
import { chromium } from 'playwright';
import { goal as originalGoal, graph as originalGraph } from './candidate-review-fixture.mjs';
import { learningAdviceFixture } from './learning-advice-fixture.mjs';
import {mkdir,writeFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
const reportDir=(process.env.SKILLSMAP_TEST_ARTIFACT_DIR||fileURLToPath(new URL('../../../artifacts/reports/agent-b-bridge-20261011/browser/',import.meta.url))).replace(/[\\/]?$/, '/');
const goal=structuredClone(originalGoal),graph=structuredClone(originalGraph);
const fullScope={capability_id:'math-vector-dot',coverage:['two-dimensional-dot-product','coordinate-products'],depth:'basic',context:'线性代数基础'};
const scope={...fullScope,coverage:[fullScope.coverage[0]]};
graph.nodes[0].scope=fullScope;
const sourceGoal={...goal,goal_id:'source-goal',spec:{...goal.spec,title:'来源目标'}},sourceGraph={...graph,goal_id:'source-goal'};
const goals=[goal,sourceGoal],graphs={[goal.goal_id]:graph,'source-goal':sourceGraph};
let records=[],links=[],events=[],practiceRows=[],releasePending=false;
let savedView={view_version:0,layout:'map',positions:[],viewport:{x:0,y:0,zoom:.65},focused_node_id:graph.nodes[0].node_id};
const external=[],errors=[],writes=[],learningReads=[],apiRequests=[];
let failNextLearningRead=false,failLearningReads=false,failNextCheckRead=false,delayNodeRead=null;
const learningWorkspace=()=>{
 const latest=events.filter(e=>e.node_id===graph.nodes[0].node_id).at(-1);
 const exact=latest&&latest.scope.coverage.length===fullScope.coverage.length&&fullScope.coverage.every(v=>latest.scope.coverage.includes(v));
 const status=!latest?'unknown':latest.kind==='self_report'?'self_reported':latest.assessment?.independence==='independent'?'verified_independent':'assessment_unknown_independence';
 const targets=latest?[{node_id:graph.nodes[0].node_id,scope:fullScope,matched_scope:exact?fullScope:null,
   evidence_status:status,coverage_status:exact?'matched':'insufficient_or_unmapped',event_refs:[latest.event_id],conflicts:[]}]:[];
 return {goal_id:goal.goal_id,goal_version:goal.goal_version,graph_version:goal.graph_version,history_cutoff:'2026-10-09T00:00:00Z',event_count:events.length,
   ledger:{current_graph_targets:targets,entries:[],unmapped:[]},
   plan:{status:'ready',selected_action:events.length?{target_node_id:graph.nodes[1]?.node_id,kind:'learn',reason:'先完成前置的基础节点。'}:null},
   resources:[{node_id:graph.nodes[0].node_id,resource:{resource_id:'resource-one',title:'合成课程',url:'https://example.com/course',platform:'官方课程',type:'other',difficulty:'basic',quality_basis:[],verification_status:'reachable',checked_at:'2026-10-09T00:00:00Z'},ranking:{match_score:0.8,reasons:['explicit_node_match']}}],
   node_titles:Object.fromEntries(graph.nodes.map(n=>[n.node_id,n.title])),unmapped_events:[],warnings:[],agent_plan:null,agent_plan_stale:false,
   agent_plan_stale_reasons:[],agent_practices:[],agent_abilities:[],working_patch_id:null};
};
const practiceTemplate={check_id:'practice-template',scope:fullScope,question:'向量的点积结果是多少？',choices:['11','12'],rubric_version:'practice-v1',status:'offered',grading_mode:'deterministic'};
const browser=await chromium.launch({executablePath:process.env.SKILLSMAP_BROWSER_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const p=await browser.newPage({viewport:{width:1600,height:1000},reducedMotion:'reduce'});
p.on('pageerror',e=>errors.push(e.message));
const base=process.env.SKILLSMAP_TEST_URL||'http://127.0.0.1:5173/',origin=new URL(base).origin;
await p.addInitScript(()=>localStorage.setItem('skillsmap.ui.data-mode.v1','account'));
await p.route('**/*',async route=>{
 const request=route.request(),url=new URL(request.url()),path=url.pathname.slice(7),json=value=>route.fulfill({json:value});
 if(url.origin!==origin){external.push(url.href);return route.abort();}
 if(!url.pathname.startsWith('/api/v1/'))return route.continue();
 apiRequests.push({method:request.method(),path});
 if(request.method()==='PUT'&&path.endsWith('/view-state')){
   const body=request.postDataJSON();assert.equal(body.base_view_version,savedView.view_version);
   savedView={...body.state,view_version:savedView.view_version+1};return json(savedView);
 }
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
   failNextCheckRead=true;
   return json(events[0]);
  }
  if(path==='/rule-practices'){
   const practice={practice_id:'practice-test',goal_id:body.goal_id,node_id:body.node_id,check:{...practiceTemplate,check_id:'practice-check'},answer:null,outcome:null,
    created_at:'2026-10-09T00:06:00Z',updated_at:'2026-10-09T00:06:00Z',warnings:[]};practiceRows.unshift(practice);return json(practice);
  }
  if(path==='/rule-practices/practice-test/answers'){
   const practice=practiceRows[0];practice.answer=body;practice.check.status='answered';practice.outcome={result:'passed',independence:'unknown',coverage:fullScope.coverage,
    grading_mode:'deterministic',rubric_version:'practice-v1'};practice.updated_at='2026-10-09T00:07:00Z';failNextLearningRead=true;return json(practice);
  }
  if(path==='/learner-events'){
   const e={event_id:`self-${events.length+1}`,goal_id:body.goal_id,node_id:body.node_id,scope:body.scope,kind:'self_report',note:body.note,
    occurred_at:body.occurred_at,recorded_at:'2026-10-09T00:05:00Z',supersedes_event_id:body.supersedes_event_id,assessment:null};
   events.push(e);return json(e);
  }
  if(path==='/capability-transfers'){
   links=[{...body,transfer_id:'transfer-test',source_scope:scope,target_scope:scope,status:'active',reviewed_equivalence:false,warning:'仅复用自述',created_at:'2026-10-09T00:00:00Z',updated_at:'2026-10-09T00:00:00Z'}];return json(links[0]);
  }
  if(path==='/capability-transfers/transfer-test/revoke'){links[0].status='revoked';return json(links[0]);}
  throw Error('Unexpected evidence write '+request.method()+' '+path);
 }
 if(path==='/auth/session')return json({user:{user_id:'owner',username:'synthetic'},csrf_token:'synthetic',algorithm_mode:'member_b_offline'});
 if(path==='/ai/status')return json({enabled:false,text_ready:false,vision_ready:false,search_ready:false,warnings:[]});
 if(path==='/memories'||path==='/user-memories'||path==='/agent-conversations/catalog'||path==='/agent-conversations')return json([]);
 if(path==='/rule-practices/catalog')return json([practiceTemplate]);
 if(path==='/rule-practices')return json(practiceRows);
 if(path.endsWith('/learning-workspace')){
   const nodeId=url.searchParams.get('node_id');learningReads.push(nodeId);
   if(failNextLearningRead||failLearningReads){failNextLearningRead=false;return route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({code:'TEMPORARY',message:'synthetic read interruption'})});}
   const value=learningWorkspace();
   if(delayNodeRead&&nodeId===delayNodeRead.nodeId){const delayed=structuredClone(delayNodeRead.value);await new Promise(resolve=>setTimeout(resolve,450));return json(delayed);}
   if(nodeId&&nodeId!==graph.nodes[0].node_id)value.ledger.current_graph_targets=[];
   return json(value);
 }
 if(path==='/goals')return json(goals);
 if(path==='/learner-events')return json({items:events,next_cursor:null});
 if(path==='/checks')return json(records);
 if(path==='/checks/check-test'){
   if(failNextCheckRead){failNextCheckRead=false;return route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({code:'TEMPORARY',message:'synthetic check read interruption'})});}
   return json(records[0]);
 }
 if(path.endsWith('/evidence-next-step'))return json({status:releasePending?'needs_review':records.length?'waiting':'proposal_ready',
   message:releasePending?'当前地图或证据尚不满足正式检查条件，请先完成对应审核。':records.length?'已有检查或地图任务正在处理，请先恢复已有记录。':'有一道匹配当前范围的检查，可以开始作答。',
   goal_id:goal.goal_id,node_id:graph.nodes[0].node_id,goal_version:goal.goal_version,graph_version:goal.graph_version,
   proposal_token:!releasePending&&!records.length?'a'.repeat(64):null,existing_check_id:records[0]?.check_id??null,
   evidence_status:events.length?'assessment_unknown_independence':'unknown',warnings:['独立性需要实际授权观察。'],proposal_only:true});
 if(path==='/capability-transfers')return json(links);
 if(path.endsWith('/learning-history')){const include=url.searchParams.get('include_records')==='true';return json({goal_id:goal.goal_id,goal_version:goal.goal_version,graph_version:goal.graph_version,exported_at:'2026-10-09T00:00:00Z',records_included:include,learner_events:include?events:[],formal_checks:include?records:[],rule_practices:[],agent_practices:[]});}
 const id=path.split('/')[2],g=goals.find(g=>g.goal_id===id),map=graphs[id];
 if(g&&path.endsWith('/learning-advice'))return json(learningAdviceFixture(g,map,events));
 if(g&&path.endsWith('/graph'))return json(map);
 if(g&&path.endsWith('/view-state'))return json(savedView);
 if(g&&['/jobs','/patch-proposals','/graph-versions'].some(s=>path.endsWith(s)))return json([]);
 throw Error('Unexpected evidence read '+path);
});
const button=name=>p.getByRole('button',{name,exact:true});
try {
 await p.goto(base);await p.locator('.app[data-storage="account"]').waitFor();
 await button(`查看节点 ${graph.nodes[0].title}`).click();
 await p.getByText('能力未知',{exact:true}).first().waitFor();
 assert.equal(await p.locator('.skill-node.checked').count(),0,'A new account starts with unknown ability');
 const course=p.getByRole('link',{name:'合成课程',exact:false});await course.waitFor();
 assert.equal(await course.getAttribute('href'),'https://example.com/course');
 assert((await course.textContent()).includes('入门'),'Known difficulty is readable Chinese');
 assert(!(await course.textContent()).includes('任务匹配'),'Ranking metadata stays out of the resource card');
 const readsBeforeAnswer=learningReads.length;
 await button('账号空间').click();await p.locator('.advanced-tools summary').click();await button('记录与复用').click();
 await button('开始正式检查').click();await p.getByRole('textbox',{name:'正式检查答案'}).fill('11');
 await button('提交检查答案').click();
 await p.getByText('操作已保存，最新状态暂未读取。请重试读取，不要重复提交。',{exact:false}).waitFor();
 assert.equal(await button('提交检查答案').isDisabled(),true,'A saved answer cannot be submitted again when its readback fails');
 assert.equal(writes.filter(w=>w.path==='/checks/check-test/answers').length,1);
 await p.getByRole('dialog').getByRole('button',{name:'重试读取',exact:true}).click();
 await p.getByText('本题通过 · 独立性尚未核验。结果仅覆盖题目范围。',{exact:true}).waitFor();
 assert.ok(learningReads.length>readsBeforeAnswer,'A formal result refreshes LearningWorkspace');
 assert.equal(writes.filter(w=>w.path.endsWith('/evidence-next-step/start')).length,1);
 assert.equal(await button('开始正式检查').isDisabled(),true,'Existing check prevents duplicate creation');
 assert.equal(writes.filter(w=>w.path==='/checks/check-test/answers').length,1);
 await p.getByRole('combobox',{name:'能力来源目标'}).selectOption('source-goal');
 await p.getByRole('combobox',{name:'能力来源节点'}).selectOption(graph.nodes[0].node_id);
 await button('确认复用相同范围的自述').click();await button('撤销这项复用').click();await p.getByText(/revoked · 仅复用自述/).waitFor();
 await button('读取完整学习记录').click();assert.equal(events.length,1);
 await p.getByRole('checkbox',{name:'包含学习记录、练习答案与个人说明'}).uncheck();await button('读取完整学习记录').click();
 await p.getByText('自述/检查事件 0，正式检查 0，规则练习 0，AI练习记录 0，项目实践记录 0。',{exact:true}).waitFor();
 const downloaded=p.waitForEvent('download');await button('下载学习记录 JSON').click();const d=await downloaded;assert.equal(d.suggestedFilename(),'skillsmap-learning-history.json');
 await button('关闭弹窗').click();await p.getByRole('button',{name:'账号空间',exact:true}).click();await p.locator('.advanced-tools summary').click();await button('记录与复用').click();
 await button('恢复当前节点检查').click();await p.getByText('本题通过 · 独立性尚未核验。结果仅覆盖题目范围。',{exact:true}).waitFor();
 await button('关闭弹窗').click();releasePending=true;await p.getByRole('button',{name:'账号空间',exact:true}).click();await p.locator('.advanced-tools summary').click();await button('记录与复用').click();
 await p.getByText('当前地图或证据尚不满足正式检查条件，请先完成对应审核。',{exact:true}).waitFor();
 assert.equal(await button('开始正式检查').isDisabled(),true,'Unreviewed graph cannot create a check');
 assert.equal(writes.filter(w=>w.path.endsWith('/evidence-next-step/start')).length,1);
 await button('关闭弹窗').click();
 await button(`查看节点 ${graph.nodes[0].title}`).click();
 await p.getByText('当前范围尚未匹配',{exact:true}).first().waitFor();
 assert.equal(await p.locator('.skill-node.checked').count(),0,'A narrow passing check does not verify the whole node');
 await button('账号空间').click();await p.locator('.advanced-tools summary').click();await button('学习建议').click();
 await p.locator('.journey-next').getByText(graph.nodes[1].title,{exact:true}).waitFor();
 assert.ok((await p.locator('.journey-next').innerText()).includes('规则建议'));

 await button('技能地图').click();
 await button(`查看节点 ${graph.nodes[0].title}`).click();
 await button('我已学过').click();
 await p.getByLabel('学习说明',{exact:true}).fill('合成完整范围自述');
 await button('确认保存自述').click();
 await p.getByRole('dialog').waitFor({state:'hidden'});
 await p.getByText('自述未验证',{exact:true}).first().waitFor();
 const savedReport=events.find(e=>e.kind==='self_report');assert.ok(savedReport);
 assert.equal(savedReport.assessment,null,'A self-report stays separate from assessment evidence');

 await button('个人记忆').click();
 const savedEvents=p.locator('.library-learning-events');
 await savedEvents.getByText('合成完整范围自述',{exact:true}).waitFor();
 await savedEvents.getByRole('button',{name:'更正这条自述',exact:true}).click();
 await p.getByRole('checkbox',{name:fullScope.coverage[1],exact:true}).uncheck();
 await p.getByLabel('学习说明',{exact:true}).fill('合成更正后的窄范围自述');
 await button('保存更正').click();
 await p.getByRole('dialog').waitFor({state:'hidden'});
 const correction=events.find(e=>e.supersedes_event_id===savedReport.event_id);
 assert.ok(correction);assert.deepEqual(correction.scope.coverage,[fullScope.coverage[0]]);
 await button('技能地图').click();
 await button(`查看节点 ${graph.nodes[0].title}`).click();
 await button(`查看节点 ${graph.nodes[0].title}`).click();
 await p.getByText('当前范围尚未匹配',{exact:true}).first().waitFor();
 assert.equal(await p.locator('.skill-node.checked').count(),0,'A correction narrows current evidence and preserves the historical event');

 const readsBeforePractice=learningReads.length;failLearningReads=true;
 await button('简单自查').click();
 await button('开始练习').click();
 await p.getByRole('button',{name:'11',exact:true}).click();
 await button('提交答案').click();
 await p.getByRole('dialog').locator('.check-result').getByText('本题通过',{exact:true}).waitFor();
 assert.ok(learningReads.length>readsBeforePractice,'Submitting ordinary practice reloads the backend workspace');
 await button('继续学习').click();
 await button('账号空间').click();await p.locator('.advanced-tools summary').click();await button('学习建议').click();
 await p.locator('.journey-learning-status').getByText('学习建议读取失败，已保存的学习记录仍保留。',{exact:false}).waitFor();
 assert.equal(writes.filter(w=>w.path==='/rule-practices/practice-test/answers').length,1);
 failLearningReads=false;
 await p.locator('.journey-learning-status').getByRole('button',{name:'重试读取',exact:true}).click();
 await p.locator('.journey-learning-status').waitFor({state:'detached'});
 await button('技能地图').click();await button(`查看节点 ${graph.nodes[0].title}`).click();
 await button(`查看节点 ${graph.nodes[0].title}`).click();
 await p.getByText('当前范围尚未匹配',{exact:true}).first().waitFor();
 assert.equal(writes.filter(w=>w.path==='/rule-practices/practice-test/answers').length,1,'Read retry cannot submit practice again');

 const workspaceNode=graph.nodes[0].node_id;
 const delayed={...learningWorkspace(),ledger:{current_graph_targets:[{node_id:workspaceNode,scope:fullScope,matched_scope:fullScope,evidence_status:'self_reported',coverage_status:'matched',event_refs:['late-old-snapshot'],conflicts:[]}]}};
 delayNodeRead={nodeId:workspaceNode,value:delayed};
 await button(`查看节点 ${graph.nodes[1].title}`).click();
 await button(`查看节点 ${graph.nodes[0].title}`).click();
 await p.waitForTimeout(50);
 await button(`查看节点 ${graph.nodes[1].title}`).click();
 await p.waitForTimeout(550);
 await p.getByText('能力未知',{exact:true}).first().waitFor();
 assert.equal(await p.locator('.skill-node.reported.active').count(),0,'A delayed response for the previous node cannot overwrite the current node');
 delayNodeRead=null;

 const writesBeforeReload=writes.length,modelsBeforeReload=writes.filter(w=>w.path==='/ai/chat').length;
 await p.reload();await p.locator('.app[data-storage="account"]').waitFor();
 await button('个人记忆').click();await p.locator('.account-library').waitFor();
 assert.equal(writes.length,writesBeforeReload,'Reload and tab restore do not repeat learning writes');
 assert.equal(writes.filter(w=>w.path==='/ai/chat').length,modelsBeforeReload,'Reload and tab restore do not call a model');
 assert.equal(apiRequests.filter(r=>/search|tavily/i.test(r.path)).length,0,'No search endpoint is requested');
 assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
 await mkdir(reportDir,{recursive:true});
 await p.screenshot({path:reportDir+'evidence-pending.png',fullPage:true});
 await writeFile(reportDir+'evidence-result.json',JSON.stringify({status:'passed',checks:['new_account_unknown','ranked_resources_from_learning_workspace','scoped_check_refresh','saved_answer_read_retry_without_duplicate','unknown_independence_not_verified','partial_scope_not_node_mastery','rule_advice_after_check','self_report_refresh_unverified','correction_recomputes_current_scope','ordinary_practice_refresh_and_read_retry','fast_node_switch_discards_old_read','reload_and_tabs_no_model_calls','restore_check','duplicate_block','pending_release_block','transfer_revoke','private_history_export'],workspace_reads:learningReads.length,external_requests:external.length,model_calls:apiRequests.filter(r=>r.path==='/ai/chat').length,search_calls:apiRequests.filter(r=>/search|tavily/i.test(r.path)).length,writes},null,2));
 console.log('PASS learning feedback loop, scope-aware evidence refresh, correction and stale-response protection; zero external/model/search calls');
}catch(error){
 await mkdir(reportDir,{recursive:true});
 await p.screenshot({path:reportDir+'evidence-failure.png',fullPage:true});
 await writeFile(reportDir+'evidence-failure.json',JSON.stringify({errors,external,writes,text:await p.locator('body').innerText(),error:String(error)},null,2));
 throw error;
}finally{await browser.close();}
