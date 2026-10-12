import assert from 'node:assert/strict';
import { chromium } from 'playwright';
import { mkdir,writeFile } from 'node:fs/promises';
import { goal,graph } from './candidate-review-fixture.mjs';
import { learningAdviceFixture } from './learning-advice-fixture.mjs';
// Every account request is intercepted. No daily data, paid model or search.
const base=process.env.SKILLSMAP_TEST_URL||'http://127.0.0.1:5173/',origin=new URL(base).origin;
const out='../../artifacts/reports/learner-position-20261012/browser';
await mkdir(out,{recursive:true});
const browser=await chromium.launch({executablePath:process.env.SKILLSMAP_BROWSER_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const page=await browser.newPage({viewport:{width:1600,height:1000},reducedMotion:'reduce'});
page.setDefaultTimeout(15000);
const errors=[],external=[],writes=[],passed=[];
let state={goal_id:goal.goal_id,summary:'了解变量，但独立编写函数尚需探索',position:{node_id:'foundation',reason:'从编程基础继续，了解独立操作情况',basis:'self_reported'},dimensions:[
 {label:'先修基础',summary:'用户说学过变量',status:'self_reported',node_ids:['foundation'],quotes:['我学过变量'],practice_question_ids:[]},
 {label:'独立完成',summary:'需要了解独立编写函数的经历',status:'exploring',node_ids:['foundation'],quotes:[],practice_question_ids:[]},
 {label:'实际项目',summary:'尚未了解做过哪些项目',status:'unknown',node_ids:[],quotes:[],practice_question_ids:[]}
],next_question:'你独立写过什么程序？',updated_at:'2026-10-12T00:00:00Z',stale:false,evidence_status:'unverified'};
let memory={memory_id:'memory-one',memory_version:1,content:'学过变量',tags:['编程'],kind:'ability',status:'active',quotes:['我学过变量'],evidence_status:'unverified',created_at:'2026-10-12T00:00:00Z',updated_at:'2026-10-12T00:00:00Z',origin:'agent',conversation_id:'old-thread',goal_id:goal.goal_id};
await page.addInitScript(()=>localStorage.setItem('skillsmap.ui.data-mode.v1','account'));
page.on('pageerror',error=>errors.push(error.message));
await page.route('**/*',async route=>{
 const req=route.request(),url=new URL(req.url());
 if(url.origin!==origin){external.push(url.href);return route.abort();}
 if(!url.pathname.startsWith('/api/v1/'))return route.continue();
 const path=url.pathname.slice(7),json=value=>route.fulfill({json:value});
 if(req.method()!=='GET'){
  const body=req.postDataJSON();writes.push({path,body,method:req.method()});
  if(path.endsWith('/view-state'))return json({...body.state,view_version:1});
  if(path==='/memories/memory-one'&&req.method()==='DELETE'){
   assert.equal(body.base_memory_version,1);memory=null;
   state={...state,summary:'已有依据发生变化，继续聊聊你的当前基础。',stale:true,position:{node_id:null,reason:'起点需要重新了解。',basis:'unknown'},dimensions:state.dimensions.map(d=>({...d,status:'unknown',summary:'这部分基础需要重新了解。',quotes:[]}))};
   return json({memory_id:'memory-one',status:'deleted'});
  }
  throw Error('Unexpected mutation '+path);
 }
 if(path==='/auth/session')return json({user:{user_id:'position-owner',username:'synthetic'},csrf_token:'synthetic',algorithm_mode:'mock'});
 if(path==='/ai/status')return json({enabled:true,text_ready:true,vision_ready:true,search_ready:true,provider:'deepseek',calls_allowed:true,text_model:'deepseek-flash',vision_model:'deepseek-flash',agent_mode:'model'});
 if(path==='/goals')return json([goal]);
 if(path==='/learner-events')return json({items:[],next_cursor:null});
 if(path==='/agent-conversations/catalog')return json(url.searchParams.has('paged')?{items:[],total:0,next_cursor:null}:[]);
 if(path==='/agent-conversations'||path==='/user-memories'||path==='/rule-practices')return json([]);
 if(path==='/memories')return json({items:memory?[memory]:[],total:memory?1:0,next_cursor:null,tags:['编程']});
 if(path.endsWith('/learning-workspace'))return json({goal_id:goal.goal_id,goal_version:2,graph_version:1,ledger:{current_graph_targets:[],entries:[],unmapped:[]},agent_plan:null,agent_practices:[],agent_abilities:[],resources:[],wiki:null,capability_transfers:[],learner_state:state});
 if(path.endsWith('/view-state'))return json({view_version:0,layout:'map',positions:[],viewport:{x:0,y:0,zoom:.7},focused_node_id:null});
 if(['/jobs','/patch-proposals','/graph-versions'].some(x=>path.endsWith(x)))return json([]);
 if(path.endsWith('/graph'))return json(graph);
 if(path.endsWith('/learning-advice'))return json(learningAdviceFixture(goal,graph,[]));
 throw Error('Unexpected read '+path);
});
const button=name=>page.getByRole('button',{name,exact:true});
const current=()=>page.locator('.react-flow__node[data-id="foundation"] .current-position');
try{
 await page.goto(base);await current().waitFor();
 for(const theme of ['game','water','cosmos','galaxy']){
  await page.getByRole('combobox',{name:'界面主题',exact:true}).selectOption(theme);await page.waitForFunction(()=>!document.documentElement.dataset.themeSwitching);
  assert.equal(await page.locator('.current-position').count(),1);
  await button('查看节点 合成编程目标').click();await page.waitForFunction(()=>document.querySelector('.react-flow__node[data-id="goal-node"] .skill-node.active'));
  assert.equal(await current().count(),1,'Selecting a node must not change learning position');
  await page.locator('.learner-position > summary').click();
  await page.getByText('需要了解独立编写函数的经历',{exact:true}).waitFor();
  assert(await page.getByText('尚未了解做过哪些项目',{exact:true}).isVisible());
  const bounds=await page.locator('.learner-position-content').boundingBox(),tabs=await page.locator('.view-tabs').boundingBox();
  assert(bounds.y>=tabs.y+tabs.height-1,'Capability panel must not cover layout tabs');
  assert(bounds.x>=0&&bounds.x+bounds.width<=1601&&bounds.y+bounds.height<=1001,'Panel stays within viewport');
  await button('定位当前位置').click();await page.waitForFunction(()=>document.querySelector('.react-flow__node[data-id="foundation"] .skill-node.active'));
  await page.screenshot({path:`${out}/${theme}.png`});
  await page.locator('.learner-position > summary').click();
  await button('层级结构').click();await page.locator('.app[data-layout="tree"]').waitFor();assert.equal(await current().count(),1);
  assert.equal(await button('调整节点布局').count(),0);
  await button('探索地图').click();
  await page.locator('.game-header-actions').getByRole('button',{name:'与 AI 一起规划',exact:true}).click();
  await page.locator('.agent-pane').waitFor();await page.locator('.learner-position > summary').click();
  const split=await page.locator('.learner-position-content').boundingBox(),agent=await page.locator('.agent-pane').boundingBox();
  assert(split.x+split.width<agent.x,'Capability panel stays in the map half of the split screen');
  await page.locator('.learner-position > summary').click();await button('关闭 AI 对话').click();
  passed.push(`${theme}：位置与选中态独立、能力概况、分屏和固定层级适配`);
 }
 await page.reload();await current().waitFor();passed.push('刷新恢复真实位置，页面读取没有模型调用');
 await button('个人记忆').click();await button('删除记忆：学过变量').click();await page.waitForFunction(()=>!document.querySelector('.memory-entry'));
 await button('技能地图').click();await page.locator('.react-flow__node[data-id="goal-node"] .current-position').waitFor();
 assert.equal(await current().count(),0);assert(await page.locator('.position-label').getByText('起点待了解',{exact:true}).isVisible());
 passed.push('删除关联记忆即时重新读取概况，旧位置失效');
 await page.setViewportSize({width:390,height:844});
 await page.locator('.learner-position > summary').click();const mobile=await page.locator('.learner-position-content').boundingBox();
 assert(mobile.x>=0&&mobile.x+mobile.width<=391&&mobile.y+mobile.height<=845);
 await page.screenshot({path:`${out}/mobile.png`});passed.push('手机未知起点与概况完整显示');
 assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
 await writeFile(out+'/result.json',JSON.stringify({passed,errors,external,writes,model_calls:0,search_calls:0},null,2));
 console.log('PASS '+passed.join('；'));
}catch(error){await page.screenshot({path:out+'/failure.png',fullPage:true});await writeFile(out+'/failure.json',JSON.stringify({error:String(error),errors,external,writes,text:await page.locator('body').innerText()},null,2));throw error;}
finally{await browser.close();}
