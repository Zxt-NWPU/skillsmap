import assert from 'node:assert/strict';
import { chromium } from 'playwright';
import { mkdir, writeFile } from 'node:fs/promises';
import { goal as fixtureGoal,graph as fixtureGraph } from './candidate-review-fixture.mjs';
import { learningAdviceFixture } from './learning-advice-fixture.mjs';
const url=process.env.SKILLSMAP_TEST_URL||'http://127.0.0.1:5173/',origin=new URL(url).origin;
const out=process.env.SKILLSMAP_TEST_ARTIFACT_DIR||'../../artifacts/reports/learning-footprints-20261015/browser';
await mkdir(out,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.SKILLSMAP_BROWSER_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe'});
const page=await browser.newPage({viewport:{width:1600,height:1000},reducedMotion:'reduce'});page.setDefaultTimeout(12000);
if(process.env.SKILLSMAP_TEST_LOW_POWER==='true')await page.addInitScript(()=>{Object.defineProperty(navigator,'hardwareConcurrency',{get:()=>2});Object.defineProperty(navigator,'deviceMemory',{get:()=>2});});
const errors=[],external=[],writes=[],reads=[];
page.on('pageerror',e=>errors.push(e.stack||e.message));
const goal=structuredClone(fixtureGoal);goal.goal_version=1;
const other={...structuredClone(goal),goal_id:'other-goal',spec:{...goal.spec,title:'另一个学习目标'}};
const graph={...structuredClone(fixtureGraph),goal_id:goal.goal_id,goal_version:1};
const stamp='2026-10-15T00:00:00Z',hash='a'.repeat(64);
let changed=false,slow=false;
const counts=(self_report=0,exercise=0,project=0,assessment=0)=>({self_report,exercise,project,assessment});
const summary=(node_id,status,c,total_count,stale_count=0)=>({node_id,status,counts:c,total_count,active_count:total_count-stale_count,stale_count,replaced_count:0,latest_at:total_count?stamp:null});
const summaries=()=>[summary('foundation','reported',counts(1),1),summary('goal-node',changed?'needs_recheck':'project',counts(0,20,1),21,changed?21:0),summary('legacy','needs_recheck',counts(0,1),1,1)];
const code='  result = a + b\n  print("你好", result)  ';
const practice={record_id:'project-record',question_id:'project-question',goal_id:goal.goal_id,activity:'project',stage:'feedback',question:'## 合并名单\n提交代码，保留重复项。',coverage:['列表'],created_at:stamp,feedback:'**保留重复项的方式正确。**\n下一步练习循环处理。',outcome:'looks_correct',answer:JSON.stringify([{item_id:'code',answer:code}]),independence:'assisted',grading_mode:'ai_feedback',items:[{item_id:'code',kind:'text',prompt:'提交代码',coverage:['列表']}],responses:[{item_id:'code',answer:code}],validity:{status:'current',reason:null,method:'node-content-v1'}};
const records=Array.from({length:21},(_,i)=>({record_id:`record-${i}`,reference_id:i===0?'project-record':`practice-${i}`,node_id:'goal-node',kind:i===0?'project':'exercise',created_at:stamp,status:'current',conversation_id:'history-thread',practice:{...structuredClone(practice),record_id:`practice-${i}`,activity:i===0?'project':'exercise'}}));
const event={event_id:'self-report',goal_id:goal.goal_id,node_id:'foundation',scope:graph.nodes[0].scope,kind:'self_report',note:'我已经练过变量和函数。',occurred_at:stamp,recorded_at:stamp,supersedes_event_id:null,assessment:null};
await page.addInitScript(()=>localStorage.setItem('skillsmap.ui.data-mode.v1','account'));
await page.route('**/*',async route=>{
  const req=route.request(),u=new URL(req.url()),path=u.pathname.slice(7);
  if(u.origin!==origin){external.push(u.href);return route.abort();}
  if(!u.pathname.startsWith('/api/v1'))return route.continue();
  const json=value=>route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(value)});
  const g=path.includes(other.goal_id)?other:goal;
  if(req.method()!=='GET'){
    writes.push(path);const body=req.postDataJSON();
    if(path.endsWith('/view-state'))return json({...body.state,view_version:body.base_view_version+1});
    throw new Error('Unexpected mutation '+path);
  }
  reads.push(path);
  if(path==='/auth/session')return json({user:{user_id:'footprint-user',username:'footprint_test'},csrf_token:'synthetic',algorithm_mode:'member_b_live'});
  if(path==='/ai/status')return json({enabled:true,text_ready:true,vision_ready:true,search_ready:true,text_model:'synthetic',vision_model:'synthetic',search_depth:'native',agent_mode:'model'});
  if(path==='/goals')return json([goal,other]);
  if(path==='/learner-events')return json({items:[],next_cursor:null});
  if(path==='/memories'||path==='/rule-practices'||path.startsWith('/agent-conversations')||path.endsWith('/patch-proposals')||path.endsWith('/jobs')||path.endsWith('/graph-versions'))return json([]);
  if(path.endsWith('/graph'))return json({...graph,goal_id:g.goal_id});
  if(path.endsWith('/view-state'))return json({view_version:0,layout:'map',positions:[],viewport:{x:0,y:0,zoom:.65},focused_node_id:null});
  if(path.endsWith('/learning-advice'))return json(learningAdviceFixture(g,{...graph,goal_id:g.goal_id}));
  if(path.endsWith('/learning-workspace'))return json({goal_id:g.goal_id,goal_version:1,graph_version:1,working_patch_id:null,history_cutoff:stamp,event_count:0,decision_basis_id:'synthetic',ledger:{},plan:{status:'ready'},resources:[],unmapped_events:[],warnings:[],node_titles:{},agent_practices:[],node_resources:[]});
  if(path.endsWith('/learning-footprints')){
    const node=u.searchParams.get('node_id'),cursor=u.searchParams.get('cursor');
    if(slow && node==='goal-node')await new Promise(resolve=>setTimeout(resolve,800));
    const list=g===other?[]:node==='goal-node'?records.map(r=>({...r,status:changed?'needs_recheck':'current'})):node==='foundation'?[{record_id:'self',reference_id:'self-report',node_id:node,kind:'self_report',created_at:stamp,status:'current',event}]:[];
    return json({goal_id:g.goal_id,goal_version:1,graph_version:1,working_patch_id:null,snapshot_id:hash,
      nodes:g===other?graph.nodes.map(n=>summary(n.node_id,'unknown',counts(),0)):summaries(),node_id:node,
      records:list.slice(cursor?20:0,cursor?40:20),next_cursor:list.length>20&&!cursor?'page-2':null});
  }
  throw new Error('Unexpected read '+path);
});
try{
  await page.goto(url);await page.locator('.react-flow__node').first().waitFor();
  assert.equal(reads.filter(path=>path.endsWith('/learning-footprints')).length,0,'Closed layer does not read history');
  for(const theme of ['game','water','galaxy','cosmos','lumen']){
    await page.getByLabel('界面主题').selectOption(theme);await page.waitForTimeout(750);
    const expand=page.getByRole('button',{name:'显示知识点',exact:true});if(await expand.count())await expand.click();
    await page.getByRole('button',{name:'查看学习足迹',exact:true}).click();
    const layer=page.getByRole('complementary',{name:'学习足迹图层'});await layer.getByText('3 个知识点 · 23 条记录',{exact:true}).waitFor();
    await layer.getByRole('button',{name:'作品',exact:true}).click();
    assert.equal(await page.locator('.skill-node[data-footprint-match=false]').count(),await page.locator('.react-flow__node').count()-1);
    await page.getByRole('button',{name:'查看合成编程目标的学习足迹',exact:true}).click();
    const history=page.getByRole('dialog',{name:'学习足迹 · 合成编程目标'});
    await history.getByText('保留重复项的方式正确。',{exact:true}).first().waitFor();
    await history.locator('details').first().locator('summary').click();
    assert.equal(await history.locator('.footprint-answer').first().textContent(),code);
    assert(!((await history.textContent())||'').includes('"item_id"'));
    await history.getByRole('button',{name:'查看更多',exact:true}).click();
    await page.waitForFunction(()=>document.querySelectorAll('.footprint-record').length===21);
    const header=await history.locator(':scope>header').boundingBox(),modal=await history.boundingBox();
    assert(header.y>=modal.y-1,'History heading and close button remain visible while paging');
    await history.evaluate(el=>{el.scrollTop=0;});
    await page.screenshot({path:`${out}/history-${theme}.png`});
    await page.getByRole('button',{name:'关闭弹窗',exact:true}).click();
    await layer.getByRole('button',{name:'待更新',exact:true}).click();
    assert.equal(await page.locator('.skill-node[data-footprint-match=true]').count(),await page.locator('.react-flow__node[data-id="legacy"]').count());
    await page.screenshot({path:`${out}/layer-${theme}.png`});
    await page.getByRole('button',{name:'关闭学习足迹',exact:true}).click();
  }
  await page.setViewportSize({width:390,height:844});
  await page.getByRole('button',{name:'查看节点 合成编程目标',exact:true}).click();
  await page.getByRole('button',{name:'查看学习足迹',exact:true}).filter({visible:true}).click();
  const box=await page.locator('.footprint-layer').boundingBox();assert(box.x>=0&&box.x+box.width<=391);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  await page.screenshot({path:`${out}/mobile.png`});
  await page.setViewportSize({width:1600,height:1000});
  await page.getByRole('button',{name:'关闭学习足迹',exact:true}).click();
  changed=true;await page.getByRole('button',{name:'查看学习足迹',exact:true}).click();
  await page.locator('.react-flow__node[data-id="goal-node"] .skill-node[data-footprint=needs_recheck]').waitFor();
  slow=true;
  await page.getByRole('button',{name:'查看合成编程目标的学习足迹',exact:true}).click();
  await page.getByRole('button',{name:'关闭弹窗',exact:true}).click();
  await page.locator('.atlas-domain-row>button').filter({hasText:'编程'}).nth(1).click();
  await page.waitForTimeout(1000);
  assert.equal(await page.locator('.footprint-history').count(),0);
  assert.equal(await page.locator('.skill-node[data-footprint]').count(),0,'Late response cannot mark another goal');
  await page.getByRole('button',{name:'查看学习足迹',exact:true}).click();
  await page.getByText('0 个知识点 · 0 条记录',{exact:true}).waitFor();
  assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
  assert(writes.every(path=>path.endsWith('/view-state')),'Footprints never write learning state or invoke the Agent');
  await writeFile(`${out}/result.json`,JSON.stringify({passed:true,themes:5,model_calls:0,search_calls:0,errors,reads:reads.length,writes},null,2));
  console.log('PASS five-theme footprint filters, actual code/feedback, 21-record paging, stale status, mobile and late cross-goal read protection; 0 external/model/search');
}catch(error){await page.screenshot({path:`${out}/failure.png`});await writeFile(`${out}/failure.json`,JSON.stringify({error:String(error),errors,text:await page.locator('body').innerText()},null,2));throw error;}
finally{await browser.close();}
