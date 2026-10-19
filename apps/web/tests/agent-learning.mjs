import { learningAdviceFixture } from "./learning-advice-fixture.mjs";
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";
import {
  goal as baseGoal,
  graph,
  patch as basePatch,
} from "./candidate-review-fixture.mjs";

// All requests are intercepted: no real model, credentials or business writes.
const url = process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173/";
const origin = new URL(url).origin;
const browser = await chromium.launch({
  executablePath:
    process.env.SKILLSMAP_BROWSER_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const page = await browser.newPage({
  viewport: { width: 1600, height: 1000 },
  reducedMotion: "reduce",
});
page.setDefaultTimeout(15000);
if (process.env.SKILLSMAP_TEST_LOW_POWER === "true")
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "hardwareConcurrency", {get:()=>2});
    Object.defineProperty(navigator, "deviceMemory", {get:()=>2});
  });
const out = process.env.SKILLSMAP_TEST_ARTIFACT_DIR || "../../artifacts/reports/agent-ux-20261010/browser";
await mkdir(out, { recursive: true });
const errors = [],
  writes = [],
  external = [];
page.on("pageerror", (e) => errors.push(e.message));
const goal = { ...structuredClone(baseGoal), graph_version: 0 };
const candidate = {
  ...structuredClone(basePatch),
  goal_id: goal.goal_id,
  base_goal_version: goal.goal_version,
  base_graph_version: 0,
  patch_id: "working-1",
  created_at: "2026-10-09T08:00:00Z",
  status: "proposed",
  operations: [
    ...graph.nodes.map((value) => ({ op: "add_node", value })),
    ...graph.edges.map((value) => ({ op: "add_edge", value })),
  ],
  validation: { structural: "passed", semantic: "pending" },
};
const job = {
  job_id: "working-job",
  goal_id: goal.goal_id,
  status: "succeeded",
  result_patch_id: candidate.patch_id,
  error: null,
  warnings: [],
  automatic: true,
  automatic_publication: "pending",
};
const conversation = {
  conversation_id: "learning-thread",
  conversation_version: 1,
  goal_id: goal.goal_id,
  goal_conversation_id: null,
  autonomous: true,
  title: goal.spec.title,
  updated_at: candidate.created_at,
  messages: [],
  runs: [],
};
const workspace = {
  node_resources:[{node_id:graph.nodes[0].node_id,source:{source_id:'body-source',url:'https://example.com/concrete-chapter',title:'具体学习章节',verification_status:'unverified',checked_at:null},
    content_basis:'page_excerpt',read_at:'2026-10-15T00:00:00Z',validity:{status:'current',reason:null},
    document:{excerpt:'这是实际读取的合成正文，保留重复项。',sha256:'a'.repeat(64),truncated:false}},
    {node_id:graph.nodes[0].node_id,source:{source_id:'old-source',url:'https://example.com/old-chapter',title:'过期章节',verification_status:'unverified',checked_at:null},
    content_basis:'link_metadata',read_at:null,validity:{status:'needs_update',reason:'content_changed'}}],
  goal_id: goal.goal_id,
  goal_version: goal.goal_version,
  graph_version: 0,
  history_cutoff: candidate.created_at,
  event_count: 0,
  decision_basis_id: "db-synthetic-initial",
  ledger: {},
  plan: { status: "ready", selected_action: null },
  resources: [],
  node_titles: Object.fromEntries(graph.nodes.map((n) => [n.node_id, n.title])),
  unmapped_events: [],
  warnings: [],
  agent_plan: null,
  agent_plan_stale: false,
  agent_plan_stale_reasons: [],
  agent_practices: [],
  working_patch_id: candidate.patch_id,
};
const question = {
  record_id: "question-record",
  question_id: "question-1",
  goal_id: goal.goal_id,
  stage: "question",
  question: "两份名单合并后如何保留重复名字？",
  coverage: ["列表合并"],
  created_at: candidate.created_at,
  feedback: null,
  outcome: null,
  answer: null,
  independence: "unknown",
  grading_mode: "ai_feedback",
};
const libraryChanges=[];
let injectedViewConflict=false;
const acceptedViewVersions=[];
let savedView={view_version:0,layout:'map',positions:[],viewport:{x:0,y:0,zoom:.65},focused_node_id:null};
let memories=[{memory_id:"memory-fixture",memory_version:1,status:"active",content:"循环还需要加强",tags:["Python","循环"],kind:"ability",quotes:["我会一点列表，但是循环还不太会"],created_at:conversation.updated_at,updated_at:conversation.updated_at,evidence_status:"unverified",origin:"agent",conversation_id:conversation.conversation_id,goal_id:goal.goal_id}];
await page.addInitScript(() =>
  localStorage.setItem("skillsmap.ui.data-mode.v1", "account"),
);
await page.route("**/*", async (route) => {
  const req = route.request(),
    parsed = new URL(req.url()),
    path = parsed.pathname.slice(7);
  if (parsed.origin !== origin) {
    external.push(parsed.href);
    return route.abort();
  }
  if (!parsed.pathname.startsWith("/api/v1")) return route.continue();
  const json = (value) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(value),
    });
  if (req.method()==='PUT' && path.endsWith('/view-state')) {
    const body=req.postDataJSON();
    // Exercise the real server's CAS protocol, including a concurrent tab save.
    if(!injectedViewConflict){injectedViewConflict=true;savedView={...savedView,view_version:savedView.view_version+1};}
    if(body.base_view_version!==savedView.view_version)return route.fulfill({status:409,contentType:'application/json',body:JSON.stringify({code:'VERSION_CONFLICT',message:'合成视图冲突',retryable:false,request_id:'fixture-learning-view'})});
    assert.equal(body.base_view_version,savedView.view_version);
    acceptedViewVersions.push(body.base_view_version);
    savedView={...body.state,view_version:savedView.view_version+1};return json(savedView);
  }
  if (req.method()==="DELETE" && path==="/memories/memory-fixture") {
    libraryChanges.push({path,body:req.postDataJSON()});memories=[];
    return json({status:"deleted",memory_version:2});
  }
  if (req.method()==="PATCH" && path==="/agent-conversations/learning-thread") {
    const body=req.postDataJSON();libraryChanges.push({path,body});
    assert.equal(body.base_conversation_version,conversation.conversation_version);
    Object.assign(conversation,body.title?{title:body.title}:{archived:body.archived});conversation.conversation_version++;
    return json(conversation);
  }
  if (req.method() !== "GET") {
    const body = req.postDataJSON();
    writes.push({ path, body });
    assert.equal(
      path,
      "/agent-conversations/learning-thread/messages",
      "No manual review, fixed practice or direct graph mutation",
    );
    assert.equal(body.autonomous, true);
    const index = writes.length,
      stamp = `2026-10-09T08:0${index}:00Z`;
    let kind = "answer",
      data = { automatic: true },
      answer = "可以，按你的目标继续。";
    if(body.practice_turn?.activity==='project') {
      kind='practice';
      const task={...question,activity:'project',record_id:'project-task',question_id:'project-question',
        question:'## 合并名单的小作品\n提交代码并说明怎样保留重复项。',validity:{status:'current',reason:null,method:'node-content-v1'},
        items:[{item_id:'code',kind:'text',prompt:'提交代码或说明',coverage:question.coverage}]};
      if(body.practice_turn.stage==='question'){data={...data,practice:task};answer=task.question;}
      else {const record={...task,record_id:'project-feedback',stage:'feedback',answer:body.message,responses:body.practice_turn.responses,
        feedback:'作品中的循环处理需要再巩固。',outcome:'needs_work',independence:'unknown',item_feedback:[{
          item_id:'code',feedback:'需要处理所有名单项。',outcome:'needs_work',coverage:question.coverage,evidence_status:'unverified',next_step:'先练循环。'}]};
        data={...data,practice:record};answer=record.feedback;}
    } else if(body.message==='根据作品反馈，继续调整学习路线。') {
      const weak={...structuredClone(graph.nodes[0]),node_id:'project-weakness',title:'循环处理',description:'按作品反馈补充的合成练习',scope:{...structuredClone(graph.nodes[0].scope),coverage:['循环处理']}};
      const relation={...structuredClone(graph.edges[0]),edge_id:'project-application',source_id:graph.nodes[0].node_id,target_id:weak.node_id,relation:'application',requirement:'optional'};
      graph.nodes.push(weak);graph.edges.push(relation);
      candidate.patch_id='project-working';candidate.created_at=stamp;
      candidate.operations.push({op:'add_node',value:weak},{op:'add_edge',value:relation});
      job.result_patch_id=candidate.patch_id;workspace.working_patch_id=candidate.patch_id;
      workspace.node_titles[weak.node_id]=weak.title;
      kind='edit_graph';answer='根据作品反馈，只补循环练习。';
      data={...data,local_replan:{reason:'作品暴露了循环处理的薄弱点。'},round_operations:[{op:'add_node',value:weak},{op:'add_edge',value:relation}]};
    } else if (index === 1) {
      assert.equal(
        body.node_id,
        graph.nodes[0].node_id,
        "Draft node is a real context",
      );
      workspace.agent_plan = {
        plan_id: "plan-1",
        goal_id: goal.goal_id,
        goal_version: goal.goal_version,
        graph_version: 0,
        working_patch_id: candidate.patch_id,
        event_refs: [],
        created_at: stamp,
        sources: [],
        basis: "agent",
        evidence_status: "unverified",
        summary: "先整理名单，再练习读写文件。",
        capability_notes: ["已自述理解列表，尚未独立核验。"],
        steps: [
          {
            node_id: graph.nodes[0].node_id,
            title: "Agent安排的名单练习",
            activity: "合并名单，保留重复名字，再打印结果。",
            reason: "贴近实际用途。",
            source_ids: [],
          },
        ],
      };
      kind = "next_steps";
      data = {
        ...data,
        agent_recommendation: true,
        learning_plan: workspace.agent_plan,
      };
      answer = workspace.agent_plan.summary;
    } else if (index === 2) {
      kind = "practice";
      data = { ...data, practice: question };
      answer = question.question;
      workspace.agent_practices = [question];
    } else if (index === 3) {
      const record = {
        ...question,
        record_id: "feedback-record",
        stage: "feedback",
        created_at: stamp,
        answer: body.message,
        feedback: "a+b可以合并且保留重复项。再试试extend。",
        outcome: "looks_correct",
      };
      workspace.agent_practices = [record, question];
      workspace.review_plan = {method_version:"bound-feedback-spacing-v1",evaluated_at:stamp,items:[{
        node_id:body.node_id,record_id:record.record_id,question_id:question.question_id,
        conversation_id:conversation.conversation_id,coverage:record.coverage,mode:"review",
        reason:"隔一段时间再练，看看能否换个场景完成。",due_at:"2026-10-01T00:00:00Z",
        due:true,interval_days:1,successful_days:1,evidence_status:"unverified"}]};
      kind = "practice";
      data = { ...data, practice: record };
      answer = record.feedback;
      workspace.agent_plan_stale = true;
      workspace.agent_plan_stale_reasons = ["学习记录、更正或撤销状态已经变化。"];
      workspace.decision_basis_id = "db-synthetic-after-practice";
      workspace.plan = {
        status: "ready",
        selected_action: {
          target_node_id: graph.nodes[1]?.node_id,
          kind: "learn",
          reason: "规则依据建议先练习当前尚未覆盖的节点。",
        },
      };
    } else if (index === 4) {
      kind = "rollback_map";
      data = {
        ...data,
        verification_pending: true,
        round_operations: [{ op: "remove_node", node_id: "removed-detail" }],
      };
      answer = "恢复上一轮的结构。";
    } else if (index === 5) {
      kind = "edit_graph";
      data = { ...data, local_replan: { reason: "先补循环练习，保留文件读写分支。", scope_kind: "local", protected_node_count: 2 },
        round_operations: [{op:"update_node",value:graph.nodes[0]}] };
      answer = "先补一小段循环练习。";
    } else if (index === 6) {
      data = { ...data, learner_state_updated: true, diagnostic_question: {question_id:"diagnostic-1", question:"你能独立用循环打印名单吗？"} };
      answer = "你能独立用循环打印名单吗？";
    }
    const action = {
      action_id: `action-${index}`,
      kind,
      status: "completed",
      title: "学习安排",
      goal_conversation_id: null,
      job_id: null,
      patch_id: ["rollback_map","edit_graph"].includes(kind) ? candidate.patch_id : null,
      node_id: body.node_id,
      instruction: body.message,
      data,
    };
    conversation.conversation_version += 2;
    conversation.updated_at = stamp;
    conversation.messages.push(
      {
        message_id: `u-${index}`,
        role: "user",
        content: body.message,
        ...(body.practice_turn?.responses ? {display_content:body.practice_turn.responses.map((r,i)=>`交付${i+1}：${r.answer}`).join('\n\n')} : {}),
        node_id: body.node_id,
        context_title: null,
        created_at: stamp,
        actions: [],
      },
      {
        message_id: `a-${index}`,
        role: "assistant",
        content: answer,
        node_id: body.node_id,
        context_title: null,
        created_at: stamp,
        actions: [action],
      },
    );
    if (index === 1) await new Promise(resolve => setTimeout(resolve,700));
    return json(conversation);
  }
  if (path === "/auth/session")
    return json({
      user: { user_id: "synthetic-agent-user", username: "synthetic_agent" },
      csrf_token: "synthetic",
      algorithm_mode: "member_b_live",
    });
  if (path === "/ai/status")
    return json({
      enabled: true,
      text_ready: true,
      vision_ready: true,
      search_ready: false,
      text_model: "deepseek-flash",
      vision_model: "deepseek-flash",
      search_depth: "native",
      agent_mode: "model",
    });
  if (path === "/goals") return json([goal]);
  if (path === "/learner-events") return json({ items: [], next_cursor: null });
  if (path === "/rule-practices" || path.endsWith("/graph-versions"))
    return json([]);
  if (path === "/memories") return json(memories);
  if (path === "/agent-conversations/catalog") return json([{conversation_id:conversation.conversation_id,goal_id:goal.goal_id,conversation_version:conversation.conversation_version,title:conversation.title,updated_at:conversation.updated_at,archived:Boolean(conversation.archived),message_count:conversation.messages.length,preview:conversation.messages.at(-1)?.content||"",running:false}]);
  if (path === "/agent-conversations")
    return json(parsed.searchParams.has("unbound") ? [] : [conversation]);
  if (path.startsWith("/agent-conversations/")) return json(conversation);
  if (path.endsWith("/learning-workspace")) return json(workspace);
  if (path.endsWith("/patch-proposals")) return json([candidate]);
  if (path.endsWith("/jobs")) return json([job]);
  if (path.startsWith("/patches/")) return json(candidate);
  if (path.endsWith("/graph"))
    return route.fulfill({
      status: 404,
      contentType: "application/json",
      body: JSON.stringify({ code: "NOT_FOUND", message: "尚无正式图" }),
    });
  if (path.endsWith("/view-state"))
    return json(savedView);
  if (path.endsWith("/learning-advice")) return json(learningAdviceFixture(goal, goal.graph_version ? graph : null));
  throw new Error("Unexpected read: " + path);
});
const input = () => page.getByPlaceholder("告诉我你的目标，或继续问一个问题…");
const openLearning = async () => {
  await page.getByRole("button", {name:"账号空间",exact:true}).click();
  await page.locator(".advanced-tools summary").click();
  await page.getByRole("button", {name:"学习建议",exact:true}).click();
};
const send = async (text, reply) => {
  await input().fill(text);
  await page.getByRole("button", { name: "发送问题", exact: true }).click();
  await page.getByText(reply, { exact: true }).first().waitFor();
};
try {
  workspace.agent_abilities=[{observation_id:'ability-1',goal_id:goal.goal_id,created_at:candidate.created_at,quote:'我会一点列表，但是循环还不太会',coverage:['列表与循环'],status:'needs_help',evidence_status:'unverified'}];
  await page.goto(url);
  await page.getByRole("button", {name:"与 AI 一起规划", exact:true}).first().click();
  await input().waitFor();
  await page.locator(".react-flow__node").first().waitFor();
  const showDetails = page.getByRole("button", {name:/^显示(?:全部)?知识点$/});
  if (await showDetails.isVisible()) await showDetails.click();
  await page.locator(".react-flow__edge-path").first().waitFor();
  // Node selection rebuilds controlled nodes after their first measurement.
  // Connections must remain visible, including before any model request.
  for (const node of [graph.nodes[1], graph.nodes[0]]) {
    await page.getByRole("button", {name:`查看节点 ${node.title}`,exact:true}).click();
    await page.locator(".react-flow__edge-path").first().waitFor();
  }
  assert.equal(writes.length,0,"Selecting a node does not call the model");
  assert.equal(await page.locator('.agent-header').getByText('DeepSeek',{exact:true}).count(),0);
  await input().fill("安排我下一步怎么学");
  await page.getByRole("button",{name:"发送问题",exact:true}).click();
  assert.equal(await input().inputValue(),"",'Send clears the composer immediately');
  await input().fill("下一轮的草稿");
  await page.getByLabel("关闭 AI 对话",{exact:true}).click();
  await page.waitForTimeout(1000);
  await page.getByRole("button",{name:"与 AI 一起规划",exact:true}).first().click();
  await page.getByText("先整理名单，再练习读写文件。",{exact:true}).first().waitFor();
  assert.equal(await input().inputValue(),"下一轮的草稿",'Completion preserves the next draft');
  await input().fill("");
  assert.equal(await page.getByRole("button", {name:"学习路线",exact:true}).count(),0);
  await page.getByText("更新学习安排",{exact:true}).first().waitFor();
  for (const theme of ["game", "water", "galaxy", "cosmos", "lumen"]) {
    await page.getByLabel("界面主题").selectOption(theme);
    await page.waitForTimeout(800);
    await page.getByText("先整理名单，再练习读写文件。",{exact:true}).first().waitFor();
    await page.screenshot({path:`${out}/plan-chat-${theme}.png`});
  }
  await page.getByRole('button',{name:'个人记忆',exact:true}).first().click();
  await page.locator('.memory-entry').getByText('循环还需要加强',{exact:true}).waitFor();
  await page.locator('.memory-entry summary').click();
  await page.getByText('我会一点列表，但是循环还不太会',{exact:true}).last().waitFor();
  for (const theme of ["game","water","galaxy","cosmos","lumen"]) {
    await page.getByLabel("界面主题").selectOption(theme);await page.waitForTimeout(750);
    await page.locator(".memory-entry").waitFor();await page.screenshot({path:`${out}/memory-${theme}.png`});
  }
  await page.getByRole("button",{name:"删除记忆：循环还需要加强",exact:true}).click();
  await page.getByText("还没有相关记忆。聊聊你的基础、偏好或最近学过的内容。",{exact:true}).waitFor();
  assert.equal(libraryChanges[0].body.base_memory_version,1);

  await page
    .getByRole("button", { name: "技能地图", exact: true })
    .first()
    .click();
  await page.getByRole("button", {name:"关闭 AI 对话",exact:true}).click();
  await page.locator('.react-flow__node').first().click();
  await page.getByRole("button", {name:"简单自查",exact:true}).click();
  const quiz = page.locator('.agent-practice');
  await quiz.waitFor();
  const beforeQuiz = writes.length;
  assert.equal(writes.length,beforeQuiz,'Opening the panel never calls a model');
  await quiz.getByRole('button',{name:'开始练习',exact:true}).click();
  await quiz.getByText(question.question,{exact:true}).waitFor();
  assert.equal(await page.locator('.agent-pane').count(),0,'The quiz works independently of the chat UI');
  assert.equal(await quiz.locator('textarea').count(),1);
  await quiz.getByLabel('练习答案',{exact:true}).fill('我用a+b，保留所有重复名字');
  await quiz.getByRole('button',{name:'稍后作答',exact:true}).click();
  await page.getByRole('button',{name:'简单自查',exact:true}).click();
  assert.equal(await quiz.getByLabel('练习答案',{exact:true}).inputValue(),'我用a+b，保留所有重复名字','An unsent answer survives closing the panel in this page');
  assert.equal(writes.length,beforeQuiz+1,'Closing/reopening does not infer again');
  await quiz.getByRole('button',{name:'提交答案',exact:true}).click();
  await quiz.getByText('a+b可以合并且保留重复项。再试试extend。',{exact:true}).waitFor();
  assert.equal(writes.at(-1).body.message,'我用a+b，保留所有重复名字','Grading stores the actual answer, without UI instructions');
  assert.deepEqual(writes.at(-1).body.practice_turn,{stage:"feedback",question_id:question.question_id,help_used:false});
  assert.equal(writes.at(-1).body.track_learner,false);
  for(const theme of ['game','water','galaxy','cosmos','lumen']) {
    await page.getByRole('button',{name:'关闭弹窗',exact:true}).click();
    await page.getByLabel('界面主题').selectOption(theme);await page.waitForTimeout(750);
    await page.getByRole('note',{name:'复习建议'}).getByText('适合现在巩固',{exact:true}).waitFor();
    await page.getByRole('region',{name:'待巩固知识点'}).getByRole('button').first().waitFor();
    await page.getByRole('button',{name:'简单自查',exact:true}).click();
    await quiz.getByText('a+b可以合并且保留重复项。再试试extend。',{exact:true}).waitFor();
    await page.screenshot({path:`${out}/quiz-${theme}.png`});
  }
  await quiz.getByRole('button',{name:'继续学习',exact:true}).click();
  const reviewWrites=writes.length;
  await page.getByRole('region',{name:'待巩固知识点'}).getByRole('button').first().click();
  await quiz.getByText('a+b可以合并且保留重复项。再试试extend。',{exact:true}).waitFor();
  assert.equal(writes.length,reviewWrites,'Review entry restores the exercise without inference');
  await quiz.getByRole('button',{name:'继续学习',exact:true}).click();
  await page.getByRole('button',{name:'简单自查',exact:true}).click();
  await page.locator('.agent-practice').getByText('a+b可以合并且保留重复项。再试试extend。',{exact:true}).waitFor();
  assert.equal(writes.length,beforeQuiz+2,'Reopening restores the question/feedback without inference');
  await page.getByRole('button',{name:'关闭弹窗',exact:true}).click();
  await page
    .getByRole("button", { name: "对话管理", exact: true })
    .first()
    .click();
  await page.locator(".conversation-library").getByText("a+b可以合并且保留重复项。再试试extend。",{exact:true}).waitFor();
  assert.ok(
    (await page.locator(".conversation-library").textContent()).includes(
      "a+b可以合并且保留重复项。再试试extend。",
    ),
  );
  const count = writes.length;
  await page.reload();
  await openLearning();
  await page.locator(".journey-next").getByText(graph.nodes[1].title, {exact:true}).waitFor();
  await page.waitForFunction(
    () => document.querySelector(".journey-next")?.getAttribute("data-decision-basis-id") === "db-synthetic-after-practice",
  );
  assert.equal(
    await page.locator(".journey-next").getAttribute("data-decision-basis-id"),
    "db-synthetic-after-practice",
    "The current recommendation stays bound to the backend decision basis",
  );
  await page.getByText("学习记录已更新，原安排保留在历史中，待重新调整。", {exact:true}).waitFor();
  await page.getByText("学习记录、更正或撤销状态已经变化。", {exact:true}).waitFor();
  assert.equal(await page.locator(".journey-agent-plan").count(),0,"Expired AI steps are not rendered as the current route");
  assert.equal(writes.length,count,"A reload recomputes local advice without sending model requests");
  await page.getByRole("button", {name:"与 AI 一起规划", exact:true}).first().click();
  await page
    .getByRole("button", { name: "对话管理", exact: true })
    .first()
    .click();
  await page.locator(".conversation-library").getByText("a+b可以合并且保留重复项。再试试extend。",{exact:true}).waitFor();
  assert.equal(writes.length, count, "Reload cannot infer or grade again");
  await page.getByRole("button",{name:`重命名：${conversation.title}`,exact:true}).click();
  await page.getByLabel("对话名称").fill("Python名单复习");await page.getByRole("button",{name:"保存",exact:true}).click();
  await page.getByRole("button",{name:"Python名单复习",exact:false}).first().waitFor();
  await page.getByRole("button",{name:"归档：Python名单复习",exact:true}).click();
  await page.getByText("没有相关对话。",{exact:true}).waitFor();
  await page.getByLabel("筛选内容").selectOption("已归档");
  await page.getByRole("button",{name:"恢复：Python名单复习",exact:true}).click();
  await page.getByText("没有相关对话。",{exact:true}).waitFor();
  await page.getByLabel("筛选内容").selectOption("全部");
  await page.getByRole("button",{name:"Python名单复习",exact:false}).first().waitFor();
  await page.screenshot({path:`${out}/conversation-manager.png`});

  await page
    .getByRole("button", { name: "技能地图", exact: true })
    .first()
    .click();
  await send("撤销上一轮地图修改", "恢复上一轮的结构。");
  const change = page.locator(".agent-round-changes").last();
  await change.locator("summary").click();
  assert.ok((await change.textContent()).includes("移除 1 个节点"));
  assert.ok(
    !(await change.textContent()).includes(`新增 ${graph.nodes.length}`),
  );
  await send("我不会循环，请只补这部分", "先补一小段循环练习。");
  const localChange=page.locator('.agent-round-changes').last();await localChange.locator('summary').click();
  assert((await localChange.textContent()).includes('先补循环练习，保留文件读写分支。'));
  const cardCount=await page.locator('.agent-action-card').count();
  await send("继续了解我的基础", "你能独立用循环打印名单吗？");
  assert.equal(await page.locator('.agent-action-card').count(),cardCount,'Diagnostic records stay backstage, no extra status card');
  await page.getByRole('button',{name:'关闭 AI 对话',exact:true}).click();
  await page.locator('.react-flow__node').first().click();
  const beforeEvidence=writes.length;
  for(const theme of ['game','water','galaxy','cosmos','lumen']) {
    await page.getByLabel('界面主题').selectOption(theme);await page.waitForTimeout(750);
    await page.getByRole('button',{name:'查看依据',exact:true}).click();
    await page.getByRole('dialog',{name:'资料依据',exact:true}).getByText('这是实际读取的合成正文，保留重复项。',{exact:true}).waitFor();
    assert.equal(await page.getByRole('link',{name:'查看原始资料 ↗'}).getAttribute('href'),'https://example.com/concrete-chapter');
    await page.screenshot({path:`${out}/source-${theme}.png`});await page.getByRole('button',{name:'关闭弹窗',exact:true}).click();
  }
  assert.equal(writes.length,beforeEvidence,'Reading evidence never invokes the Agent');
  assert.equal(await page.getByRole('link',{name:'过期章节',exact:false}).count(),0,'Stale links are not recommended');
  await page.getByRole('button',{name:'查看路径变化',exact:true}).click();
  await page.getByRole('complementary',{name:'路径变更回放'}).waitFor();
  await page.locator('.change-focus').first().waitFor();
  assert((await page.locator('.map-replay').boundingBox()).x>=280,'Replay stays out of the desktop left introduction');
  await page.setViewportSize({width:390,height:844});
  const mobileReplay=await page.locator('.map-replay').boundingBox();
  assert(mobileReplay.x>=0 && mobileReplay.x+mobileReplay.width<=391,'Replay fits a phone with node details open');
  await page.screenshot({path:`${out}/change-replay-mobile.png`});
  await page.setViewportSize({width:1600,height:1000});
  await page.screenshot({path:`${out}/change-replay.png`});
  await page.getByRole('button',{name:'关闭路径回放',exact:true}).click();
  assert.equal(writes.length,beforeEvidence,'Replay never edits the map');
  await page.getByRole('button',{name:'项目实践',exact:true}).click();
  await quiz.getByRole('button',{name:'开始项目',exact:true}).click();
  await quiz.getByText('合并名单的小作品',{exact:true}).waitFor();
  await quiz.locator('textarea').fill('  result = a + b\n  print(result)  ');
  await quiz.getByRole('button',{name:'稍后作答',exact:true}).click();
  await page.getByRole('button',{name:'项目实践',exact:true}).click();
  assert.equal(await quiz.locator('textarea').inputValue(),'  result = a + b\n  print(result)  ');
  await quiz.getByRole('button',{name:'提交作品',exact:true}).click();
  await quiz.getByText('作品中的循环处理需要再巩固。',{exact:true}).waitFor();
  await page.waitForFunction(()=>document.querySelector('.agent-practice')?.textContent?.includes('作品中的循环处理需要再巩固。'));
  await page.getByRole('button',{name:'继续学习',exact:true}).click();
  await page.getByRole('button',{name:'与 AI 一起规划',exact:true}).first().click();
  await page.getByText('根据作品反馈，只补循环练习。',{exact:true}).waitFor();
  assert.equal(await page.getByText('根据作品反馈，继续调整学习路线。',{exact:true}).count(),1,'Internal record references stay out of visible messages');
  assert.equal(writes.filter(w=>w.body?.message==='根据作品反馈，继续调整学习路线。').length,1,'New project feedback initiates exactly one separate planning turn');
  await page.locator('.react-flow__node').filter({hasText:'循环处理'}).waitFor();
  assert.equal(await page.locator('.react-flow__node').count(),3,'Project feedback map appears without refresh or a third user turn');
  await page.screenshot({path:`${out}/project-feedback.png`});
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByLabel("关闭 AI 对话", { exact: true }).click();
  await openLearning();
  await page.getByText("学习记录已更新，原安排保留在历史中，待重新调整。", {exact:true}).waitFor();
  assert.equal(await page.locator(".journey-agent-plan").count(),0);
  assert.ok(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth + 1,
    ),
  );
  assert.deepEqual(errors, []);
  assert.deepEqual(external, []);
  assert(injectedViewConflict && acceptedViewVersions.length>0,'A stale view must be rejected and then saved with the current server version');
  assert(acceptedViewVersions.every((value,index)=>index===0||value>acceptedViewVersions[index-1]),'Accepted view versions increase strictly');
  await page.screenshot({ path: `${out}/mobile.png` });
  await writeFile(
    `${out}/result.json`,
    JSON.stringify(
      {
        passed: true,
        groups: 20,
        model_calls: 0,
        search_calls: 0,
        writes: writes.map((w) => w.path),
        errors,
      },
      null,
      2,
    ),
  );
  console.log(
    "PASS 20 groups: learning/history/recovery, five-theme source excerpts, stale source separation, read-only map replay, project form/draft/exact submission and one follow-up planning turn, mobile; 0 real model/search",
  );
} catch (error) {
  await page.screenshot({path:`${out}/failure.png`});
  await writeFile(`${out}/failure.json`,JSON.stringify({error:String(error),errors,text:await page.locator("body").innerText(),
    nodes:await page.locator(".react-flow__node").count(),edges:await page.locator(".react-flow__edge").count()},null,2));
  throw error;
} finally {
  await browser.close();
}
