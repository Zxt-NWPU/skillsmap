import { learningAdviceFixture } from "./learning-advice-fixture.mjs";
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { goal, graph, events } from "./candidate-review-fixture.mjs";
import { readFile } from "node:fs/promises";
const proposal=JSON.parse(await readFile(new URL('../../../packages/contracts/examples/expand-proposal.json',import.meta.url),'utf8'));
const url=process.env.SKILLSMAP_WEB_TEST_URL||"http://127.0.0.1:5173/", origin=new URL(url).origin;
const browser=await chromium.launch({executablePath:process.env.SKILLSMAP_BROWSER_PATH||"C:/Program Files/Google/Chrome/Application/chrome.exe",headless:true});
const page=await browser.newPage({viewport:{width:1600,height:1000},reducedMotion:"reduce"});
const errors=[],external=[],writes=[];page.on("pageerror",e=>errors.push(e.message));
let c=null;
await page.addInitScript(()=>localStorage.setItem("skillsmap.ui.data-mode.v1","account"));
await page.route("**/*",async route=>{
 const request=route.request(),u=new URL(request.url());
 if(u.origin!==origin){external.push(u.href);return route.abort();}
 if(!u.pathname.startsWith("/api/v1/"))return route.continue();
 const path=u.pathname.slice(7),json=value=>route.fulfill({json:value});
 if(request.method()!=="GET"){
  const body=request.postDataJSON();writes.push({path,body});
  assert(request.headers()["x-csrf-token"]);assert(request.headers()["idempotency-key"]);
  if(path==="/algorithm-agent-conversations"){c={conversation_id:"agent-test",conversation_version:1,goal_id:body.goal_id,messages:[],active_action:null,goal_conversation_id:null,last_job_id:null,updated_at:"2026-10-09T00:00:00Z",job:null,patch:null};return json(c);}
  if(path.endsWith("/turns")){c={...c,conversation_version:c.conversation_version+1,messages:[...c.messages,{message_id:"user-1",role:"user",text:body.message,created_at:c.updated_at},{message_id:"assistant-1",role:"assistant",text:"已提出行动，尚未执行",created_at:c.updated_at}],active_action:{action_id:"action-test",kind:"expand",parameters:{node_id:graph.nodes[0].node_id,instruction:body.message,target_graph_version:null},base_goal_version:goal.goal_version,base_graph_version:goal.graph_version,requires_confirmation:true}};return json(c);}
  if(path.endsWith("/actions")){c={...c,conversation_version:c.conversation_version+1,active_action:null,last_job_id:body.accept?"job-test":null,job:body.accept?{job_id:"job-test",goal_id:goal.goal_id,status:"queued",result_patch_id:null,error:null,warnings:[]}:null};return json(c);}
  if(path==='/patches/patch-test/accept'){assert.equal(body.acknowledge_warnings,true);c.patch.status='accepted';return json(c.patch);}
  throw Error("unexpected mutation: "+path);
 }
 if(path==="/auth/session")return json({user:{user_id:"test-owner",username:"synthetic"},csrf_token:"synthetic-csrf",algorithm_mode:"member_b_live"});
 if(path==="/ai/status")return json({enabled:false,text_ready:false,vision_ready:false,search_ready:false,text_model:"glm-4.5-air",vision_model:"glm-4.6v",search_depth:"basic",search_usage:{daily_attempts:0,monthly_attempts:0,daily_limit:30,monthly_limit:900},warnings:[]});
 if(path==='/user-memories'||path==='/agent-conversations/catalog'||path==='/agent-conversations'||path.endsWith('/rule-practices'))return json([]);
 if(path.endsWith('/learning-workspace'))return json({goal_id:goal.goal_id,goal_version:goal.goal_version,graph_version:goal.graph_version,
  history_cutoff:'2026-10-09T00:00:00Z',event_count:events.length,ledger:{current_graph_targets:[],entries:[],unmapped:[]},
  plan:{status:'ready',selected_action:null},resources:[],node_titles:Object.fromEntries(graph.nodes.map(n=>[n.node_id,n.title])),
  unmapped_events:[],warnings:[],agent_plan:null,agent_plan_stale:false,agent_plan_stale_reasons:[],agent_practices:[],agent_abilities:[],working_patch_id:null});
 if(path==="/goals")return json([goal]);
 if(path==="/learner-events")return json({items:events,next_cursor:null});
 if(path.endsWith("/learning-advice"))return json(learningAdviceFixture(goal,graph,events));
 if(path.endsWith("/graph"))return json(graph);
 if(path.endsWith("/patch-proposals")||path.endsWith("/jobs")||path.endsWith("/graph-versions"))return json([]);
 if(path.endsWith("/view-state"))return json({view_version:0,layout:"map",positions:[],viewport:{x:0,y:0,zoom:.65},focused_node_id:null});
 if(path==="/algorithm-agent-conversations")return json(c?[c]:[]);
 if(path==="/algorithm-agent-conversations/agent-test")return json(c);
 throw Error("unexpected read: "+path);
});
try{
 await page.goto(url);await page.locator('.app[data-storage="account"]').waitFor();
 const button=name=>page.getByRole("button",{name,exact:true});
 await page.getByRole('button',{name:'账号空间',exact:true}).click();await page.locator('.advanced-tools summary').click();await button("行动对话").click();await button("当前目标新对话").click();
 await page.getByRole("textbox",{name:"行动要求"}).fill("细分当前节点");await button("提出行动").click();
 await button("确认执行").waitFor();assert.equal(writes.filter(x=>x.path.endsWith("/actions")).length,0);
 await button("取消行动").click();await button("提出行动").waitFor();assert.equal(c.last_job_id,null);
 await page.getByRole("textbox",{name:"行动要求"}).fill("细分Python");await button("提出行动").click();await button("确认执行").click();
 await page.getByText("任务：queued",{exact:true}).waitFor();assert.equal(c.last_job_id,"job-test");
 await page.keyboard.press("Escape");await page.getByRole('button',{name:'账号空间',exact:true}).click();await page.locator('.advanced-tools summary').click();await button("行动对话").click();await page.getByText("任务：queued",{exact:true}).waitFor();
 c.job={...c.job,status:'succeeded',result_patch_id:'patch-test'};
 c.patch={...proposal,patch_id:'patch-test',goal_id:goal.goal_id,base_goal_version:goal.goal_version,base_graph_version:goal.graph_version,content_status:'sourced',status:'proposed',warnings:['合成来源限制提示'],
   review_summary:{patch_id:'patch-test',status:'passed',binding_valid:true,authorized_for_publication:true,checked_at:c.updated_at,reviewer_kind:'human',reviewer_configured:true,checks:{passed:1,pending:0,failed:0}}};
 await button('刷新任务与候选').click();await page.getByText('合成来源限制提示',{exact:true}).waitFor();
 assert(await button('接受候选').isDisabled());await page.getByRole('checkbox',{name:'我已阅读候选的来源与限制提示'}).check();
 assert(!(await button('接受候选').isDisabled()));await button('接受候选').click();
 await page.getByText('候选审查 · accepted',{exact:true}).waitFor();
 assert.equal(external.length,0);assert.deepEqual(errors,[]);
 console.log("PASS action proposal pauses, cancellation, explicit queue, persisted restore, explicit source-warning consent and zero external requests");
}finally{await browser.close();}
