import assert from 'node:assert/strict';
import {chromium} from 'playwright';
import {mkdir,writeFile} from 'node:fs/promises';
import {goal as formalGoal,graph,patch as examplePatch,scope} from './candidate-review-fixture.mjs';
import {learningAdviceFixture} from './learning-advice-fixture.mjs';

// Fully intercepted real application UI; no account database or provider calls.
const url=process.env.SKILLSMAP_TEST_URL||'http://127.0.0.1:5173/';
const origin=new URL(url).origin;
const out=process.env.SKILLSMAP_TEST_ARTIFACT_DIR||'../../runtime/cache/manual-working-map';
await mkdir(out,{recursive:true});
const goal={...formalGoal,graph_version:0};
const node={node_id:'only-in-working-copy',title:'工作稿里的新节点',description:'仅存在于当前工作稿。',kind:'topic',
  scope:structuredClone(scope),evidence_refs:[]};
const working={...structuredClone(examplePatch),patch_id:'current-working-copy',kind:'initial',
  base_goal_version:goal.goal_version,base_graph_version:0,status:'proposed',content_status:'source_missing',
  validation:{structural:'passed',semantic:'pending',issues:[]},
  operations:[...graph.nodes,node].map(value=>({op:'add_node',value})).concat(graph.edges.map(value=>({op:'add_edge',value})))};
const seed={job_id:'seed-job',goal_id:goal.goal_id,status:'succeeded',result_patch_id:working.patch_id,
  automatic:true,automatic_publication:'pending',created_at:working.created_at,error:null};
let queued=null,view={view_version:0,layout:'map',positions:[],viewport:{x:0,y:0,zoom:.65},focused_node_id:null};
const requests=[],errors=[],external=[];
const browser=await chromium.launch({executablePath:process.env.SKILLSMAP_BROWSER_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1000},reducedMotion:'reduce'});
await page.addInitScript(()=>localStorage.setItem('skillsmap.ui.data-mode.v1','account'));
page.on('pageerror',error=>errors.push(error.message));
await page.route('**/*',async route=>{
  const request=route.request(),parsed=new URL(request.url()),path=parsed.pathname.slice(7);
  const json=(value,status=200)=>route.fulfill({json:value,status});
  if(parsed.origin!==origin){external.push(parsed.href);return route.abort();}
  if(!parsed.pathname.startsWith('/api/v1/'))return route.continue();
  if(request.method()==='PUT' && path.endsWith('/view-state')){
    view={...request.postDataJSON().state,view_version:view.view_version+1};return json(view);
  }
  if(request.method()==='POST' && path.endsWith('/patch-proposals')){
    const body=request.postDataJSON();requests.push(body);
    assert.equal(body.working_patch_id,working.patch_id);
    assert.equal(body.base_graph_version,0);
    assert.equal(body.node_id,node.node_id);
    if(requests.length===1)return json({request_id:'synthetic-error',code:'NOT_FOUND',message:'找不到节点',retryable:false},404);
    queued={job_id:'manual-job',goal_id:goal.goal_id,status:'queued',result_patch_id:null,created_at:working.created_at,error:null};
    return json(queued,202);
  }
  if(request.method()!=='GET')throw new Error('Unexpected write: '+path);
  if(path==='/auth/session')return json({user:{user_id:'synthetic-manual-user',username:'synthetic_manual'},csrf_token:'synthetic'});
  if(path==='/ai/status')return json({enabled:false,text_ready:false,vision_ready:false,search_ready:false,
    agent_mode:'unavailable',text_model:'deepseek-flash',vision_model:'deepseek-flash',provider:'deepseek',calls_allowed:false,search_depth:'native',search_provider:'deepseek'});
  if(path==='/goals')return json([goal]);
  if(path==='/learner-events')return json({items:[],next_cursor:null});
  if(path.startsWith('/agent-conversations'))return json([]);
  if(path.endsWith('/view-state'))return json(view);
  if(path.endsWith('/patch-proposals'))return json([working]);
  if(path.endsWith('/graph-versions'))return json([]);
  if(path.endsWith('/jobs'))return json(queued?[queued,seed]:[seed]);
  if(path==='/jobs/manual-job')return json(queued);
  if(path.endsWith('/learning-advice'))return json(learningAdviceFixture(goal,null));
  if(path.includes('/learning-workspace'))return json({goal_id:goal.goal_id,goal_version:goal.goal_version,graph_version:0,
    history_cutoff:working.created_at,event_count:0,ledger:{},plan:{},resources:[],node_titles:{},unmapped_events:[],warnings:[]});
  throw new Error('Unexpected read: '+path);
});
try{
  await page.goto(url);
  await page.getByRole('button',{name:'查看节点 '+node.title,exact:true}).click();
  await page.getByRole('button',{name:'自己补充知识点',exact:true}).click();
  const dialog=page.getByRole('dialog',{name:'补充「'+node.title+'」的知识点',exact:true});
  const input=dialog.getByRole('textbox',{name:'你希望添加什么？',exact:true});
  await input.fill('比较填0与中位数的练习');
  await dialog.getByRole('button',{name:'预览补充',exact:true}).click();
  await dialog.getByRole('alert').getByText('找不到节点',{exact:true}).waitFor();
  assert.equal(await input.inputValue(),'比较填0与中位数的练习');
  assert.equal(requests.length,1,'A failed supplement is not automatically retried');
  await page.screenshot({path:out+'/manual-error-visible.png'});
  await dialog.getByRole('button',{name:'预览补充',exact:true}).click();
  await dialog.waitFor({state:'hidden'});
  assert.equal(requests.length,2);
  assert.equal(await page.getByRole('button',{name:'查看节点 '+node.title,exact:true}).count(),1);
  assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
  await page.screenshot({path:out+'/manual-working-request-accepted.png'});
  await writeFile(out+'/result.json',JSON.stringify({passed:true,synthetic:true,model_calls:0,search_calls:0,requests,errors,external},null,2));
  console.log('PASS working-draft node identity, visible errors, retained input and explicit retry; 0 real model/search');
}catch(error){await page.screenshot({path:out+'/failure.png'});await writeFile(out+'/failure.json',JSON.stringify({error:String(error),requests,errors,external},null,2));throw error;}
finally{await browser.close();}
