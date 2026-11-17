import assert from 'node:assert/strict';
import {chromium} from 'playwright';
import {mkdir,readFile,writeFile} from 'node:fs/promises';
import {goal,graph} from './candidate-review-fixture.mjs';
import {learningAdviceFixture} from './learning-advice-fixture.mjs';

// Real application + real browser download; all business and external requests intercepted.
const sample=JSON.parse(await readFile(new URL('../../../packages/contracts/examples/learning-history-ai.json',import.meta.url),'utf8'));
sample.goal_id=goal.goal_id;sample.goal_version=goal.goal_version;sample.graph_version=goal.graph_version;
const feedback=sample.agent_practices[0];feedback.practice.goal_id=goal.goal_id;
const question=structuredClone(feedback);
question.message_id='question-message';
Object.assign(question.practice,{record_id:'question-record',stage:'question',feedback:null,outcome:null,answer:null,independence:'unknown'});
const exercise=structuredClone(feedback);exercise.message_id='boolean-message';
Object.assign(exercise.practice,{record_id:'boolean-record',question_id:'boolean-question',activity:'exercise',
  question:'填充缺失值默认会修改原对象吗？',instructions:'判断默认行为。',
  items:[{item_id:'boolean',kind:'boolean',prompt:'默认会修改原对象。'}],responses:[{item_id:'boolean',answer:false}],
  answer:'[{"item_id":"boolean","answer":false}]',feedback:'应区分返回值与原对象。',
  item_feedback:[{item_id:'boolean',feedback:'判断正确。',outcome:'looks_correct',coverage:['列表合并'],evidence_status:'unverified'}]});
sample.agent_practices=[question,feedback,exercise];
const url=process.env.SKILLSMAP_TEST_URL||'http://127.0.0.1:5173/',origin=new URL(url).origin;
const out=process.env.SKILLSMAP_TEST_ARTIFACT_DIR||'../../runtime/cache/learning-history-export';
await mkdir(out,{recursive:true});
let mode='current',view={view_version:0,layout:'map',positions:[],viewport:{x:0,y:0,zoom:.65},focused_node_id:null};
const reads=[],errors=[],external=[];
const browser=await chromium.launch({executablePath:process.env.SKILLSMAP_BROWSER_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1000},reducedMotion:'reduce',acceptDownloads:true});
page.on('pageerror',error=>errors.push(error.message));
await page.addInitScript(()=>localStorage.setItem('skillsmap.ui.data-mode.v1','account'));
await page.route('**/*',async route=>{
  const request=route.request(),parsed=new URL(request.url()),path=parsed.pathname.slice(7);
  const json=(value,status=200)=>route.fulfill({json:value,status});
  if(parsed.origin!==origin){external.push(parsed.href);return route.abort();}
  if(!parsed.pathname.startsWith('/api/v1/'))return route.continue();
  if(request.method()==='PUT'&&path.endsWith('/view-state')){
    view={...request.postDataJSON().state,view_version:view.view_version+1};return json(view);
  }
  assert.equal(request.method(),'GET','The export does not write learning records or call a model');
  if(path==='/auth/session')return json({user:{user_id:'synthetic-owner',username:'synthetic'},csrf_token:'synthetic'});
  if(path==='/ai/status')return json({enabled:false,text_ready:false,vision_ready:false,search_ready:false,agent_mode:'unavailable'});
  if(path==='/goals')return json([goal]);
  if(path==='/learner-events')return json({items:[],next_cursor:null});
  if(path.startsWith('/agent-conversations')||path==='/checks'||path==='/capability-transfers')return json([]);
  if(path.endsWith('/learning-history')){
    const include=parsed.searchParams.get('include_records')==='true';reads.push({include,mode});
    if(mode==='failed')return json({code:'TEMPORARY',message:'合成读取失败'},503);
    if(mode==='delayed')await new Promise(resolve=>setTimeout(resolve,400));
    const value=structuredClone(sample);
    if(!include)Object.assign(value,{records_included:false,learner_events:[],formal_checks:[],rule_practices:[],agent_practices:[]});
    if(mode==='legacy')delete value.agent_practices;
    return json(value);
  }
  if(path.endsWith('/evidence-next-step'))return json({status:'needs_review',message:'合成工作稿',warnings:[],proposal_only:true});
  if(path.endsWith('/learning-advice'))return json(learningAdviceFixture(goal,graph));
  if(path.endsWith('/learning-workspace'))return json({goal_id:goal.goal_id,goal_version:goal.goal_version,graph_version:goal.graph_version,
    history_cutoff:sample.exported_at,event_count:0,ledger:{},plan:{},resources:[],node_titles:{},unmapped_events:[],warnings:[]});
  if(path.endsWith('/graph'))return json(graph);
  if(path.endsWith('/view-state'))return json(view);
  if(['/jobs','/patch-proposals','/graph-versions'].some(s=>path.endsWith(s)))return json([]);
  throw new Error('Unexpected read: '+path);
});
const button=name=>page.getByRole('button',{name,exact:true});
const download=async name=>{
  const waiting=page.waitForEvent('download');await button('下载学习记录 JSON').click();
  const file=await waiting;assert.equal(file.suggestedFilename(),'skillsmap-learning-history.json');
  assert.equal(await file.failure(),null);await file.saveAs(out+'/'+name+'.json');
  return JSON.parse(await readFile(out+'/'+name+'.json','utf8'));
};
try{
  await page.goto(url);await page.locator('.app[data-storage="account"]').waitFor();
  await button('查看节点 '+graph.nodes[0].title).click();
  await button('账号空间').click();await page.locator('.advanced-tools summary').click();await button('记录与复用').click();
  const dialog=page.getByRole('dialog'),privacy=dialog.getByRole('checkbox',{name:'包含学习记录、练习答案与个人说明',exact:true});
  mode='delayed';await button('读取完整学习记录').click();
  assert(await privacy.isDisabled(),'An in-flight private export cannot race a privacy change');
  await dialog.getByText(/AI练习记录 1，项目实践记录 2/).waitFor();
  assert(await button('下载学习记录 JSON').isEnabled());
  const entries=dialog.locator('.learning-history-record');assert.equal(await entries.count(),3);
  await entries.nth(1).locator('summary').click();
  await entries.nth(1).getByText('用过提示或帮助',{exact:true}).waitFor();
  assert((await entries.nth(1).innerText()).includes('combined = group_a + group_b'));
  await entries.nth(2).locator('summary').click();
  await entries.nth(2).getByText('我的作答：错误',{exact:true}).waitFor();
  await page.screenshot({path:out+'/full-history-preview.png'});
  assert.deepEqual(await download('full-history'),sample,'The downloaded JSON preserves tasks, code, feedback and false answers');
  mode='current';await privacy.uncheck();assert(await button('下载学习记录 JSON').isDisabled());
  await button('读取完整学习记录').click();await dialog.getByText(/AI练习记录 0，项目实践记录 0/).waitFor();
  const privateExcluded=await download('privacy-excluded');assert.equal(privateExcluded.records_included,false);
  for(const key of ['learner_events','formal_checks','rule_practices','agent_practices'])assert.deepEqual(privateExcluded[key],[]);
  await privacy.check();mode='legacy';await button('读取完整学习记录').click();
  await dialog.getByRole('alert').getByText('当前服务未提供AI练习与项目记录，请更新服务后重新读取。',{exact:true}).waitFor();
  assert(await button('下载学习记录 JSON').isDisabled(),'An old backend cannot silently produce an incomplete full export');
  mode='failed';await button('读取完整学习记录').click();await dialog.getByRole('alert').getByText('合成读取失败',{exact:true}).waitFor();
  assert(await button('下载学习记录 JSON').isDisabled());
  const failedReads=reads.length;await page.waitForTimeout(450);assert.equal(reads.length,failedReads,'Failure is not automatically replayed');
  mode='current';await button('读取完整学习记录').click();await dialog.getByText(/AI练习记录 1，项目实践记录 2/).waitFor();
  assert.deepEqual(await download('recovered-history'),sample);
  assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
  await writeFile(out+'/result.json',JSON.stringify({passed:true,checks:['full JSON download','AI/project preview','raw answers and assistance','boolean false answer','privacy excludes all records','privacy race blocked','legacy backend blocked','read failure clears stale download','explicit retry'],model_calls:0,search_calls:0,reads,errors,external},null,2));
  console.log('PASS complete AI learning export, actual JSON download, privacy and legacy/failure guards; 0 model/search');
}catch(error){await page.screenshot({path:out+'/failure.png'});await writeFile(out+'/failure.json',JSON.stringify({error:String(error),reads,errors,external},null,2));throw error;}
finally{await browser.close();}
