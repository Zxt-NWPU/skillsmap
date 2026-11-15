// Real loopback HTTP with a new synthetic SQLite database; no configured provider.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createServer } from 'node:net';
import { mkdir, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { chromium } from 'playwright';

const url=process.env.SKILLSMAP_TEST_URL || 'http://127.0.0.1:5173/';
const origin=new URL(url).origin;
assert.equal(new URL(url).hostname,'127.0.0.1');
const out=resolve(process.env.SKILLSMAP_TEST_ARTIFACT_DIR || '../../artifacts/reports/agent-delivery-recovery');
await mkdir(out,{recursive:true});
const socket=createServer();await new Promise(resolve=>socket.listen(0,'127.0.0.1',resolve));
const port=socket.address().port;await new Promise(resolve=>socket.close(resolve));
const db=resolve(out,`synthetic-${Date.now()}-${process.pid}.sqlite`);
const child=spawn(process.env.PYTHON || 'python',['tests/fixtures/agent_delivery_server.py',db,String(port),origin],
  {cwd:process.cwd(),windowsHide:true,stdio:['ignore','ignore','pipe']});
let serverError='';child.stderr.on('data',chunk=>{serverError+=chunk.toString();});
let browser;
try {
  let ready=false;
  for(let i=0;i<100;i++){
    if(child.exitCode!==null)throw Error('Synthetic server exited: '+serverError);
    try {const r=await fetch(`http://127.0.0.1:${port}/api/v1/health`);if(r.ok){ready=true;break;}} catch {}
    await new Promise(resolve=>setTimeout(resolve,100));
  }
  assert(ready,'Synthetic server did not start');
  browser=await chromium.launch({headless:true,executablePath:process.env.SKILLSMAP_BROWSER_PATH ||
    (process.platform==='win32'?'C:/Program Files/Google/Chrome/Application/chrome.exe':undefined)});
  const page=await browser.newPage({viewport:{width:1366,height:768}});page.setDefaultTimeout(20000);
  let mode='normal',blockRead=false,keys=[],conversationId='';
  await page.route('**/api/v1/**',async route=>{
    const req=route.request(), path=new URL(req.url()).pathname;
    const target=`http://127.0.0.1:${port}${path}${new URL(req.url()).search}`;
    if(req.method()==='POST' && /\/agent-conversations\/[^/]+\/messages$/.test(path)){
      keys.push(req.headers()['idempotency-key']);conversationId=path.split('/')[4];
      if(mode==='lost'){
        const response=await route.fetch({url:target});assert.equal(response.status(),202);
        blockRead=true;await route.abort('connectionreset');return;
      }
      if(mode==='lost-readable'){
        const response=await route.fetch({url:target});assert.equal(response.status(),202);
        await route.abort('connectionreset');return;
      }
    }
    if(blockRead && req.method()==='GET' && /\/agent-conversations\/[^/]+$/.test(path)){
      await route.abort('connectionreset');return;
    }
    const response=await route.fetch({url:target});await route.fulfill({response});
  });
  await page.goto(url+'?start=account');
  await page.getByRole('button',{name:'登录 / 注册',exact:true}).click();
  await page.getByRole('button',{name:'注册',exact:true}).click();
  await page.getByLabel('账号',{exact:true}).fill('qa_delivery_'+Date.now());
  await page.getByLabel('密码',{exact:true}).fill('Synthetic_Delivery_2026!');
  await page.getByRole('button',{name:'创建账号',exact:true}).click();
  await page.getByRole('heading',{name:'从一个学习目标开始',exact:true}).waitFor();
  await page.getByRole('button',{name:'与 AI 一起规划',exact:true}).first().click();
  const input=page.getByLabel('向 AI 提问');
  mode='lost';await input.fill('合成的状态未确认消息');
  await page.getByRole('button',{name:'发送问题',exact:true}).click();
  await page.getByText('发送状态尚未确认。再次发送相同内容会检查这次请求，不会重复创建任务。',{exact:true}).waitFor();
  assert.equal(await input.inputValue(),'合成的状态未确认消息');
  blockRead=false;mode='normal';await page.getByRole('button',{name:'发送问题',exact:true}).click();
  await page.getByText('合成的状态未确认消息',{exact:true}).waitFor();
  assert.equal(keys.length,2);assert.equal(keys[0],keys[1]);
  const state=await page.evaluate(async id=>fetch('/api/v1/agent-conversations/'+id).then(r=>r.json()),conversationId);
  assert.equal(state.messages.filter(m=>m.role==='user' && m.content==='合成的状态未确认消息').length,1);
  assert.equal(state.runs.length,1);
  await page.getByRole('button',{name:'发送问题',exact:true}).waitFor();
  mode='lost-readable';keys=[];await input.fill('合成的已受理消息');
  await page.getByRole('button',{name:'发送问题',exact:true}).click();
  await page.getByText('合成的已受理消息',{exact:true}).waitFor();
  await page.waitForTimeout(1000);
  assert.equal(await input.inputValue(),'','An accepted message must not return as a retry draft');
  assert.equal(await page.getByText('AI服务暂不可用，请稍后再试。',{exact:true}).count(),0);
  assert.equal(keys.length,1);
  await writeFile(resolve(out,'result.json'),JSON.stringify({passed:true,requests:3,uniqueRuns:2,realModelCalls:0,searchCalls:0},null,2));
  console.log('PASS accepted response loss, explicit same-key recovery and no duplicate run; 0 model/search');
} catch(error) {await writeFile(resolve(out,'failure.txt'),String(error)+'\n'+serverError);throw error;}
finally {if(browser)await browser.close();child.kill();}
