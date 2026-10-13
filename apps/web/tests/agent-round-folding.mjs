import assert from 'node:assert/strict';
import { chromium } from 'playwright';
import { mkdir, writeFile } from 'node:fs/promises';
const url=process.env.SKILLSMAP_TEST_URL||'http://127.0.0.1:5173/';
const origin=new URL(url).origin;
const out=process.env.SKILLSMAP_TEST_ARTIFACT_DIR||'../../artifacts/reports/agent-round-folding-20261013';
await mkdir(out,{recursive:true});
const browser=await chromium.launch({executablePath:process.env.SKILLSMAP_BROWSER_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const page=await browser.newPage({viewport:{width:1500,height:1000},reducedMotion:'reduce'});
const errors=[],unexpected=[];
page.on('pageerror',error=>errors.push(error.message));
// Render the production component with explicitly synthetic streamed snapshots.
// Every business/external request is blocked, never hitting the active account.
await page.route('**/*',async route=>{
  const parsed=new URL(route.request().url());
  if(parsed.origin!==origin || parsed.pathname.startsWith('/api/')){unexpected.push(parsed.href);return route.abort();}
  if(parsed.pathname!=='/src/main.tsx')return route.continue();
  return route.fulfill({contentType:'application/javascript',body:'import "/tests/agent-round-folding-harness.tsx";'});
});
try{
  await page.goto(url);
  const process=page.locator('.agent-activity');
  await process.waitFor();assert.equal(await process.count(),1,'Parent and job traces share one work process');
  const rounds=page.locator('.agent-round-reasoning');
  assert.equal(await rounds.first().getAttribute('open'),'');
  await rounds.first().locator('summary').click();
  await page.evaluate(()=>window.advanceRound());
  await page.waitForFunction(()=>document.querySelector('.agent-round-reasoning p')?.textContent.includes('继续核对'));
  assert.equal(await rounds.first().getAttribute('open'),null,'A stream chunk does not undo a manual fold');
  await rounds.first().locator('summary').click();
  await page.evaluate(()=>window.advanceRound());
  await rounds.nth(1).waitFor();
  await page.waitForFunction(()=>!document.querySelector('.agent-round-reasoning').open);
  assert.equal(await rounds.nth(1).getAttribute('open'),'','The next live round opens independently');
  await rounds.first().locator('summary').click();
  assert.equal(await rounds.nth(1).getAttribute('open'),'','Opening history does not close the active round');
  await page.evaluate(()=>window.advanceRound());
  await page.getByText('正式回答',{exact:true}).waitFor();
  await page.waitForFunction(()=>!document.querySelector('.agent-activity').open);
  await process.locator(':scope > summary').click();
  assert.equal(await rounds.nth(1).getAttribute('open'),null,'Finishing a round automatically folds it');
  await rounds.nth(1).locator('summary').click();
  assert.equal(await rounds.first().getAttribute('open'),'','Previously reopened history remains readable');
  const before=await page.locator('.chat-bubble.assistant').evaluate(el=>Boolean(el.querySelector('.agent-activity').compareDocumentPosition(el.querySelector('.markdown-answer'))&Node.DOCUMENT_POSITION_FOLLOWING));
  assert(before,'Work process precedes the final answer');
  assert.equal(await page.locator('.agent-action-card').count(),0,'An answer without changes has no empty status card');
  await page.screenshot({path:out+'/rounds.png'});
  await page.evaluate(()=>window.openQuizFailure());
  const quiz=page.locator('.agent-practice');await quiz.waitFor();
  await quiz.getByRole('heading',{name:'列表练习',exact:true}).waitFor();
  assert.equal(await quiz.locator('.markdown-code').count(),1,'Question code renders as a code block');
  // A page refresh restores the unsent draft, but never triggers a provider.
  await quiz.getByLabel('练习答案',{exact:true}).fill('刷新前的原答案\n  保留缩进');
  await quiz.getByLabel('我使用了提示或资料',{exact:true}).check();
  await page.reload();
  await page.evaluate(()=>window.openQuizFailure());
  await page.getByLabel('练习答案',{exact:true}).waitFor();
  await quiz.getByRole('heading',{name:'列表练习',exact:true}).waitFor();
  assert.equal(await quiz.getByLabel('练习答案',{exact:true}).inputValue(),'刷新前的原答案\n  保留缩进');
  assert.equal(await quiz.getByLabel('我使用了提示或资料',{exact:true}).isChecked(),true);
  assert.equal(await page.evaluate(()=>window.quizAttempts||0),0,'Refresh does not request grading');
  await quiz.getByLabel('我使用了提示或资料',{exact:true}).uncheck();
  const answer=quiz.getByLabel('练习答案',{exact:true});await answer.fill('3，因为列表有三个元素。');
  await page.screenshot({path:out+'/question-form.png'});
  await quiz.getByRole('button',{name:'提交答案',exact:true}).click();
  await quiz.getByText('这次没有完成，请稍后再试。你的答案已保留。',{exact:true}).waitFor();
  assert.equal(await answer.inputValue(),'3，因为列表有三个元素。');
  assert.equal(await page.evaluate(()=>window.quizAttempts),1,'A failure is not automatically retried');
  await quiz.getByRole('button',{name:'提交答案',exact:true}).click();
  await page.waitForFunction(()=>window.quizAttempts===2);
  await quiz.getByRole('button',{name:'提交答案',exact:true}).waitFor();
  await page.waitForFunction(()=>!document.querySelector('.agent-practice textarea').disabled);
  assert.equal(await quiz.getByText('错误题目的反馈',{exact:true}).count(),0,'A different question never grades this answer');
  assert.equal(await answer.inputValue(),'3，因为列表有三个元素。');
  await quiz.getByRole('button',{name:'提交答案',exact:true}).click();
  await quiz.getByText('结果正确。',{exact:true}).waitFor();
  await page.screenshot({path:out+'/feedback.png'});
  assert.deepEqual(errors,[]);assert.deepEqual(unexpected,[]);
  await writeFile(out+'/result.json',JSON.stringify({passed:true,model_calls:0,search_calls:0,checks:['single trace','live fold','manual fold survives chunks','per-round finish fold','independent history','work before answer','no empty status card','Markdown question','failed answer retained','no automatic retry','feedback bound to question'],errors},null,2));
  console.log('PASS round folding, output ordering, Markdown quiz, failure preservation and wrong-question protection; 0 real model/search');
}catch(error){await page.screenshot({path:out+'/failure.png'});await writeFile(out+'/failure.json',JSON.stringify({error:String(error),errors,unexpected},null,2));throw error;}
finally{await browser.close();}
