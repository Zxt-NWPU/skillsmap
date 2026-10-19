import assert from 'node:assert/strict';
import { chromium } from 'playwright';
import { mkdir,writeFile } from 'node:fs/promises';
import { goal,graph,events } from './candidate-review-fixture.mjs';
import { learningAdviceFixture } from './learning-advice-fixture.mjs';
// Intercept all account operations; never consumes model/search or daily data.
const base=process.env.SKILLSMAP_TEST_URL||'http://127.0.0.1:5173/',origin=new URL(base).origin;
const out=process.env.SKILLSMAP_TEST_ARTIFACT_DIR||'../../artifacts/reports/incremental-workspace-20261012';
await mkdir(out,{recursive:true});
const browser=await chromium.launch({executablePath:process.env.SKILLSMAP_BROWSER_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const p=await browser.newPage({viewport:{width:1600,height:1000},reducedMotion:'reduce'});
p.setDefaultTimeout(15000);
const errors=[],external=[],writes=[],passed=[];
const second={...structuredClone(goal),goal_id:'second-domain',spec:{...goal.spec,title:'摄影基础',domain:'摄影'}};
let goals=[goal,second],view={view_version:0,layout:'map',positions:[],viewport:{x:0,y:0,zoom:.7},focused_node_id:null};
const thread={conversation_id:'historical-thread',goal_id:second.goal_id,conversation_version:3,title:'上次摄影讨论',updated_at:'2026-10-12T00:00:00Z',messages:[{message_id:'past-user',role:'user',content:'之前想学习曝光。',created_at:'2026-10-12T00:00:00Z',actions:[]},{message_id:'past-answer',role:'assistant',content:'## 历史曝光讲解\n\n光圈控制进光量。',created_at:'2026-10-12T00:00:00Z',actions:[]}],runs:[],goal_conversation_id:null};
const catalog=()=>[{conversation_id:thread.conversation_id,goal_id:thread.goal_id,conversation_version:thread.conversation_version,title:thread.title,preview:'之前想学习曝光。',updated_at:thread.updated_at,archived:false,message_count:2,running:false}];
await p.addInitScript(()=>localStorage.setItem('skillsmap.ui.data-mode.v1','account'));
p.on('pageerror',e=>errors.push(e.message));
await p.route('**/*',async route=>{
 const req=route.request(),url=new URL(req.url());
 if(url.origin!==origin){external.push(url.href);return route.abort();}
 if(!url.pathname.startsWith('/api/v1/'))return route.continue();
 const path=url.pathname.slice(7),json=(value,status=200)=>route.fulfill({json:value,status});
 if(req.method()!=='GET'){
  const body=req.postDataJSON();writes.push({path,method:req.method(),body});
  assert(req.headers()['x-csrf-token']);assert(req.headers()['idempotency-key']);
  if(path.endsWith('/view-state')){view={...body.state,view_version:view.view_version+1};return json(view);}
  if(req.method()==='DELETE'&&path.startsWith('/goals/')){const id=path.split('/')[2];const found=goals.find(g=>g.goal_id===id);assert.equal(body.base_goal_version,found.goal_version);goals=goals.filter(g=>g.goal_id!==id);return json({...found,status:'deleted',goal_version:found.goal_version+1});}
  throw Error('Unexpected mutation '+path);
 }
 if(path==='/auth/session')return json({user:{user_id:'nav-owner',username:'synthetic'},csrf_token:'synthetic',algorithm_mode:'mock'});
 if(path==='/ai/status')return json({enabled:true,text_ready:true,vision_ready:true,search_ready:true,provider:'deepseek',calls_allowed:true,text_model:'deepseek-flash',vision_model:'deepseek-flash',search_depth:'basic',agent_mode:'model'});
 if(path==='/goals')return json(goals);
 if(path==='/learner-events')return json({items:events,next_cursor:null});
 if(path==='/agent-conversations/catalog')return json(url.searchParams.has('paged')?{items:catalog(),total:1,next_cursor:null}:catalog());
 if(path==='/agent-conversations')return json(url.searchParams.get('goal_id')===second.goal_id?[thread]:[]);
 if(path==='/agent-conversations/historical-thread')return json(thread);
 if(path==='/memories')return json({items:[],total:0,next_cursor:null,tags:[]});
 if(path==='/user-memories'||path==='/rule-practices')return json([]);
 if(path.endsWith('/memory-impact')) {const target=goals.find(g=>g.goal_id===path.split('/')[2]);return json({goal_id:target.goal_id,goal_version:target.goal_version,count:1,memories:[{memory_id:'domain-memory',memory_version:2}]});}
 if(path.endsWith('/learning-workspace'))return json({ledger:{current_graph_targets:[],entries:[],unmapped:[]},agent_plan:null,agent_practices:[],agent_abilities:[],resources:[],wiki:null,capability_transfers:[]});
 if(path.endsWith('/view-state'))return json(view);
 if(['/jobs','/patch-proposals','/graph-versions'].some(x=>path.endsWith(x)))return json([]);
 if(path.endsWith('/graph')){const id=path.split('/')[2];return json({...graph,goal_id:id,nodes:graph.nodes.map(n=>n.kind==='goal'?{...n,title:goals.find(g=>g.goal_id===id)?.spec.title||n.title}:n)});}
 if(path.endsWith('/learning-advice'))return json(learningAdviceFixture(goal,graph,events));
 throw Error('Unexpected read '+path);
});
const button=name=>p.getByRole('button',{name,exact:true});
try{
 await p.goto(base);await p.locator('.app[data-storage="account"]').waitFor();await p.locator('.react-flow__node').first().waitFor();
 assert.equal(await p.locator('.agent-pane').count(),0);
 for(const name of ['学习路线','导出','刷新账号','保存视图'])assert.equal(await button(name).count(),0);
 assert.equal(await p.locator('.account-bar,.account-status-stack').count(),0);
 passed.push('默认地图、聊天收起；空路线和导出无主入口');
 for(const theme of ['game','water','cosmos','galaxy','lumen']){
  await p.getByRole('combobox',{name:'界面主题',exact:true}).selectOption(theme);await p.waitForFunction(()=>!document.documentElement.dataset.themeSwitching);
  assert(await p.locator('.game-header-actions').getByRole('button',{name:'与 AI 一起规划',exact:true}).isVisible(),'Top chat button must replace the old export entry');
  assert.equal(await p.locator('.game-header-actions').getByRole('button',{name:'新建对话',exact:true}).count(),0,'A single combined chat-plus icon opens the conversation');
  assert.equal(await p.locator('.game-header-actions .game-agent-toggle svg.lucide-message-circle-plus').count(),1);
  await p.locator('.game-header-actions').getByRole('button',{name:'与 AI 一起规划',exact:true}).first().click();
  await p.locator('.agent-pane').waitFor();await button('关闭 AI 对话').click();
  await button('层级结构').click();await p.locator('.app[data-layout="tree"]').waitFor();
  assert.equal(await button('调整节点布局').count(),0);
  assert.equal(await p.locator('.react-flow__node.draggable').count(),0);
  await button('探索地图').click();await button('调整节点布局').click();
  await p.locator('.app[data-map-editing="true"]').waitFor();assert(await p.locator('.react-flow__node.draggable').count());
  await button('完成布局调整').click();
  await button('显示设置').click();await p.getByRole('dialog',{name:'显示设置',exact:true}).waitFor();
  assert.equal(await p.getByRole('dialog',{name:'显示设置',exact:true}).getByRole('textbox').count(),0,'Display settings must not contain unused learner fields');await button('关闭弹窗').click();
  await p.screenshot({path:`${out}/${theme}.png`});passed.push(`${theme}：层级固定、地图可编辑、显示设置简化`);
 }
 await button('对话管理').click();await p.locator('.conversation-open').first().click();
 await p.locator('.app[data-view="map"]').waitFor();await p.getByRole('heading',{name:'历史曝光讲解',exact:true}).waitFor();
 assert(await p.locator('.agent-pane').isVisible());passed.push('跨领域历史对话切回地图、展开聊天并显示原文');
 await button('关闭 AI 对话').click();
 await button('删除领域 摄影基础').click();await p.getByRole('dialog',{name:'删除「摄影基础」',exact:true}).waitFor();await button('取消').click();
 assert.equal(writes.filter(w=>w.method==='DELETE').length,0);
 await button('删除领域 摄影基础').click();
 await p.getByText('这 1 条相关记忆如何处理？',{exact:true}).waitFor();
 await p.getByLabel('同时删除相关记忆',{exact:true}).check();
 await p.getByRole('dialog',{name:'删除「摄影基础」',exact:true}).getByRole('button',{name:'删除领域',exact:true}).click();
 await p.waitForFunction(()=>!document.querySelector('[aria-label="删除领域 摄影基础"]'));
 assert.equal(writes.filter(w=>w.method==='DELETE').length,1);passed.push('领域删除可取消，确认后列表同步且只发送一次');
 const deletion=writes.find(w=>w.method==='DELETE');assert.equal(deletion.body.memory_handling,'delete');assert.deepEqual(deletion.body.memory_versions,[{memory_id:'domain-memory',memory_version:2}]);passed.push('领域删除先询问相关记忆，选择和版本随同一事务提交');
 assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
 await mkdir(out,{recursive:true});await writeFile(out+'/result.json',JSON.stringify({passed,errors,external,writes,model_calls:0,search_calls:0},null,2));
 console.log('PASS '+passed.join('；'));
}catch(error){await mkdir(out,{recursive:true});await p.screenshot({path:out+'/failure.png',fullPage:true});await writeFile(out+'/failure.json',JSON.stringify({error:String(error),errors,external,writes,text:await p.locator('body').innerText()},null,2));throw error;}
finally{await browser.close();}
