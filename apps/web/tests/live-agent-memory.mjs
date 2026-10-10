// Opt-in paid-provider regression on the main software, without API fixtures.
// Credentials stay in ignored runtime; all inputs below are authored QA inputs.
import assert from "node:assert/strict";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

assert(process.argv.includes("--user-authorized"), "Requires human authorization for paid calls");
const option = (key, fallback) => process.argv.includes(key) ? process.argv[process.argv.indexOf(key)+1] : fallback;
const phase = option("--phase", "initial");
const report = option("--report", "agent-memory-live-20261010");
assert.match(report, /^[a-z0-9-]+$/);
const folder = fileURLToPath(new URL(`../../../artifacts/reports/${report}/`, import.meta.url));
const privatePath = fileURLToPath(new URL(`../../../runtime/storage/${report}-account.json`, import.meta.url));
await mkdir(folder, { recursive: true });
let state = await readFile(privatePath,"utf8").then(JSON.parse).catch(() => null);
let record = await readFile(folder+"result.json","utf8").then(JSON.parse).catch(() => ({checks:[],turns:[],jobs:[],browser_errors:[]}));
const browser = await chromium.launch({executablePath:"C:/Program Files/Google/Chrome/Application/chrome.exe",headless:true});
const page = await browser.newPage({viewport:{width:1600,height:1000},reducedMotion:"reduce"});
page.setDefaultTimeout(25000);
page.on("pageerror", error => record.browser_errors.push(error.message));
const button = name => page.getByRole("button", {name,exact:true});
const input = () => page.getByLabel("向 AI 提问", {exact:true});
const read = path => page.evaluate(async path => {
  const response = await fetch("/api/v1"+path);
  const value = await response.json();
  if (!response.ok) throw new Error(`Read ${path}: ${response.status} ${value.code}`);
  return value;
},path);
const save = async () => {
  await writeFile(folder+"result.json", JSON.stringify(record,null,2));
  if (state) await writeFile(privatePath,JSON.stringify(state,null,2));
};
const shot = name => page.screenshot({path:folder+name+".png",fullPage:true});
const check = async (name,work) => {
  const start=Date.now();
  try {const detail=await work();record.checks.push({name,phase,status:"passed",seconds:(Date.now()-start)/1000,detail});}
  catch(error){record.checks.push({name,phase,status:"failed",error:error.message});await save();throw error;}
  console.log(JSON.stringify(record.checks.at(-1)));await save();
};
const openAgent = async () => {
  if (!await page.locator(".agent-pane").isVisible()) {
    try {await button("与 AI 一起规划").first().click({timeout:3000});}
    catch(error){if(!await page.locator('.agent-pane').isVisible())throw error;}
  }
  await input().waitFor();
};
const send = async text => {
  await openAgent();await input().fill(text);
  await button("发送问题").waitFor();
  await page.waitForFunction(() => !document.querySelector('[aria-label="发送问题"]')?.disabled);
  const pending=page.waitForResponse(r => r.url().endsWith("/messages") && r.request().method()==="POST",{timeout:660000});
  const start=Date.now();await button("发送问题").click();
  assert.equal(await input().inputValue(),"","Composer must reset immediately");
  console.log(JSON.stringify({waiting:"model",phase,turn:record.turns.length+1}));
  const response=await pending;const value=await response.json();
  record.turns.push({input:text,status:response.status(),seconds:(Date.now()-start)/1000,response:value});
  if (value.conversation_id) {state.thread=value.conversation_id;state.goal=value.goal_id;}
  else {
    const catalog=await read('/agent-conversations/catalog');
    const active=catalog.find(c=>c.status==='active')??catalog[0];
    if(active){state.thread=active.conversation_id;state.goal=active.goal_id;}
  }
  await save();
  console.log(JSON.stringify({turn:record.turns.length,status:response.status(),answer:value.messages?.at(-1)?.content,calls:value.runs?.at(-1)?.model_calls}));
  assert.equal(response.status(),200,`${value.code}: ${value.message}`);
  return value;
};
const waitJob = async id => {
  const deadline=Date.now()+660000;let item,last="";
  while(Date.now()<deadline){
    item=await read("/jobs/"+id);
    const summary=JSON.stringify({job:id,status:item.status,calls:item.execution?.model_calls,stage:item.execution?.steps?.at(-1)?.stage});
    if(summary!==last){console.log(summary);last=summary;}
    if(!["queued","running"].includes(item.status))break;
    await page.waitForTimeout(1500);
  }
  record.jobs.push(item);await save();
  assert.equal(item.status,"succeeded",`${item.error?.code}: ${item.error?.message}`);
  return item;
};
const latest = () => read("/agent-conversations/"+state.thread);
const tally = async () => {
  const catalog=await read("/agent-conversations/catalog");
  const conversations=await Promise.all(catalog.map(c=>read("/agent-conversations/"+c.conversation_id)));
  const goals=await read("/goals");
  const jobs=(await Promise.all(goals.map(g=>read(`/goals/${g.goal_id}/jobs`)))).flat();
  const runs=conversations.flatMap(c=>c.runs);
  return {model_calls:runs.reduce((n,r)=>n+r.model_calls,0)+jobs.reduce((n,j)=>n+(j.execution?.model_calls??0),0),
    agent_search_calls:runs.reduce((n,r)=>n+r.search_calls,0),job_count:jobs.length,
    job_search_steps:jobs.reduce((n,j)=>n+(j.execution?.steps??[]).filter(s=>s.stage==='search').length,0),
    jobs:jobs.map(j=>({job_id:j.job_id,status:j.status,model_calls:j.execution?.model_calls??0,execution:j.execution})),runs};
};
let failed;
try {
  await page.goto("http://127.0.0.1:5173/?start=account");
  const status=await read("/self-test/status");assert.equal(status.database_revision,"0007");
  assert.equal((await read("/ai/status")).text_ready,true);
  await button("登录 / 注册").click();
  if(!state){
    assert.equal(phase,"initial","Create account in initial phase first");
    state={username:"qa_memory_"+Date.now(),password:"Qa_"+crypto.randomUUID()+"!",url:"http://127.0.0.1:5173/?start=account"};
    await button("注册").click();await save();
  }
  await page.getByLabel("账号",{exact:true}).fill(state.username);
  await page.getByLabel("密码",{exact:true}).fill(state.password);
  const authenticate=page.waitForResponse(r=>/\/auth\/(login|register)$/.test(r.url())&&r.request().method()==="POST");
  const registering=await button("创建账号").isVisible();
  await button(registering ? "创建账号" : "登录工作台").click();assert.equal((await authenticate).status(),200);
  await page.getByRole("dialog").waitFor({state:"hidden"});await openAgent();
  if(phase==="initial"){
    await check("空账号与主软件入口",async()=>{assert.deepEqual(await read("/goals"),[]);assert.deepEqual(await read("/memories"),[]);await shot("01-empty");});
    await check("第一轮自然了解目标并尊重暂缓",async()=>{
      const c=await send("我想学Python列表，用来合并两份名字名单。先聊聊，不要开始生成地图。");
      assert.equal((await read("/goals")).length,0);assert.equal(await page.getByRole("dialog").count(),0);
      await shot("02-first-dialogue");return {actions:c.messages.at(-1).actions.map(a=>a.kind)};
    });
    await check("多轮基础记忆与自动目标起点",async()=>{
      const c=await send("可以开始了。我会变量和if，循环还不熟，每周能学三小时。只学列表索引、遍历、append和extend，最后能把两份名字名单合并成保留重复项的完整名单。喜欢简短代码例子。");
      assert(c.goal_id);assert.equal((await read("/goals")).length,1);
      const action=c.messages.at(-1).actions.find(a=>a.job_id);assert(action,"No automatic map job");
      state.initialJob=action.job_id;await save();
      await page.locator(".react-flow__node").first().waitFor();await shot("03-goal-root-running");
      await button("关闭 AI 对话").click();
      return {goal:state.goal,job:state.initialJob,nodes:await page.locator(".react-flow__node").count()};
    });
    await check("后台建图复查与无刷新连线",async()=>{
      const job=await waitJob(state.initialJob);
      await button("刷新账号").click();
      await page.locator(".react-flow__edge").first().waitFor();
      const patch=await read("/patches/"+job.result_patch_id);assert.equal(patch.validation.structural,"passed");
      await openAgent();await shot("04-map-and-dialogue");
      return {status:job.status,nodes:await page.locator(".react-flow__node").count(),edges:await page.locator(".react-flow__edge").count(),semantic:patch.validation.semantic};
    });
  } else if(phase==='verify-map') {
    await check('后台建图复查与无刷新连线复核',async()=>{
      const job=await read('/jobs/'+state.initialJob);assert.equal(job.status,'succeeded');
      const patch=await read('/patches/'+job.result_patch_id);assert.equal(patch.validation.structural,'passed');
      await page.locator('.react-flow__edge').first().waitFor();
      await page.waitForFunction(()=>{
        const box=document.querySelector('.react-flow').getBoundingClientRect();
        return [...document.querySelectorAll('.react-flow__node')].every(n=>{
          const r=n.getBoundingClientRect();return r.left>=box.left-2&&r.right<=box.right+2&&r.top>=box.top-2&&r.bottom<=box.bottom+2;
        });
      });await shot('04-map-and-dialogue');
      return {status:job.status,nodes:await page.locator('.react-flow__node').count(),edges:await page.locator('.react-flow__edge').count(),semantic:patch.validation.semantic};
    });
    record.map_geometry=await page.evaluate(()=>{
      const box=e=>{const r=e.getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height,right:r.right,bottom:r.bottom};};
      return {flow:box(document.querySelector('.react-flow')),pane:box(document.querySelector('.agent-pane')),
        transform:document.querySelector('.react-flow__viewport').style.transform,
        nodes:[...document.querySelectorAll('.react-flow__node')].map(e=>({id:e.dataset.id,...box(e)}))};
    });
  } else if(phase==="memory") {
    await check("真实Agent多条能力偏好记忆",async()=>{
      await send("我刚学会了用append添加一个名字，用extend合并两份名单，练习时看过代码例子。循环现在也能写简单的了，切片还没学。请记住这些，下一步不要重复从变量讲起。");
      const items=await read("/memories");assert(items.length>=2,"Expected multiple tagged memories");
      assert(items.every(m=>m.tags.length&&m.evidence_status==="unverified"));
      await button("个人记忆").first().click();await page.locator(".memory-entry").first().waitFor();await shot("05-personal-memory");
      return {memories:items.map(m=>({id:m.memory_id,content:m.content,tags:m.tags,kind:m.kind,quotes:m.quotes}))};
    });
    await check("下一轮自动使用相关记忆",async()=>{
      await button("技能地图").first().click();
      const c=await send("按你记住的基础和讲解偏好，简单告诉我接下来怎么练，先不改地图，也不查新资料。");
      const text=c.messages.at(-1).content;assert.match(text,/append|extend|循环|切片|代码/);
      await shot("06-memory-informed-answer");return {answer:text};
    });
  } else if(phase==="teaching" || phase==='teaching-format') {
    await check("原生联网与具体Markdown资源",async()=>{
      const c=await send(phase==='teaching-format' ? '请复用刚才检索到的Python官方文档链接，不要重新搜索。用简短Python代码块对比append和extend，每段加上代码围栏，保留对应资料引用。不要改地图。' : "联网找Python官方文档中append和extend的具体章节链接，简短解释区别并各给一个能运行的代码例子。不要改地图。");
      const reply=c.messages.at(-1);const sources=reply.result?.sources??[];assert(sources.length,"No actual sources");
      assert(sources.some(s=>s.url.includes("docs.python.org")),"No official Python result");
      if(phase==='teaching-format')assert.equal(c.runs.at(-1).search_calls,0,'Repeated search despite actual saved sources');
      await page.locator(".markdown-answer pre").last().waitFor();await shot("07-native-search-answer");
      return {sources:sources.map(s=>({title:s.title,url:s.url})),calls:c.runs.at(-1).model_calls,searches:c.runs.at(-1).search_calls};
    });
    await check("真实逐轮推理安全呈现与刷新恢复",async()=>{
      const c=await latest();const response=c.messages.at(-1);const steps=response.execution?.steps??[];
      assert(steps.filter(s=>s.reasoning_text).length>=2,"No planning and review reasoning");
      const before=await tally();const processDetails=page.locator(".chat-bubble.assistant .agent-activity").last();
      await processDetails.locator(":scope > summary").click();
      await processDetails.locator(".agent-round-reasoning").first().locator("summary").click();await shot("08-real-reasoning");
      await page.reload();await page.locator(".chat-bubble.assistant").first().waitFor();
      assert.equal((await tally()).model_calls,before.model_calls);assert.equal((await latest()).messages.length,c.messages.length);
      return {rounds:steps.map(s=>({stage:s.stage,attempt:s.attempt,reasoning_characters:s.reasoning_text?.length??0}))};
    });
  } else if(phase==='practice-answer') {
    await check('回答实际原题后的持久反馈',async()=>{
      const c=await send('上一题我这样写：\n```python\n一班 = ["小雨", "小舟"]\n二班 = ["小舟", "小舟", "小岚"]\nresult = []\nresult.extend(一班)\nresult.extend(二班)\nprint(result)\nprint(result[0])\n```\n名单输出是["小雨", "小舟", "小舟", "小舟", "小岚"]，第一个名字是小雨。我没有看参考答案，请检查这道题。');
      const feedback=c.messages.at(-1).actions.find(a=>a.data.practice?.stage==='feedback');assert(feedback,'No saved answer feedback');
      assert.equal(feedback.data.practice.question_id,state.question.question_id);
      assert.equal(feedback.data.practice.outcome,'looks_correct');await shot('10-practice-feedback');return feedback.data.practice;
    });
  } else if(phase==="practice") {
    await check("Agent主动出题与持久化",async()=>{
      const c=await send("给我一道合并名单保留重复项的小练习，不要直接给答案。");
      const action=c.messages.at(-1).actions.find(a=>a.data.practice);assert(action,"No saved Agent practice");
      state.question=action.data.practice;await save();await shot("09-practice-question");return action.data.practice;
    });
    await check("不同解法不会冒充完成原题",async()=>{
      const c=await send("我把两份名单变量叫first和second，用result = first + second来合并，重复的名字也会保留。这个答案我自己想的，请检查。");
      const feedback=c.messages.at(-1).actions.find(a=>a.data.practice?.stage==="feedback");
      if(feedback) assert.notEqual(feedback.data.practice.outcome,'looks_correct','Incomplete answer must not pass the actual required exercise');
      await shot("10-practice-feedback");return {answer:c.messages.at(-1).content,feedback:feedback?.data.practice??null};
    });
  } else if(phase==="expand" || phase==="repair") {
    await check("真实工作地图继续扩展",async()=>{
      const before=await read(`/goals/${state.goal}/patch-proposals`);
      const c=await send(phase==="repair" ? "请根据我之前明确的目标，继续完善现在的目标地图。先只添加列表基础、append、extend和名单合并练习这几个分支，保留目标起点。" : "把列表切片作为后续可选方向加到现在的地图，补两个切片知识点，保留已有节点和学习记录。");
      const action=c.messages.at(-1).actions.find(a=>a.job_id);assert(action,"No queued expansion");
      const job=await waitJob(action.job_id);await button("刷新账号").click();
      const patch=await read("/patches/"+job.result_patch_id);assert.equal(patch.validation.structural,"passed");
      state.latestPatch=patch.patch_id;await save();await shot("11-expanded-map");
      return {before_candidates:before.length,patch:patch.patch_id,operations:patch.operations.map(o=>({op:o.op,title:o.value?.title}))};
    });
  } else if(phase==="manage") {
    await check("真实记忆删除与刷新保持",async()=>{
      const items=await read("/memories");assert(items.length);
      const target=items.find(m=>m.kind==="preference")??items.at(-1);state.deletedMemory=target.memory_id;
      await button("个人记忆").first().click();
      const deleted=page.waitForResponse(r=>r.url().endsWith("/memories/"+target.memory_id)&&r.request().method()==="DELETE");
      await button("删除记忆："+target.content).click();assert.equal((await deleted).status(),200);
      await button("删除记忆："+target.content).waitFor({state:"hidden"});
      assert(!(await read("/memories")).some(m=>m.memory_id===target.memory_id));
      await page.reload();await button("个人记忆").first().click();assert(!(await read("/memories")).some(m=>m.memory_id===target.memory_id));
      await shot("12-memory-deleted");return {deleted:target.memory_id};
    });
    await check("真实对话重命名归档恢复",async()=>{
      const c=await latest();await button("对话管理").first().click();
      await button("重命名："+c.title).click();await page.getByLabel("对话名称").fill("Python名单练习实测");await button("保存").click();
      await button("归档：Python名单练习实测").waitFor();await button("归档：Python名单练习实测").click();
      await page.getByLabel("筛选内容").selectOption("已归档");await button("恢复：Python名单练习实测").click();
      await page.getByLabel("筛选内容").selectOption("全部");await button("Python名单练习实测").click();
      await page.locator(".agent-pane").waitFor();await page.reload();await page.locator(".chat-bubble.assistant").first().waitFor();
      assert.equal((await latest()).title,"Python名单练习实测");await shot("13-conversation-restored");
    });
    await check("真实四主题和手机可读",async()=>{
      const before=await tally();
      for(const theme of ["game","water","galaxy","cosmos"]){
        await page.getByLabel("界面主题").selectOption(theme);await page.waitForFunction(()=>!document.documentElement.dataset.themeSwitching);await shot("theme-"+theme);
      }
      await page.setViewportSize({width:390,height:844});await shot("14-mobile");
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
      assert.equal((await tally()).model_calls,before.model_calls);assert.deepEqual(record.browser_errors,[]);
    });
  } else if(phase==='search-check') {
    await check('修复后真实对话重新检索官方稳定版章节',async()=>{
      const c=await send('请重新联网核对Python稳定版官方文档中append和extend的区别，只引用官方中文或英文的具体章节，并给两个简短的Python代码块。不要改地图，也不要新增能力记忆。');
      const reply=c.messages.at(-1),run=c.runs.at(-1);
      assert.equal(run.search_calls,1,'Expected an actual fresh retrieval');
      assert(reply.result?.sources?.some(s=>s.url.includes('docs.python.org')),'No actual official source');
      await page.locator('.chat-bubble.assistant').last().locator('.markdown-answer pre').last().waitFor();
      await shot('17-search-repaired-chat');
      return {model_calls:run.model_calls,search_calls:run.search_calls,sources:reply.result.sources.map(s=>({title:s.title,url:s.url}))};
    });
  } else if(phase==='view') {
    await check('真实工作图自动保存视图与刷新恢复',async()=>{
      const before=await tally();const canvas=await page.locator('.react-flow').boundingBox();
      assert.equal(await page.getByRole('button',{name:/^保存视图/}).count(),0);
      const saved=page.waitForResponse(r=>r.url().endsWith('/view-state')&&r.request().method()==='PUT');
      await page.mouse.move(canvas.x+20,canvas.y+canvas.height/2);await page.mouse.down();
      await page.mouse.move(canvas.x+45,canvas.y+canvas.height/2+12,{steps:5});await page.mouse.up();
      const response=await saved;
      assert.equal(response.status(),200,await response.text());const view=await response.json();assert(view.view_version>0);
      await page.reload();await page.locator('.react-flow__node').first().waitFor();
      assert.deepEqual(await read(`/goals/${(await latest()).goal_id}/view-state`),view);
      await page.waitForFunction(v=>{
        const m=new DOMMatrix(getComputedStyle(document.querySelector('.react-flow__viewport')).transform);
        return Math.abs(m.m41-v.x)<1&&Math.abs(m.m42-v.y)<1&&Math.abs(m.a-v.zoom)<.001;
      },view.viewport);
      assert.equal((await tally()).model_calls,before.model_calls);await shot('16-saved-view');return view;
    });
  } else if(phase==='verify-rollback') {
    await check('撤销的图与学习记录分别复核',async()=>{
      const before=record.turns.findLast(t=>t.input.startsWith('把列表切片'))?.response;assert(before);
      const learned=new Map();
      for(const m of before.messages)for(const a of m.actions)for(const memory of a.data.memories??[]) {
        if(['ability','progress'].includes(memory.kind)&&(!learned.has(memory.memory_id)||learned.get(memory.memory_id).memory_version<memory.memory_version))learned.set(memory.memory_id,memory);
      }
      const c=await latest();const items=await read('/memories');
      assert([...learned.values()].every(m=>items.some(n=>n.memory_id===m.memory_id&&n.content===m.content)));
      const practices=conv=>conv.messages.flatMap(m=>m.actions.filter(a=>a.data.practice).map(a=>a.data.practice));
      assert.deepEqual(practices(c),practices(before));
      const action=c.messages.at(-1).actions.find(a=>a.kind==='rollback_map');assert.equal(action.status,'completed');
      assert.equal(action.data.round_operations.filter(o=>o.op==='remove_node').length,2);
      await page.locator('.react-flow__node').first().waitFor();assert.equal(await page.locator('.react-flow__node').count(),9);
      await shot('15-rollback');return {nodes:9,removed_nodes:2,unchanged_learning_memories:learned.size,unchanged_practice_records:practices(c).length};
    });
  } else if(phase==="rollback") {
    await check("自然撤销保留记忆和原始学习",async()=>{
      const before=await read("/memories");const c=await send("撤销上一轮增加的切片分支，回到修改前的地图，已经学过的记录仍然保留。");
      assert(c.messages.at(-1).actions.some(a=>a.kind==="rollback_map"&&a.status==="completed"));
      const after=await read("/memories");
      assert(before.filter(m=>['ability','progress'].includes(m.kind)).every(m=>after.some(n=>n.memory_id===m.memory_id&&n.content===m.content)),"Rollback changed existing learning memory");await shot("15-rollback");
      return {memories_before:before.length,memories_after:after.length};
    });
  } else throw new Error("Unknown phase "+phase);
} catch(error){failed=error;console.log(JSON.stringify({phase,status:"failed",error:error.message}));}
finally {
  if(state) {
    try {record.totals=await tally();record.final_memories=await read("/memories");record.final_conversation=state.thread?await latest():null;} catch(error){record.state_read_error=error.message;}
  }
  await save();await browser.close();
}
if(failed)process.exitCode=1;
