// Synthetic HTTP/UI only. No credentials, real learner data, model or search.
import assert from 'node:assert/strict';
import {chromium} from 'playwright';
import {mkdir,writeFile} from 'node:fs/promises';
import {goal as base,graph as baseGraph} from './candidate-review-fixture.mjs';
import {learningAdviceFixture} from './learning-advice-fixture.mjs';
const url=process.env.SKILLSMAP_TEST_URL||'http://127.0.0.1:5173/',origin=new URL(url).origin;
const out=process.env.SKILLSMAP_TEST_ARTIFACT_DIR||'../../artifacts/reports/discovery-20261015/browser';
await mkdir(out,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.SKILLSMAP_BROWSER_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe'});
const page=await browser.newPage({viewport:{width:1600,height:1000},reducedMotion:'reduce'});page.setDefaultTimeout(15000);
if(process.env.SKILLSMAP_TEST_LOW_POWER==='true')await page.addInitScript(()=>{Object.defineProperty(navigator,'hardwareConcurrency',{get:()=>2});Object.defineProperty(navigator,'deviceMemory',{get:()=>2});});
const errors=[],external=[],writes=[],reads=[];page.on('pageerror',e=>errors.push(e.stack||e.message));
const goal={...structuredClone(base),goal_version:1},graph=structuredClone(baseGraph);
const other={...structuredClone(goal),goal_id:'other-goal',spec:{...goal.spec,title:'数据分析目标'}};
const stamp='2026-10-15T00:00:00Z',code='  values = ["你好", "你好"]\n  print(values)  ';
const defaultConfig={daily_minutes:60,days:7,focus_minutes:20};let sprint=null,version=0,hasProject=false,slow=false;
const thread={conversation_id:'discovery-thread',conversation_version:1,goal_id:goal.goal_id,goal_conversation_id:null,autonomous:true,title:goal.spec.title,updated_at:stamp,messages:[],runs:[]};
const q={record_id:'project-record',question_id:'project-question',goal_id:goal.goal_id,activity:'project',stage:'feedback',question:'## 名单作品\n保留重复项，提交代码。',coverage:['列表'],created_at:stamp,feedback:'**重复项保留正确。**\n下一步练习循环。',outcome:'looks_correct',answer:JSON.stringify([{item_id:'code',answer:code}]),independence:'unknown',grading_mode:'ai_feedback',items:[{item_id:'code',kind:'text',prompt:'提交代码',coverage:['列表']}],responses:[{item_id:'code',answer:code}],validity:{status:'current',reason:null,method:'node-content-v1'}};
const record={record_id:'project',reference_id:q.record_id,node_id:'goal-node',kind:'project',created_at:stamp,status:'current',conversation_id:thread.conversation_id,practice:q};
const routeFor=c=>{const perDay=Math.max(1,Math.floor(c.daily_minutes/Math.min(c.daily_minutes,c.focus_minutes))),capacity=perDay*c.days;return{steps:graph.nodes.map((n,i)=>({node_id:n.node_id,title:n.title,required:true,role:i<capacity?'scheduled':'deferred',day:i<capacity?Math.floor(i/perDay)+1:null,prerequisites:[],reason:'目标所需内容'})),capacity,scheduled_count:Math.min(capacity,3),deferred_required_count:Math.max(0,3-capacity),reused_count:0,blocked_count:0,allocated_minutes:Math.min(capacity,3)*Math.min(c.daily_minutes,c.focus_minutes),method:'dependency-focus-slots-v1'};};
const studio=(g=goal,c=sprint?.constraints||defaultConfig)=>{const base=routeFor(sprint?.constraints||defaultConfig),route=routeFor(c);return{goal_id:g.goal_id,goal_version:1,graph_version:1,working_patch_id:null,snapshot_id:'a'.repeat(64),constraints:c,baseline_constraints:sprint?.constraints||defaultConfig,baseline:base,route,changes:route.steps.flatMap((s,i)=>s.role!==base.steps[i].role?[{node_id:s.node_id,title:s.title,before:base.steps[i].role,after:s.role,before_day:base.steps[i].day,after_day:s.day}]:[]),sprint,stages:['diagnose','learn','exercise','project'].map((id,i)=>({id,title:['了解起点','沿路线学习','小练习','作品反馈'][i],done:hasProject})),next_node_id:'foundation',portfolio:hasProject?[record]:[],portfolio_total:hasProject?1:0,exercise_count:hasProject?1:0,project_count:hasProject?1:0,graph_ready:true};};
const blind=(g=goal)=>({goal_id:g.goal_id,goal_version:1,graph_version:1,working_patch_id:null,snapshot_id:'b'.repeat(64),graph_ready:true,next_node_id:'goal-node',counts:{unknown:1,reported:0,practiced:0,needs_work:1,needs_recheck:1,verified:0,conflicted:0},nodes:graph.nodes.map((n,i)=>({node_id:n.node_id,title:n.title,status:['unknown','needs_work','needs_recheck'][i],required:true,downstream_count:2-i,reason:i?'当前目标所需内容':'这处基础连接 2 项后续内容',record_ids:i?['actual-record']:[],dimensions:[],weak_points:i===1?[{record_id:'actual-record',question_id:'q',item_id:'part',feedback:'还需要区分索引和长度。',misconception:'把最后一个索引当成长度',next_step:'换一个列表数一数'}]:[],next_action:i===1?'repair':'diagnose'}))});
const endpoint=(g,n)=>({goal_id:g.goal_id,goal_title:g.spec.title,node_id:n.node_id,title:n.title,scope:n.scope,goal_version:1,graph_version:1,working_patch_id:null});
const bridge={bridge_id:'c'.repeat(64),source:endpoint(other,graph.nodes[0]),target:endpoint(goal,graph.nodes[0]),relation:'overlap',shared_topics:['变量','函数'],differences:['应用情境不同'],status:'candidate',transfer_id:null,source_status:'practiced',source_record_count:2,available:true,match_basis:'coverage'};
const bridges=(g=goal)=>({goal_id:g.goal_id,goal_version:1,graph_version:1,working_patch_id:null,snapshot_id:'d'.repeat(64),source_goal_id:other.goal_id,goals:[{goal_id:other.goal_id,title:other.spec.title,domain:other.spec.domain}],bridges:[bridge],total_count:1,next_cursor:null});
await page.addInitScript(()=>localStorage.setItem('skillsmap.ui.data-mode.v1','account'));
await page.route('**/*',async r=>{const req=r.request(),u=new URL(req.url()),path=u.pathname.slice(7);if(u.origin!==origin){external.push(u.href);return r.abort();}if(!u.pathname.startsWith('/api/v1'))return r.continue();
  const json=(value,status=200)=>r.fulfill({status,contentType:'application/json',body:JSON.stringify(value)});const g=path.includes(other.goal_id)?other:goal;
  if(req.method()!=='GET'){const body=req.postDataJSON();writes.push({path,body});
    if(path.endsWith('/view-state'))return json({...body.state,view_version:body.base_view_version+1});
    if(path.endsWith('/route-sandbox'))return json(studio(g,body.constraints));
    if(path.endsWith('/learning-sprint')){sprint={sprint_id:'one',version:++version,status:body.operation==='pause'?'paused':'active',started_at:stamp,updated_at:stamp,original_nodes:graph.nodes.map(n=>({node_id:n.node_id,title:n.title})),constraints:body.constraints||sprint?.constraints||defaultConfig};return json(studio(g));}
    if(path==='/agent-conversations')return json(thread);
    if(path.endsWith('/messages')){thread.conversation_version++;thread.messages.push({message_id:'user-'+thread.conversation_version,role:'user',content:body.message,node_id:body.node_id,context_title:'编程基础',created_at:stamp,actions:[]},{message_id:'assistant-'+thread.conversation_version,role:'assistant',content:'先从一个实际的小例子开始。',node_id:body.node_id,context_title:'编程基础',created_at:stamp,actions:[]});return json(thread);}
    throw new Error('Unexpected mutation '+path);
  }
  reads.push(path);if(path==='/auth/session')return json({user:{user_id:'discovery-user',username:'discovery_test'},csrf_token:'synthetic',algorithm_mode:'member_b_live'});
  if(path==='/ai/status')return json({enabled:true,text_ready:true,vision_ready:true,search_ready:true,text_model:'synthetic',vision_model:'synthetic',search_depth:'native',agent_mode:'model'});
  if(path==='/goals')return json([goal,other]);if(path==='/learner-events')return json({items:[],next_cursor:null});
  if(path==='/agent-conversations/discovery-thread')return json(thread);
  if(path==='/memories'||path==='/rule-practices'||path.startsWith('/agent-conversations')||path.endsWith('/patch-proposals')||path.endsWith('/jobs')||path.endsWith('/graph-versions'))return json([]);
  if(path.endsWith('/graph'))return json({...graph,goal_id:g.goal_id});if(path.endsWith('/view-state'))return json({view_version:0,layout:'map',positions:[],viewport:{x:0,y:0,zoom:.65},focused_node_id:null});
  if(path.endsWith('/learning-advice'))return json(learningAdviceFixture(g,{...graph,goal_id:g.goal_id}));
  if(path.endsWith('/learning-workspace'))return json({goal_id:g.goal_id,goal_version:1,graph_version:1,working_patch_id:null,history_cutoff:stamp,event_count:0,decision_basis_id:'synthetic',ledger:{},plan:{status:'ready'},resources:[],unmapped_events:[],warnings:[],node_titles:{},agent_practices:[],node_resources:[]});
  if(path.endsWith('/learning-studio'))return json(studio(g));
  if(path.endsWith('/blind-spots')){if(slow)await new Promise(resolve=>setTimeout(resolve,700));return json(blind(g));}
  if(path.endsWith('/knowledge-bridges'))return json(bridges(g));throw new Error('Unexpected read '+path);
});
const open=async name=>{const menu=page.locator('.map-learning-tools');if(!await menu.getAttribute('open').then(x=>x!==null))await menu.locator('summary').click();await page.getByRole('button',{name,exact:true}).click();};
const close=()=>page.getByRole('button',{name:'关闭弹窗',exact:true}).click();
try{
  await page.goto(url);await page.locator('.react-flow__node').first().waitFor();assert(!reads.some(x=>/learning-studio|blind-spots|knowledge-bridges/.test(x)));
  for(const theme of ['game','water','galaxy','cosmos','lumen']){
    await page.getByLabel('界面主题').selectOption(theme);await page.waitForTimeout(750);
    await open('打开学习路线沙盘');let d=page.getByRole('dialog',{name:'学习路线沙盘',exact:true});
    await d.getByLabel('每天学习分钟').fill('5');await d.getByLabel('冲刺天数').fill('1');await d.getByRole('button',{name:'预览新节奏',exact:true}).click();
    await d.getByText('2 项安排变化',{exact:true}).waitFor();assert.equal(await d.locator('.studio-route').count(),2);await page.screenshot({path:`${out}/sandbox-${theme}.png`});
    await d.getByRole('button',{name:'在地图中查看',exact:true}).click();await page.getByRole('complementary',{name:'沙盘地图预览'}).waitFor();assert(await page.locator('.react-flow__node.studio-deferred').count()>0);
    await page.getByRole('button',{name:'返回路线沙盘',exact:true}).click();await close();
    await open('打开能力盲区地图');d=page.getByRole('dialog',{name:'能力盲区地图',exact:true});await d.getByText('还需要区分索引和长度。',{exact:true}).waitFor();await page.screenshot({path:`${out}/blind-${theme}.png`});
    await d.getByRole('button',{name:'在地图中查看',exact:true}).click();await page.getByRole('complementary',{name:'能力盲区图层'}).waitFor();assert(await page.locator('.skill-node[data-blind=needs_work]').count()>0);
    await page.getByRole('button',{name:'查看诊断与练习',exact:true}).click();await close();await page.getByRole('button',{name:'关闭能力盲区',exact:true}).click();
    await open('打开多目标知识桥');d=page.getByRole('dialog',{name:'多目标知识桥',exact:true});await d.getByText('应用情境不同',{exact:true}).waitFor();assert.equal(await d.locator('.knowledge-bridge').count(),1);await page.screenshot({path:`${out}/bridges-${theme}.png`});await close();
  }
  assert.equal(writes.filter(x=>x.path.endsWith('/messages')).length,0,'Opening projections never calls Agent');
  await open('打开目标冲刺');let d=page.getByRole('dialog',{name:'目标冲刺',exact:true});await d.getByRole('button',{name:'开始目标冲刺',exact:true}).click();await page.getByText('先从一个实际的小例子开始。',{exact:true}).waitFor();
  const messages=writes.filter(x=>x.path.endsWith('/messages'));assert.equal(messages.length,1);assert.equal(messages[0].body.node_id,'foundation');
  await page.reload();await page.locator('.react-flow__node').first().waitFor();await open('打开目标冲刺');d=page.getByRole('dialog',{name:'目标冲刺',exact:true});
  await d.getByRole('button',{name:'暂停冲刺',exact:true}).click();await d.getByText('已暂停',{exact:true}).waitFor();assert(await d.getByRole('button',{name:'动手做作品',exact:true}).isDisabled());await d.getByRole('button',{name:'继续冲刺',exact:true}).click();await close();hasProject=true;
  for(const theme of ['game','water','galaxy','cosmos','lumen']){await page.getByLabel('界面主题').selectOption(theme);await page.waitForTimeout(750);await open('打开目标冲刺');d=page.getByRole('dialog',{name:'目标冲刺',exact:true});await d.getByRole('button',{name:'查看作品集',exact:true}).click();await d.getByText('重复项保留正确。',{exact:true}).waitFor();await d.locator('.footprint-record details summary').first().click();assert.equal(await d.locator('.footprint-answer').textContent(),code);await page.screenshot({path:`${out}/sprint-${theme}.png`});await close();}
  await page.setViewportSize({width:390,height:844});for(const name of ['打开学习路线沙盘','打开目标冲刺','打开能力盲区地图','打开多目标知识桥']){await open(name);await page.waitForTimeout(200);const b=await page.locator('.modal.learning-studio,.modal.learning-insights').boundingBox();assert(b.x>=0&&b.x+b.width<=391);assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));await page.screenshot({path:`${out}/mobile-${name}.png`});await close();}
  await page.setViewportSize({width:1600,height:1000});await open('打开目标冲刺');await page.getByRole('button',{name:'练一小步',exact:true}).click();await page.getByRole('dialog',{name:'小练习 · 编程基础',exact:true}).waitFor();await close();
  await open('打开目标冲刺');await page.getByRole('button',{name:'动手做作品',exact:true}).click();await page.getByRole('dialog',{name:'项目实践 · 合成编程目标',exact:true}).waitFor();await close();
  await open('打开多目标知识桥');await page.getByRole('button',{name:'看看怎么衔接',exact:true}).click();await page.waitForFunction(()=>!document.querySelector('.learning-insights'));await page.waitForTimeout(400);const bridgeMessage=writes.filter(x=>x.path.endsWith('/messages')).at(-1);assert.equal(bridgeMessage.body.bridge_context.bridge_id,bridge.bridge_id);
  await page.getByRole('button',{name:'关闭 AI 对话',exact:true}).click();
  slow=true;await open('打开能力盲区地图');await close();await page.locator('.atlas-domain-row>button').filter({hasText:'编程'}).nth(1).click();await page.waitForTimeout(900);assert.equal(await page.locator('.learning-insights,.blind-map-layer,.studio-map-preview').count(),0);
  assert.deepEqual(errors,[]);assert.deepEqual(external,[]);await writeFile(`${out}/result.json`,JSON.stringify({passed:true,themes:5,model_calls:0,search_calls:0,errors,mutations:writes.map(x=>x.path)},null,2));console.log('PASS P0/P1 five-theme sandbox/map, persistent sprint/project code, blind spots/bridge context, phone, form routing and late-goal guards; 0 real model/search');
}catch(error){await page.screenshot({path:`${out}/failure.png`});await writeFile(`${out}/failure.json`,JSON.stringify({error:String(error),errors,text:await page.locator('body').innerText()},null,2));throw error;}finally{await browser.close();}
