import assert from 'node:assert/strict';
import {chromium} from 'playwright';
import {mkdir,writeFile} from 'node:fs/promises';
const out=process.env.SKILLSMAP_TEST_ARTIFACT_DIR||'../../artifacts/reports/assistant-wire';await mkdir(out,{recursive:true});
const url=process.env.SKILLSMAP_TEST_URL||'http://127.0.0.1:5173/',origin=new URL(url).origin;
const browser=await chromium.launch({headless:true,executablePath:process.env.SKILLSMAP_BROWSER_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe'});
const page=await browser.newPage({viewport:{width:1600,height:1000},reducedMotion:'reduce'});page.setDefaultTimeout(15000);
const errors=[],external=[];page.on('pageerror',e=>errors.push(e.message));
await page.addInitScript(()=>{
 localStorage.setItem('skillsmap.ui.data-mode.v1','guest');
 const original=window.fetch.bind(window);window.__wireCount=0;
 window.fetch=async(input,options)=>{
  if(!String(input).endsWith('/api/v1/ai/chat'))return original(input,options);
  window.__wireCount++;window.__wireAccept=new Headers(options.headers).get('Accept');
  return new Response(new ReadableStream({start(controller){
   const encoder=new TextEncoder();
   window.__wireEmit=(event,data)=>{
    const bytes=encoder.encode('event: '+event+'\r\ndata: '+JSON.stringify(data)+'\r\n\r\n');
    // Split Chinese UTF-8 bytes and CRLF frames across reader chunks.
    for(let i=0;i<bytes.length;i+=5)controller.enqueue(bytes.slice(i,i+5));
   };
   window.__wireEnd=()=>controller.close();
   options.signal?.addEventListener('abort',()=>{try{controller.error(new DOMException('Stopped','AbortError'));}catch{}},{once:true});
   window.__wireEmit('execution',{max_model_calls:2,model_calls:1,steps:[{stage:'planning',attempt:1,status:'running',codes:[],reasoning_text:'先理解八神的训练目标。'}]});
  },cancel(){window.__wireCancelled=true;}}),{headers:{'Content-Type':'text/event-stream'}});
 };
});
await page.route('**/*',route=>{
 const u=new URL(route.request().url());if(u.origin!==origin){external.push(u.href);return route.abort();}
 if(!u.pathname.startsWith('/api/v1/'))return route.continue();
 if(u.pathname.endsWith('/auth/session'))return route.fulfill({json:{user:null,csrf_token:'synthetic-wire',algorithm_mode:'member_b_live'}});
 if(u.pathname.endsWith('/ai/status'))return route.fulfill({json:{enabled:true,text_ready:true,vision_ready:false,search_ready:false,text_model:'glm-4.5-air',vision_model:'glm-4.6v',search_depth:'basic'}});
 return route.fulfill({status:404,json:{code:'NOT_FOUND',message:'synthetic'}});
});
const results=[];
try{
 await page.goto(url);await page.locator('.react-flow__node').first().waitFor();
 for(const theme of ['water','game','galaxy','cosmos','lumen']){
  await page.getByLabel('界面主题').selectOption(theme);await page.waitForTimeout(750);
  if(!await page.locator('.agent-pane').isVisible())await page.getByRole('button',{name:'与 AI 一起规划',exact:true}).first().click();
  await page.getByRole('textbox',{name:'向 AI 提问',exact:true}).fill('我想学习拳皇97八神的高阶操作');await page.getByRole('button',{name:'发送问题',exact:true}).click();
  const live=page.locator('.agent-activity[open] .agent-round-reasoning[open]');
  await live.getByText('先理解八神的训练目标。',{exact:true}).waitFor();
  assert.equal(await page.locator('.agent-welcome').count(),0);
  assert.equal(await page.getByRole('article',{name:'用户消息'}).last().innerText(),'我想学习拳皇97八神的高阶操作');
  assert.equal(await page.evaluate(()=>window.__wireAccept),'text/event-stream');
  assert.equal(await page.locator('.agent-thinking').count(),0,'Actual progress replaces the generic spinner before the result');
  await page.evaluate(()=>window.__wireEmit('execution',{max_model_calls:2,model_calls:1,steps:[{stage:'planning',attempt:1,status:'running',codes:[],reasoning_text:'先理解八神的训练目标。再核对输入基础。'}]}));
  await live.getByText('先理解八神的训练目标。再核对输入基础。',{exact:true}).waitFor();
  await page.screenshot({path:`${out}/live-${theme}.png`});
  const steps=[{stage:'planning',attempt:1,status:'passed',codes:[],reasoning_text:'先理解八神的训练目标。再核对输入基础。'},
    {stage:'review',attempt:2,status:'running',codes:[],reasoning_text:'核对练习顺序。'}];
  await page.evaluate(steps=>window.__wireEmit('execution',{max_model_calls:2,model_calls:2,steps}),steps);
  await live.getByText('核对练习顺序。',{exact:true}).waitFor();
  assert.equal(await page.locator('.agent-round-reasoning[open]').count(),1,'The previous round folds when the next starts');
  steps[1].status='passed';
  const body='## 八神的进阶练习\n\n1. 稳定输入\n2. 练习取消窗口\n\n```python\np = r"C:\\new\\test"\nprint("\\n")\n```';
  await page.evaluate(({body,steps})=>{window.__wireEmit('result',{answer:JSON.stringify({answer:body}),model:'glm-4.5-air',vision_model:null,sources:[],warnings:[],execution:{max_model_calls:2,model_calls:2,steps},usage:{model_calls:2,search_calls:0,input_tokens:null,output_tokens:null,search_credits:0},search_depth:null,search_provider:null});window.__wireEnd();},{body,steps});
  const answer=page.getByRole('article',{name:'助手回复'}).last();await answer.getByRole('heading',{name:'八神的进阶练习'}).waitFor();
  assert.equal(await answer.locator('li').filter({hasText:'稳定输入'}).count(),1);
  assert((await answer.locator('code').textContent()).includes('C:\\new\\test'));
  assert(!(await answer.innerText()).includes('{"answer":'));
  assert.equal(await page.locator('.agent-round-reasoning[open]').count(),0);
  results.push({theme,live_reasoning_before_final:true,incremental_utf8:true,rounds_fold_independently:true,markdown_and_code:true});
 }
 const input=page.getByRole('textbox',{name:'向 AI 提问',exact:true});
 await input.fill('失败时保留这条问题');await page.getByRole('button',{name:'发送问题',exact:true}).click();
 await page.locator('.agent-activity[open] .agent-round-reasoning[open]').waitFor();
 await page.evaluate(()=>{window.__wireEmit('error',{request_id:'synthetic',code:'JOB_FAILED',message:'服务暂时不可用，请稍后重试。',retryable:true});window.__wireEnd();});
 await page.getByText('AI服务暂不可用，请稍后再试。',{exact:true}).waitFor();
 await page.getByRole('button',{name:'发送问题',exact:true}).waitFor();
 assert.equal(await input.inputValue(),'失败时保留这条问题');
 await input.fill('停止这一轮');await page.getByRole('button',{name:'发送问题',exact:true}).click();
 await page.locator('.agent-activity[open] .agent-round-reasoning[open]').waitFor();
 await page.getByRole('button',{name:'停止',exact:true}).click();await page.getByRole('button',{name:'发送问题',exact:true}).waitFor();
 await page.waitForTimeout(200);assert.equal(await page.evaluate(()=>window.__wireCount),7,'Failures and stop never replay the inference');
 assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
 await writeFile(`${out}/report.json`,JSON.stringify({results,errors,external,real_model_calls:0,search_calls:0},null,2));
 console.log('PASS five-theme live ordinary-chat reasoning before result, fragmented UTF8/CRLF, per-round folding and nested answer Markdown; 0 external calls');
}catch(e){await page.screenshot({path:`${out}/failure.png`});throw e;}finally{await browser.close();}
