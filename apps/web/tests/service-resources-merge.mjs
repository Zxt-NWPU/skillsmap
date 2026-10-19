import assert from 'node:assert/strict';
import { chromium } from 'playwright';
import { mkdir, writeFile } from 'node:fs/promises';
import { goal as fixtureGoal, graph as fixtureGraph } from './candidate-review-fixture.mjs';
import { learningAdviceFixture } from './learning-advice-fixture.mjs';

// Synthetic HTTP interception only. Never sends a request to a model or search.
const url=process.env.SKILLSMAP_TEST_URL||'http://127.0.0.1:5173/';
const origin=new URL(url).origin;
const out=process.env.SKILLSMAP_TEST_ARTIFACT_DIR||'../../artifacts/reports/service-resources-merge/browser';
await mkdir(out,{recursive:true});
const browser=await chromium.launch({executablePath:process.env.SKILLSMAP_BROWSER_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const page=await browser.newPage({viewport:{width:1600,height:1000},reducedMotion:'reduce'});
const lowPower=process.env.SKILLSMAP_TEST_LOW_POWER==='true';
await page.addInitScript(low=>{
  Object.defineProperty(navigator,'hardwareConcurrency',{get:()=>low?2:8});
  Object.defineProperty(navigator,'deviceMemory',{get:()=>low?2:8});
},lowPower);
page.setDefaultTimeout(12000);
const errors=[],external=[],writes=[];
page.on('pageerror',error=>errors.push(error.stack||error.message));
const goal={...structuredClone(fixtureGoal),graph_version:0};
const other={...structuredClone(goal),goal_id:'source-map',spec:{...goal.spec,title:'循环项目'}};
const sourceNodes=fixtureGraph.nodes.map(n=>({...structuredClone(n),node_id:'source-'+n.node_id,
  ...(n.kind==='goal'?{title:other.spec.title}:{})}));
let merged=false;
const stamp='2026-10-15T00:00:00Z';
const patchFor=(g,nodes,id)=>({patch_id:id,goal_id:g.goal_id,base_goal_version:g.goal_version,base_graph_version:0,
  kind:'expand',status:'proposed',created_at:stamp,operations:nodes.map(value=>({op:'add_node',value})),
  sources:fixtureGraph.sources,source_versions:[],node_mappings:[],reason:'合成地图',warnings:[],orphaned_node_ids:[],
  validation:{structural:'passed',semantic:'pending',issues:[]},content_status:'sourced'});
const original=patchFor(goal,fixtureGraph.nodes,'target-patch');
const source=patchFor(other,sourceNodes,'source-patch');
const imported=sourceNodes.map(n=>({...structuredClone(n),node_id:'import-'+n.node_id,kind:n.kind==='goal'?'topic':n.kind}));
const mergedPatch=patchFor(goal,[...fixtureGraph.nodes,...imported],'merged-patch');
const jobFor=p=>({job_id:'job-'+p.patch_id,goal_id:p.goal_id,status:'succeeded',result_patch_id:p.patch_id,
  created_at:p.created_at,error:null,automatic:true,automatic_publication:'pending'});
const sourceRef=(id,title)=>({source_id:id,title,url:'https://example.com/'+id,verification_status:'unverified',checked_at:null});
const links=[sourceRef('table','colspan="2">Περιγραφή <td>Τίτλος</td>'),sourceRef('heading','<h1 align="center">Learning How to Learn</h1>')];
const thread={conversation_id:'outage-thread',conversation_version:2,goal_id:goal.goal_id,goal_conversation_id:null,
  autonomous:true,title:'列表学习',updated_at:stamp,messages:[{message_id:'user',role:'user',content:'帮我学习列表',node_id:null,context_title:null,created_at:stamp,actions:[]}],
  runs:[{run_id:'unavailable-run',status:'failed',error:'AI服务暂不可用，请稍后再试。',model_calls:1,search_calls:0,job_id:null,created_at:stamp,updated_at:stamp}]};
await page.addInitScript(()=>{localStorage.setItem('skillsmap.ui.data-mode.v1','account');});
await page.route('**/*',async route=>{
  const req=route.request(),parsed=new URL(req.url()),path=parsed.pathname.slice(7);
  if(parsed.origin!==origin){external.push(parsed.href);return route.abort();}
  if(!parsed.pathname.startsWith('/api/v1'))return route.continue();
  const json=value=>route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(value)});
  const g=path.includes(other.goal_id)?other:goal;
  const p=g===other?source:merged?mergedPatch:original;
  if(req.method()!=='GET'){
    const body=req.postDataJSON();writes.push({path,body});
    if(path===`/goals/${goal.goal_id}/merge`){
      assert.equal(body.source_goal_id,other.goal_id);assert.equal(body.working_patch_id,'target-patch');
      assert.equal(body.source_working_patch_id,'source-patch');merged=true;
      return route.fulfill({status:201,contentType:'application/json',body:JSON.stringify({patch_id:mergedPatch.patch_id,job_id:jobFor(mergedPatch).job_id,node_count:6,edge_count:0})});
    }
    if(path.endsWith('/view-state'))return json({...body.state,view_version:body.base_view_version+1});
    throw new Error('Unexpected write '+path);
  }
  if(path==='/auth/session')return json({user:{user_id:'synthetic-merge',username:'synthetic_merge'},csrf_token:'synthetic',algorithm_mode:'member_b_live'});
  if(path==='/ai/status')return json({enabled:true,text_ready:true,vision_ready:true,search_ready:true,text_model:'synthetic',vision_model:'synthetic',search_depth:'native',agent_mode:'model'});
  if(path==='/goals')return json([goal,other]);
  if(path==='/learner-events')return json({items:[],next_cursor:null});
  if(path==='/memories'||path==='/rule-practices'||path.endsWith('/graph-versions'))return json([]);
  if(path==='/agent-conversations/catalog')return json([]);
  if(path==='/agent-conversations')return json(parsed.searchParams.has('unbound')?[]:[thread]);
  if(path.startsWith('/agent-conversations/'))return json(thread);
  if(path.endsWith('/patch-proposals'))return json([p]);
  if(path.endsWith('/jobs'))return json([jobFor(p)]);
  if(path.startsWith('/patches/'))return json(p);
  if(path.endsWith('/view-state'))return json({view_version:0,layout:'map',positions:[],viewport:{x:0,y:0,zoom:.65},focused_node_id:null});
  if(path.endsWith('/learning-advice'))return json(learningAdviceFixture(g,null));
  if(path.endsWith('/learning-workspace'))return json({goal_id:g.goal_id,goal_version:g.goal_version,graph_version:0,
    history_cutoff:stamp,event_count:0,decision_basis_id:'synthetic-basis',ledger:{},plan:{status:'ready',selected_action:null},
    resources:links.map(source=>({resource:{...source,platform:'外部来源',difficulty:'unknown'},ranking:{reasons:['title_term_match_only']}})),
    node_resources:[],agent_plan:null,agent_plan_stale:false,agent_plan_stale_reasons:[],agent_practices:[],reviews:[],warnings:[],unmapped_events:[],node_titles:{}});
  throw new Error('Unexpected read '+path);
});
try{
  await page.goto(url);await page.locator('.react-flow__node').first().waitFor();
  for(const theme of ['game','water','galaxy','cosmos','lumen']){
    await page.getByLabel('界面主题').selectOption(theme);await page.waitForTimeout(750);
    await page.locator('.react-flow__node').first().click();
    const card=page.getByRole('link',{name:'Learning How to Learn',exact:false});await card.waitFor();
    assert.equal(await page.getByRole('link',{name:/Περιγραφή/}).count(),0);
    assert(!((await card.textContent())||'').includes('unknown'));
    assert(!((await card.textContent())||'').includes('任务匹配'));
    assert(!((await card.textContent())||'').includes('<h1'));
    await page.getByRole('button',{name:'知识关系',exact:true}).click();
    assert(!(await page.locator('body').innerText()).includes('三类关系共同'));
    await page.getByRole('button',{name:'学习与资源',exact:true}).click();
    await page.screenshot({path:`${out}/resources-${theme}.png`});
  }
  await page.getByRole('button',{name:'合并同领域地图',exact:true}).click();
  await page.getByRole('dialog',{name:'合并同领域的目标树'}).getByRole('button',{name:/循环项目/}).click();
  await page.locator('.react-flow__node').getByText('循环项目',{exact:true}).waitFor();
  await page.getByRole('button',{name:/^显示(?:全部)?知识点$/}).click();
  await page.waitForFunction(()=>document.querySelectorAll('.react-flow__node').length===6);
  assert.equal(writes.filter(w=>w.path.endsWith('/merge')).length,1);
  await page.screenshot({path:`${out}/merged-map.png`});
  await page.getByRole('button',{name:'与 AI 一起规划',exact:true}).first().click();
  await page.getByText('AI服务暂不可用，请稍后再试。',{exact:true}).waitFor();
  const before=writes.length;await page.waitForTimeout(1500);
  assert.equal(writes.filter(w=>!w.path.endsWith('/view-state')).length,1,'Outage restoration never replays a model request');
  await page.screenshot({path:`${out}/service-unavailable.png`});
  await page.getByRole('button',{name:'关闭提示',exact:true}).click();
  await page.reload();await page.locator('.react-flow__node').first().waitFor();
  await page.getByRole('button',{name:'与 AI 一起规划',exact:true}).first().click();
  await page.getByPlaceholder('告诉我你的目标，或继续问一个问题…').waitFor();await page.waitForTimeout(500);
  assert.equal(await page.getByText('AI服务暂不可用，请稍后再试。',{exact:true}).count(),0,'Dismissed old failures stay dismissed after refresh');
  thread.runs[0].run_id='another-failed-run';
  await page.reload();await page.locator('.react-flow__node').first().waitFor();
  await page.getByRole('button',{name:'与 AI 一起规划',exact:true}).first().click();
  await page.getByText('AI服务暂不可用，请稍后再试。',{exact:true}).waitFor();
  assert.equal(writes.filter(w=>!w.path.endsWith('/view-state')).length,1,'Refresh/new error never replays a model request');
  assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
  await writeFile(`${out}/result.json`,JSON.stringify({passed:true,themes:5,low_power:lowPower,model_calls:0,search_calls:0,writes:writes.map(w=>w.path),errors},null,2));
  console.log(`PASS five-theme resource metadata, concise relations, merge entry/instant projection, restored outage without retry; low_power=${lowPower}; 0 external requests`);
}catch(error){
  await page.screenshot({path:`${out}/failure.png`});
  await writeFile(`${out}/failure.json`,JSON.stringify({error:String(error),errors,text:await page.locator('body').innerText()},null,2));
  throw error;
}finally{await browser.close();}
