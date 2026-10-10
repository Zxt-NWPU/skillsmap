// Same authorized run/database/counters; no fixtures, no new registration.
import assert from "node:assert/strict";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { createServer } from "vite";

const out = new URL("../../../artifacts/reports/deepseek-full-20261009/followup/", import.meta.url);
await mkdir(out, { recursive: true });
const credentials = JSON.parse(await readFile(new URL("../browser/credentials.private.json", out), "utf8"));
const server = await createServer({ configFile:false, root:fileURLToPath(new URL("../",import.meta.url)),
  server:{host:"127.0.0.1",port:5175,strictPort:true,proxy:{"/api":{target:"http://127.0.0.1:8002",changeOrigin:false},"/__test__":{target:"http://127.0.0.1:8002",changeOrigin:false}}}});
await server.listen();
const browser=await chromium.launch({executablePath:"C:/Program Files/Google/Chrome/Application/chrome.exe",headless:true});
const page=await browser.newPage({viewport:{width:1600,height:1000},reducedMotion:"reduce"});
page.setDefaultTimeout(30000);
const checks=[], errors=[];
page.on("pageerror",e=>errors.push(e.message));
const button=name=>page.getByRole("button",{name,exact:true});
const field=name=>page.getByLabel(name,{exact:true});
const audit=()=>page.evaluate(async()=> (await fetch("/__test__/status")).json());
const get=path=>page.evaluate(async path=>{const r=await fetch("/api/v1"+path);if(!r.ok)throw new Error("Read "+r.status);return r.json();},path);
const post=(path,body)=>page.evaluate(async({path,body})=>{
  const session=await (await fetch("/api/v1/auth/session")).json();
  const r=await fetch("/api/v1"+path,{method:"POST",headers:{"Content-Type":"application/json","X-CSRF-Token":session.csrf_token,"Idempotency-Key":crypto.randomUUID()},body:JSON.stringify(body)});
  const value=await r.json();if(!r.ok)throw new Error("Write "+r.status+" "+value.code);return value;
},{path,body});
const note=async(name,detail={})=>{checks.push({name,status:"passed",...detail});console.log("PASS "+name);await writeFile(new URL("progress.json",out),JSON.stringify(checks,null,2));};
const shot=name=>page.screenshot({path:fileURLToPath(new URL(name+".png",out)),fullPage:true});
let failure;
try{
  await page.goto("http://127.0.0.1:5175/?start=account");
  const resume=process.argv.includes("--resume-readonly");
  assert.equal((await audit()).model_calls,resume ? 19 : 16);
  await button("登录 / 注册").click();await field("账号").fill(credentials.username);await field("密码").fill(credentials.password);
  await button("登录工作台").click();
  await page.getByRole("dialog",{name:"账号空间",exact:true}).waitFor({state:"hidden"});
  await page.waitForFunction(()=>document.querySelector('.app[data-storage="account"]'));
  await page.locator(".agent-action-card").last().waitFor();
  const before=await audit();
  const started=Date.now();
  if(!resume){
    const answer=await post("/ai/chat",{message:"用一个小例子说明append与extend，生成器能直接len吗？不要创建任何学习记录。",history:[],images:[],use_search:false,search_query:null,explanation_preference:"小例子",goal_id:credentials.goal_id,node_id:null,context:null});
    assert.equal(answer.model,"deepseek-flash");
    assert.equal((await audit()).model_calls,before.model_calls+1);
    assert.equal((await get("/learner-events")).items.length,2);
    await note("独立AIChat入口也使用DeepSeek，答疑不写学习记录",{seconds:Math.round((Date.now()-started)/100)/10,answer});
  }

  let conversation;
  if(resume)conversation=await get("/agent-conversations/"+credentials.conversation_id);
  else{
    await field("向 AI 提问").fill("必须先调用read_goal工具，区分当前正式地图、目标骨架和已否决的完整候选。不要把没有正式图说成从来没有生成候选，范围以已确认目标为准；只答疑。");
    await page.waitForFunction(()=>!document.querySelector('[aria-label="发送问题"]')?.disabled);
    const feedback=page.waitForResponse(r=>r.url().endsWith("/messages")&&r.request().method()==="POST",{timeout:450000});
    await button("发送问题").click();const response=await feedback;assert.equal(response.status(),200);conversation=await response.json();
  }
  const message=conversation.messages.at(-1);
  assert(message.execution.steps.some(s=>s.stage==="inspection"));
  assert.equal(message.actions.length,0);
  assert(message.content.includes("否决"));assert(/1.*节点|1 \/ 0/.test(message.content));
  await note("工具读取候选/任务真实状态，正确区分否决与未发布",{answer:message.content,execution:message.execution});
  await shot("01-candidate-state-feedback");

  if(await page.locator(".agent-pane").isVisible())await button("关闭 AI 对话").click();
  await button("导出").click();
  const pending=page.waitForEvent("download");await page.getByRole("button",{name:/技能图 JSON/}).click();
  const download=await pending,path=fileURLToPath(new URL("unpublished-goal-export.json",out));await download.saveAs(path);
  const exported=JSON.parse(await readFile(path,"utf8"));
  assert.equal(exported.graph,null);assert.equal(exported.goal.graph_version,0);assert.equal(exported.learner_events.length,2);
  await button("关闭弹窗").click();
  await note("未发布目标仍可导出，graph=null且自述和更正完整",{export_version:exported.export_version,events:exported.learner_events.length});
  await button("与 AI 一起规划").first().click();

  const beforeStop=await audit();
  await field("向 AI 提问").fill("详细解释列表索引、遍历、append、extend并出十道练习题，只答疑不要写任何业务数据。");
  await button("发送问题").click();await button("停止").waitFor();
  for(let n=0;n<120;n++){if((await audit()).model_calls>beforeStop.model_calls)break;await page.waitForTimeout(250);}
  assert.equal((await audit()).model_calls,beforeStop.model_calls+1);
  await button("停止").click();
  await page.waitForFunction(()=>!document.querySelector('button[aria-label="停止"]'));
  for(let n=0;n<180;n++){if((await audit()).requests.at(-1).http_status||(await audit()).requests.at(-1).error_type)break;await page.waitForTimeout(250);}
  const restored=await get("/agent-conversations/"+credentials.conversation_id);
  assert.equal(restored.runs.at(-1).status,"cancelled");
  assert.equal(restored.runs.at(-1).model_calls,1);
  assert.equal((await get("/learner-events")).items.length,2);
  assert.equal((await audit()).model_calls,beforeStop.model_calls+1);
  await note("真实进行中停止：已发请求仍计数，不开始下一轮、不派发迟到行动",{run:restored.runs.at(-1)});
  await page.reload();await page.locator(".agent-pane").waitFor();await shot("02-cancelled-run-restored");
  assert.deepEqual(errors,[]);
}catch(error){failure=error;console.log("FAIL "+error.message);await shot("failure").catch(()=>{});}
finally{
  await writeFile(new URL(process.argv.includes("--resume-readonly") ? "report-final.json" : "report.json",out),JSON.stringify({checks,errors,failure:failure?.message,audit:await audit().catch(()=>null)},null,2));
  await page.evaluate(()=>fetch("/__test__/stop",{method:"POST"})).catch(()=>{});await browser.close();await server.close();
}
if(failure)process.exitCode=1;
