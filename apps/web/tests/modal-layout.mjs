import assert from 'node:assert/strict';
import {chromium} from 'playwright';
import {mkdir,writeFile} from 'node:fs/promises';
const out=process.env.SKILLSMAP_TEST_ARTIFACT_DIR||'../../artifacts/reports/modal-layout';await mkdir(out,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.SKILLSMAP_BROWSER_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe'});
const page=await browser.newPage({reducedMotion:'reduce'});const errors=[],results=[];page.on('pageerror',e=>errors.push(e.message));
await page.addInitScript(()=>localStorage.setItem('skillsmap.ui.data-mode.v1','guest'));
await page.route('**/api/v1/**',r=>r.fulfill({json:{user:null,csrf_token:'synthetic-modal',algorithm_mode:'mock'}}));
try {
 await page.goto(process.env.SKILLSMAP_TEST_URL||'http://127.0.0.1:5173/');
 await page.locator('.react-flow__node').first().waitFor();
 for(const width of [1600,390])for(const theme of ['game','water','galaxy','cosmos','lumen']){
  await page.setViewportSize({width,height:width===390?844:1000});
  await page.getByLabel('界面主题').selectOption(theme);await page.waitForTimeout(750);
  if(width===390){
   const gap=await page.evaluate(()=>document.querySelector('.map-search').getBoundingClientRect().left-document.querySelector('.atlas-domains').getBoundingClientRect().right);
   assert(gap>=4,theme+' mobile domains overlap search: '+gap);
  }
  await page.getByRole('button',{name:'显示设置',exact:true}).click();await page.getByRole('dialog').waitFor();
  await page.locator('.modal-content').evaluate(el=>{const p=document.createElement('p');p.textContent='长内容滚动检查。'.repeat(500);el.append(p);});
  const before=await page.locator('.modal > header').boundingBox();
  await page.locator('.modal-content').evaluate(el=>{el.scrollTop=el.scrollHeight;});
  const body=await page.locator('.modal-content').evaluate(el=>({scroll:el.scrollTop,height:el.clientHeight,total:el.scrollHeight}));assert(body.scroll>0);
  const after=await page.locator('.modal > header').boundingBox();assert(Math.abs(before.y-after.y)<1);
  const close=await page.getByRole('button',{name:'关闭弹窗',exact:true}).boundingBox();assert(close.y>=0&&close.y+close.height<=(width===390?844:1000));
  assert(await page.getByRole('button',{name:'关闭弹窗',exact:true}).evaluate(el=>{const r=el.getBoundingClientRect();return el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));}),'Close button must remain above the main navigation');
  if(theme==='lumen')await page.screenshot({path:`${out}/scroll-${width}.png`});
  await page.getByRole('button',{name:'关闭弹窗',exact:true}).click();results.push({theme,width,header_stays_visible:true});
 }
 assert.equal(errors.length,0);await writeFile(`${out}/report.json`,JSON.stringify({results,errors},null,2));console.log('PASS modal scroll and mobile domains: '+results.length+' theme/viewport cases');
}finally{await browser.close()}
