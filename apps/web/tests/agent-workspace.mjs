import { learningAdviceFixture } from "./learning-advice-fixture.mjs";
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";
import { goal, graph, patch, events } from "./candidate-review-fixture.mjs";
// Fully intercepted account UI. No actual models/search/daily database.
const url = process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173/",
  origin = new URL(url).origin;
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
const errors = [],
  external = [],
  writes = [],
  contrast = [],
  passed = [];
const stamp = "2026-10-09T00:00:00Z";
const execution = {
  max_model_calls: 4,
  model_calls: 2,
  steps: [
    {
      stage: "generation",
      attempt: 1,
      status: "failed",
      codes: ["goal_title"],
      reasoning_text: "合成返回第一轮：核对目标与地图范围。",
    },
    { stage: "generation", attempt: 2, status: "passed", codes: [], reasoning_text:"合成返回第二轮：补全范围并检查先修关系。" },
  ],
};
let hasGoal = true,
  blocked = false;
let backgroundPaused=false;
let savedView = {view_version:0,layout:'map',positions:[],viewport:{x:0,y:0,zoom:.65},focused_node_id:null};
let delayView = false, releaseView, conflictView = false;
let activeMapJob = null;
let candidate = {
  ...structuredClone(patch),
  review_summary: {
    patch_id: patch.patch_id,
    status: "pending",
    binding_valid: true,
    authorized_for_publication: false,
    can_review: true,
    checked_at: stamp,
    reviewer_kind: "human",
    reviewer_configured: true,
    checks: { passed: 0, pending: 1, failed: 0 },
  },
};
const make = (id, goalId = goal.goal_id) => ({
  conversation_id: id,
  goal_id: goalId,
  conversation_version: 1,
  title: "合成会话",
  messages: [],
  runs: [],
  updated_at: stamp,
  goal_conversation_id: null,
});
let conversations = [
  {
    ...make("saved-agent"),
    history_before:'synthetic-old-boundary',message_count:202,
    context_compaction:{summarized_messages:180,basis:'extractive',updated_at:stamp},
    messages: [
      {
        message_id: "user-one",
        role: "user",
        content: "**原文**",
        node_id: "foundation",
        context_title: "编程基础",
        created_at: stamp,
        actions: [],
      },
      {
        message_id: "reply-one",
        role: "assistant",
        content: "## 已保存的对话\n\n可以继续学习。",
        node_id: "foundation",
        context_title: "编程基础",
        created_at: stamp,
        execution: {
          max_model_calls: 4,
          model_calls: 2,
          steps: [
            { stage: "planning", attempt: 1, status: "passed", codes: [] },
            { stage: "review", attempt: 2, status: "passed", codes: [] },
          ],
        },
        actions: [
          {
            action_id: "review-card",
            kind: "expand_node",
            status: "awaiting_review",
            title: "地图候选",
            goal_conversation_id: null,
            job_id: "done-job",
            patch_id: patch.patch_id,
            node_id: "foundation",
            instruction: "合成细分",
            data: { execution },
          },
        ],
      },
    ],
  },
];
page.on("pageerror", (e) => errors.push(e.message));
await page.addInitScript(() =>
  localStorage.setItem("skillsmap.ui.data-mode.v1", "account"),
);
await page.route("**/*", async (route) => {
  const request = route.request(),
    parsed = new URL(request.url());
  if (parsed.origin !== origin) {
    external.push(parsed.href);
    return route.abort();
  }
  if (!parsed.pathname.startsWith("/api/v1/")) return route.continue();
  const path = parsed.pathname.slice(7),
    json = (value, status = 200) => route.fulfill({ json: value, status });
  if (request.method() !== "GET") {
    const body = request.postDataJSON();
    writes.push({
      path,
      body,
      key: request.headers()["idempotency-key"],
      csrf: request.headers()["x-csrf-token"],
    });
    if (path.endsWith('/view-state') && request.method() === 'PUT') {
      if (conflictView) {
        conflictView=false;savedView={...savedView,view_version:savedView.view_version+1};
        return json({code:'VERSION_CONFLICT',message:'合成视图冲突',retryable:false,request_id:'fixture-view'},409);
      }
      assert.equal(body.base_view_version,savedView.view_version);
      savedView = {...body.state,view_version:savedView.view_version+1};
      const response = structuredClone(savedView);
      if(delayView){delayView=false;await new Promise(resolve=>{releaseView=resolve;});}
      return json(response);
    }
    if (path === "/agent-conversations") {
      const c = make("new-agent-" + conversations.length, body.goal_id);
      conversations.unshift(c);
      return json(c, 201);
    }
    if (path.endsWith("/messages")) {
      const c = conversations.find((c) => path.includes(c.conversation_id));
      assert(c);
      assert.equal(body.base_conversation_version, c.conversation_version);
      assert.equal(body.background,true);
      if(backgroundPaused){
        c.conversation_version++;
        c.messages.push({message_id:'queued-user',role:'user',content:body.message,node_id:body.node_id,context_title:null,created_at:stamp,actions:[]});
        c.runs.push({run_id:'queued-run',conversation_id:c.conversation_id,status:'running',created_at:stamp,updated_at:stamp,error:null,job_id:null,mode:'offline',model_calls:0,search_calls:0});
        return route.fulfill({status:202,contentType:'application/json',body:JSON.stringify(c)});
      }
      c.conversation_version += 2;
      c.messages.push(
        {
          message_id: "user-" + writes.length,
          role: "user",
          content: body.message,
          node_id: body.node_id,
          context_title: null,
          created_at: stamp,
          actions: [],
        },
        {
          message_id: "reply-" + writes.length,
          role: "assistant",
          content: "合成行动结果",
          node_id: body.node_id,
          context_title: null,
          created_at: stamp,
          actions: [],
        },
      );
      return json(c);
    }
    if (path.endsWith("/stop")) {
      const c = conversations.find((c) =>
          c.runs.some((r) => path.includes(r.run_id)),
        ),
        run = c.runs[0];
      run.status = "cancelled";
      c.conversation_version++;
      return json(run);
    }
    if (path.endsWith("/human-review-package"))
      return json({
        package_id: "synthetic-package",
        status: "ready",
        reason: "合成人工待审",
        claims: [
          {
            claim_id: "claim-one",
            claim_type: "node_title",
            source_refs: [],
            goal_paths: [],
            base_paths: [],
          },
        ],
        materials: [],
        goal: goal.spec,
        base_graph: null,
      });
    if (path.endsWith("/human-review-decisions")) {
      assert.equal(body.decisions[0].decision, "insufficient");
      assert(!Object.hasOwn(body, "reviewer_id"));
      candidate.review_summary = {
        ...candidate.review_summary,
        status: "pending",
        binding_valid: true,
        authorized_for_publication: false,
      };
      return json(candidate.review_summary);
    }
    throw new Error("Unexpected write: " + path);
  }
  if (path === "/auth/session")
    return json({
      user: { user_id: hasGoal ? "synthetic-agent-user" : "synthetic-empty-user", username: "synthetic_agent" },
      csrf_token: "synthetic",
      algorithm_mode: "mock",
    });
  if (path === "/ai/status")
    return json({
      enabled: true,
      text_ready: !blocked,
      vision_ready: !blocked,
      search_ready: !blocked,
      text_model: "deepseek-flash",
      vision_model: "deepseek-flash",
      provider: "deepseek",
      calls_allowed: !blocked,
      search_depth: "basic",
      agent_mode: blocked ? "unavailable" : "model",
    });
  if (path === "/goals") return json(hasGoal ? [goal] : []);
  if (path === "/learner-events")
    return json({ items: hasGoal ? events : [], next_cursor: null });
  if (path === "/agent-conversations/catalog") return json(conversations.map(c => ({
    conversation_id:c.conversation_id,goal_id:c.goal_id,conversation_version:c.conversation_version,
    title:c.title,updated_at:c.updated_at,archived:false,message_count:c.messages.length,
    preview:c.messages.at(-1)?.content ?? "",running:c.runs.some(r => r.status === "running"),
  })));
  if (path === "/agent-conversations")
    return json(
      conversations.filter((c) =>
        parsed.searchParams.has("unbound")
          ? c.goal_id === null
          : c.goal_id === parsed.searchParams.get("goal_id"),
      ),
    );
  if (path.startsWith('/agent-runs/') && path.endsWith('/events')) {
    const run=conversations.flatMap(c=>c.runs).find(r=>path.includes(r.run_id));
    assert(run);return route.fulfill({status:200,contentType:'text/event-stream',body:`id: synthetic\nevent: progress\ndata: ${JSON.stringify(run)}\n\n`});
  }
  if (path.startsWith('/agent-conversations/') && path.endsWith('/messages'))return json({items:[{message_id:'old-user',role:'user',content:'合成旧原话：零基础，不要机器学习',node_id:null,context_title:null,created_at:stamp,actions:[]}],next_cursor:null,total:202});
  if (path.startsWith("/agent-conversations/"))
    return json(conversations.find((c) => path.endsWith(c.conversation_id)));
  if (path.endsWith("/graph")) return json(graph);
  if (path.endsWith("/patch-proposals")) return json([]);
  if (path.startsWith("/patches/")) return json(candidate);
  if (path.endsWith('/jobs')) return json(activeMapJob ? [activeMapJob] : []);
  if (path.startsWith('/jobs/')) return json(activeMapJob);
  if (
    path.endsWith("/graph-versions") ||
    path === "/rule-practices"
  )
    return json([]);
  if (path.endsWith("/learning-workspace"))
    return json({
      goal_id: goal.goal_id,
      goal_version: 2,
      graph_version: 1,
      history_cutoff: stamp,
      event_count: events.length,
      ledger: {
        current_graph_targets: [
          {
            node_id: "foundation",
            evidence_status: "self_reported",
            event_refs: ["event-one"],
          },
        ],
      },
      plan: {
        actions: [{ target_node_id: "foundation", kind: "learn" }],
        selected_action: { target_node_id: "foundation", kind: "learn" },
      },
      resources: [],
      node_titles: { foundation: "编程基础" },
      unmapped_events: [],
      warnings: [],
    });
  if (path.endsWith("/view-state"))
    return json(savedView);
  if (path.endsWith("/learning-advice")) return json(learningAdviceFixture(goal, goal.graph_version ? graph : null));
  throw new Error("Unexpected read: " + path);
});
const button = (name) => page.getByRole("button", { name, exact: true }),
  input = () => page.getByRole("textbox", { name: "向 AI 提问" }),
  pass = (label) => {
    passed.push(label);
    console.log("PASS " + label);
  };
const out = process.env.SKILLSMAP_TEST_ARTIFACT_DIR || "../../artifacts/reports/agent-workspace-20261009";
const openAgent = async () => {
  if (!await page.locator('.agent-pane').isVisible()) await button('与 AI 一起规划').first().click();
};
await mkdir(out, { recursive: true });
try {
  await page.goto(url);
  await page.locator('.app[data-storage="account"]').waitFor();
  assert.equal(await page.locator('.agent-pane').count(), 0);
  assert.equal(await page.locator('.account-bar,.account-status-stack,.job-status').count(), 0);
  assert.equal(await page.locator('.account-empty .job-outcome').count(), 0);
  assert.equal(await button('刷新账号').count(), 0);
  assert.equal(await page.title(), '学有所“程” · Zhituvia');
  await openAgent();
  await page.getByRole("heading", { name: "已保存的对话" }).waitFor();
  assert.equal(await page.locator(".chat-bubble.user strong").count(), 0);
  assert.equal(await page.getByText('等待本轮回复 · 思考内容会在返回后显示').count(),0);
  for (const style of await page.locator('.chat-bubble.assistant').evaluateAll(items=>items.map(el=>({background:getComputedStyle(el).backgroundColor,border:getComputedStyle(el).borderTopWidth})))) {
    assert.equal(style.background,'rgba(0, 0, 0, 0)');assert.equal(style.border,'0px');
  }
  assert.equal(writes.length, 0);
  pass("登录刷新恢复会话与Markdown，用户原文不改写，读取不触发工具");
  const fitted = () => page.waitForFunction(() => {
    const box=document.querySelector('.map-region > .react-flow').getBoundingClientRect();
    return [...document.querySelectorAll('.react-flow__node')].every(n=>{
      const r=n.getBoundingClientRect();return r.left>=box.left-2&&r.right<=box.right+2&&r.top>=box.top-2&&r.bottom<=box.bottom+2;
    });
  });
  await fitted();
  const splitter=page.getByRole('separator',{name:'调整 AI 对话宽度'});
  await splitter.focus();await splitter.press('ArrowRight');await splitter.press('ArrowRight');await fitted();
  const bounds=await page.locator('.map-region > .react-flow').boundingBox();
  const pane=await page.locator('.agent-pane').boundingBox();assert(bounds.x+bounds.width<=pane.x);
  assert.equal(writes.length,0);
  pass('无已保存视图时初始地图与分屏缩放适配，节点未藏在对话后且不写业务数据');
  for (const theme of ["game", "water", "galaxy", "cosmos", "lumen"]) {
    await page
      .getByRole("combobox", { name: "界面主题", exact: true })
      .selectOption(theme);
    await page.waitForFunction(
      () => !document.documentElement.dataset.themeSwitching,
    );
    const trace = page.locator(".chat-bubble.assistant > .agent-execution").first();
    assert.equal(await page.locator('.agent-action-card .agent-execution').count(),0);
    await trace.locator(":scope > summary").click();
    await trace.getByText(/构建学习地图/).first().waitFor();
    assert.equal(await trace.getByText("目标标题", { exact: true }).count(), 0);
    assert.equal(await trace.locator(":scope > summary").innerText(), "工作过程");
    for (const round of await trace.locator('.agent-round-reasoning').all()) {
      if (await round.getAttribute('open') === null) await round.locator(':scope > summary').click();
    }
    assert.equal(await trace.getByText('合成返回第一轮：核对目标与地图范围。',{exact:true}).count(),1);
    assert.equal(await trace.getByText('合成返回第二轮：补全范围并检查先修关系。',{exact:true}).count(),1);
    const ratios = await trace.evaluate((box) => {
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = 1;
      const ctx = canvas.getContext("2d");
      const rgba = (color) => {
        ctx.clearRect(0, 0, 1, 1);
        ctx.fillStyle = color;
        ctx.fillRect(0, 0, 1, 1);
        return [...ctx.getImageData(0, 0, 1, 1).data];
      };
      const mix = (over, under, opacity = 1) =>
        over
          .slice(0, 3)
          .map(
            (v, i) =>
              ((v * over[3]) / 255) * opacity +
              under[i] * (1 - (over[3] / 255) * opacity),
          );
      const light = (rgb) =>
        rgb
          .map((v) => v / 255)
          .map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
          .reduce((s, v, i) => s + v * [0.2126, 0.7152, 0.0722][i], 0);
      let bg = rgba(
        getComputedStyle(document.documentElement).getPropertyValue("--bg"),
      ).slice(0, 3);
      const parents = [];
      for (let p = box; p; p = p.parentElement) parents.unshift(p);
      for (const p of parents)
        bg = mix(rgba(getComputedStyle(p).backgroundColor), bg);
      return [...box.querySelectorAll("small,li>span,.agent-round-reasoning p")]
        .filter((e) => e.getClientRects().length)
        .map((e) => {
          const style = getComputedStyle(e),
            fg = light(mix(rgba(style.color), bg, Number(style.opacity))),
            back = light(bg);
          return {
            text: e.textContent,
            ratio: (Math.max(fg, back) + 0.05) / (Math.min(fg, back) + 0.05),
          };
        });
    });
    for (const sample of ratios)
      assert(
        sample.ratio >= 4.5,
        `${theme}: ${sample.text} contrast ${sample.ratio}`,
      );
    contrast.push({ theme, samples: ratios });
    await page.screenshot({ path: `${out}/execution-${theme}.png` });
    await trace.locator(":scope > summary").click();
    assert(await page.locator(".agent-action-card").isVisible());
    await page.screenshot({ path: `${out}/${theme}.png` });
  }
  pass("五主题会话历史和待审卡保持布局与主题变量");
  assert.equal(await page.getByRole('button',{name:/^保存视图/}).count(),0);
  const viewWrites=()=>writes.filter(w=>w.path.endsWith('/view-state'));
  const firstFocus=savedView.focused_node_id==='foundation'?'goal-node':'foundation';
  const finalFocus=firstFocus==='foundation'?'goal-node':'foundation';
  delayView=true;
  await button(firstFocus==='foundation'?'查看节点 编程基础':'查看节点 合成编程目标').click();
  await page.waitForFunction(()=>document.querySelector('.skill-node.active'));
  for(let i=0;i<80&&!releaseView;i++)await page.waitForTimeout(50);
  assert(releaseView,'Automatic save did not begin');
  const pendingWrites=viewWrites().length;
  await button(finalFocus==='goal-node'?'查看节点 合成编程目标':'查看节点 编程基础').click();
  await page.waitForTimeout(800);
  assert.equal(viewWrites().length,pendingWrites,'Parallel viewport writes');
  releaseView();
  for(let i=0;i<50&&savedView.focused_node_id!==finalFocus;i++)await page.waitForTimeout(50);
  assert.equal(savedView.focused_node_id,finalFocus);
  await page.waitForTimeout(850);
  const idleCount=viewWrites().length;
  await page.waitForTimeout(850);assert.equal(viewWrites().length,idleCount);
  conflictView=true;
  await button('层级结构').click();
  for(let i=0;i<50&&savedView.layout!=='tree';i++)await page.waitForTimeout(50);
  assert.equal(savedView.layout,'tree');
  assert.equal(viewWrites().length,idleCount+2,'Conflict must have one bounded rebase');
  const persisted=structuredClone(savedView);
  await page.reload();await openAgent();await page.getByRole('heading',{name:'已保存的对话'}).waitFor();
  await page.waitForTimeout(1000);
  assert.deepEqual(savedView,persisted,'Reload must not overwrite a saved view');
  pass('自动视图串行保存最新选择，空闲不重复写入，版本冲突自动恢复且刷新不产生新版本');
  await button('关闭 AI 对话').click();
  assert.equal(await page.getByRole('button',{name:'调整节点布局',exact:true}).count(),0,'Hierarchy must be fixed');
  await button('探索地图').click();
  for(let i=0;i<50&&savedView.layout!=='map';i++)await page.waitForTimeout(50);
  await button('调整节点布局').click();
  const draggedNode = page.locator('.react-flow__node[data-id="foundation"]');
  const beforeDrag = await draggedNode.boundingBox();
  await page.mouse.move(beforeDrag.x + beforeDrag.width/2, beforeDrag.y + beforeDrag.height/2);
  await page.mouse.down();
  await page.mouse.move(beforeDrag.x + beforeDrag.width/2 + 55, beforeDrag.y + beforeDrag.height/2 + 35, {steps:12});
  await page.mouse.up();
  const afterDrag = await draggedNode.boundingBox();
  assert(afterDrag.x > beforeDrag.x + 45 && afterDrag.y > beforeDrag.y + 25, 'Pointer dragging did not move the node');
  await button('完成布局调整').click();
  for(let i=0;i<50&&!savedView.positions.some(p=>p.node_id==='foundation');i++) await page.waitForTimeout(50);
  assert(savedView.positions.some(p=>p.node_id==='foundation'));
  const dragPersisted = structuredClone(savedView);
  await page.reload();await draggedNode.waitFor();await page.waitForTimeout(900);
  assert.deepEqual(savedView,dragPersisted);
  const restoredDrag=await draggedNode.boundingBox();
  assert(Math.abs(restoredDrag.x-afterDrag.x)<3 && Math.abs(restoredDrag.y-afterDrag.y)<3, 'Dragged layout did not restore');
  await button('层级结构').click();
  for(let i=0;i<50&&savedView.layout!=='tree';i++)await page.waitForTimeout(50);
  assert.equal(savedView.layout,'tree');assert.deepEqual(savedView.positions,[],'Manual map coordinates must not affect fixed hierarchy');
  assert.equal(await page.getByRole('button',{name:'调整节点布局',exact:true}).count(),0);
  await button('探索地图').click();
  for(let i=0;i<50&&savedView.layout!=='map';i++) await page.waitForTimeout(50);
  assert.deepEqual(savedView.positions,dragPersisted.positions,'Switching back lost manual map coordinates');
  await openAgent();
  pass('探索地图可拖动、自动保存/恢复；层级固定且两种布局的坐标互不污染');
  await page
    .locator(".agent-action-card")
    .getByRole("button", { name: "查看", exact: true })
    .click();
  const dialog = page.getByRole("dialog", {
    name: "审阅账号候选",
    exact: true,
  });
  await dialog.waitFor();
  await dialog.getByRole("tab", { name: "来源与复核", exact: true }).click();
  await dialog.getByRole("button", { name: "获取人工待审包" }).click();
  await dialog.getByLabel("复核决定 claim-one").selectOption("insufficient");
  await dialog.getByLabel("复核理由 claim-one").fill("合成正文不足");
  await dialog.getByRole("button", { name: "提交复核决定" }).click();
  await dialog.getByText("复核待补充 · 地图仍待接受").waitFor();
  assert(
    await dialog
      .getByRole("button", { name: "接受变更", exact: true })
      .isDisabled(),
  );
  await dialog.getByRole("button", { name: "关闭弹窗", exact: true }).click();
  pass("对话卡打开实际候选，人工决定无默认通过，绑定有效不授权发布");
  await button("新会话").click();
  await input().fill("解释学习方法");
  await button("发送问题").click();
  await page.getByText("合成行动结果", { exact: true }).waitFor();
  const sent = writes.find((w) => w.path.endsWith("/messages"));
  assert.equal(sent.body.use_search, true);
  assert(sent.key && sent.csrf);
  await page.reload();
  await openAgent();
  await page.getByText("合成行动结果", { exact: true }).waitFor();
  await page.getByLabel("对话选项", {exact:true}).click();
  await button("管理对话").click();
  await page.locator(".conversation-entry").filter({hasText:"已保存的对话"}).getByRole("button", {name:"合成会话",exact:true}).click();
  await page.getByRole("heading", { name: "已保存的对话" }).waitFor();
  pass("新会话独立保存，从对话管理可切回原线程，发送带版本/幂等/CSRF及默认搜索可用");
  const restored = conversations.find(c => c.conversation_id === "saved-agent");
  restored.runs = [
    {
      run_id: "recovered-run",
      conversation_id: restored.conversation_id,
      status: "running",
      created_at: stamp,
      updated_at: stamp,
      error: null,
      job_id: null,
      mode: "offline",
      model_calls: 0,
      search_calls: 0,
    },
  ];
  await page.reload();
  await openAgent();
  await button("停止").waitFor();
  await button("停止").click();
  await page.waitForFunction(
    () => !document.querySelector('button[aria-label="停止"]'),
  );
  assert.equal(restored.runs[0].status, "cancelled");
  pass("恢复到处理中会话时可主动停止，不重复发起推理");
  await button('查看更早的对话').click();
  await page.getByText('合成旧原话：零基础，不要机器学习',{exact:true}).waitFor();
  assert.equal(await button('查看更早的对话').count(),0);
  await page.getByText('上下文已整理，原始对话已保留',{exact:true}).waitFor();
  pass('原始历史按需加载，压缩状态可见且不重复消息');
  backgroundPaused=true;
  const acceptedBackground=page.waitForResponse(response => response.request().method()==='POST' &&
    response.url().endsWith('/messages') && response.status()===202);
  await input().fill('合成持久后台');await button('发送问题').click();
  await button('停止').waitFor();assert.equal(await input().inputValue(),'');
  // The Stop control appears before the intercepted POST is accepted. Await
  // the actual queued fixture, so a reload cannot race request creation.
  await acceptedBackground;
  const queued=conversations.find(c=>c.runs.some(r=>r.run_id==='queued-run'));
  assert.ok(queued, 'The accepted background run must exist before reload');
  const beforeReloadMessages=writes.filter(w=>w.path.endsWith('/messages')).length;
  await button('关闭 AI 对话').click();await page.reload();await openAgent();
  await page.getByText('合成持久后台',{exact:true}).waitFor();await button('停止').waitFor();
  queued.runs.find(r=>r.run_id==='queued-run').status='completed';queued.conversation_version++;
  queued.messages.push({message_id:'queued-answer',role:'assistant',content:'合成后台完成',node_id:null,context_title:null,created_at:stamp,actions:[]});
  await page.getByText('合成后台完成',{exact:true}).waitFor();
  assert.equal(writes.filter(w=>w.path.endsWith('/messages')).length,beforeReloadMessages);
  backgroundPaused=false;
  pass('202接收后刷新仍恢复后台任务，完成只读取结果、不重复发消息');
  activeMapJob = {job_id:'ux-running-job',goal_id:goal.goal_id,status:'running',automatic:true,execution,result_patch_id:null,error:null,warnings:[]};
  restored.messages[1].actions = [{...restored.messages[1].actions[0],job_id:activeMapJob.job_id,patch_id:null,status:'queued',data:{automatic:true,execution,job_status:'running'}}];
  await page.reload();
  await page.getByRole('button',{name:'查看地图更新进度',exact:true}).waitFor();
  const indicator=await page.getByRole('button',{name:'查看地图更新进度',exact:true}).boundingBox();
  const mapBounds=await page.locator('.map-region').boundingBox();
  assert(indicator.x > mapBounds.x + mapBounds.width/2 && indicator.y > mapBounds.y + mapBounds.height/2);
  assert.equal(await page.locator('.job-status,.account-status-stack').count(),0);
  await page.getByRole('button',{name:'查看地图更新进度',exact:true}).click();
  assert.equal(await page.locator('.agent-execution').count(),1,'Parent, child and active job must share one trace');
  assert.equal(await page.getByText('合成返回第一轮：核对目标与地图范围。',{exact:true}).count(),1);
  await input().fill('地图生成期间继续提问');
  assert(await button('发送问题').isEnabled(),'A running map must not block the composer');
  await button('停止建图').waitFor();
  await input().fill('');
  activeMapJob = {...activeMapJob,status:'failed',error:{code:'INVALID_GRAPH',message:'模型候选检查失败 DEVELOPER_ONLY',retryable:true}};
  restored.messages[1].actions[0].status='failed';
  restored.messages[1].actions[0].data={automatic:true,execution,job_error:activeMapJob.error};
  await page.waitForTimeout(1200);await button('关闭 AI 对话').click();
  await openAgent();
  await page.getByText('地图更新尚未完成，现有节点已保留。稍后可以继续。',{exact:true}).waitFor();
  assert(!/INVALID_GRAPH|DEVELOPER_ONLY/.test(await page.locator('body').innerText()));
  assert.equal(await page.locator('.account-empty .job-outcome,.account-status-stack').count(),0);
  await button('关闭 AI 对话').click();
  const showDetails = page.getByRole('button', {name:/^显示(?:全部)?知识点$/});
  if(await showDetails.isVisible()) await showDetails.click();
  await page.waitForFunction(n=>document.querySelectorAll('.react-flow__node').length===n,graph.nodes.length);
  await page.reload();assert.equal(await page.locator('.agent-pane').count(),0);
  assert.equal(await page.locator('.account-empty .job-outcome,.account-status-stack').count(),0);
  restored.messages[1].actions[0].data.job_error={message:'供应商 content_filter 拒绝'};
  await openAgent();
  await page.getByText('这部分内容暂时无法处理，请去掉个人隐私或敏感信息后再试。',{exact:true}).waitFor();
  await button('关闭 AI 对话').click();
  pass('后台更新提示位于地图边缘，父子任务只显示一份真实过程，失败留在对话且刷新无残留遮挡');
  activeMapJob=null;
  await page.locator('.atlas-add').click();
  await input().waitFor();
  assert.equal(await page.locator('.react-flow__node').count(),0,'Old map remained in the new domain');
  assert.equal(await page.locator('.chat-bubble').count(),0,'Old conversation remained in the new domain');
  const newDomainWrites=writes.length;
  await page.reload();await openAgent();
  assert.equal(await page.locator('.react-flow__node').count(),0);
  assert.equal(await page.locator('.chat-bubble').count(),0);
  assert.equal(writes.length,newDomainWrites,'Creating a fresh context must not write business records');
  await input().fill('我想学习摄影');await button('发送问题').click();
  await page.getByText('合成行动结果',{exact:true}).waitFor();
  assert.equal(writes.filter(w=>w.path==='/agent-conversations').at(-1).body.goal_id,null);
  assert.equal(writes.filter(w=>w.path.endsWith('/messages')).at(-1).body.node_id,null);
  await button('关闭 AI 对话').click();
  await page.getByRole('button',{name:/^合成编程目标 编程 ·/}).click();
  await page.locator('.react-flow__node').first().waitFor();
  if(await showDetails.isVisible()) await showDetails.click();
  assert.equal(await page.locator('.react-flow__node').count(),graph.nodes.length);
  graph.sources=[];for(const n of graph.nodes)n.evidence_refs=[];
  await page.reload();await button('查看节点 编程基础').click();
  const resourceMessageCount=writes.filter(w=>w.path.endsWith('/messages')).length;
  await page.getByRole('button',{name:'帮我找学习资料'}).click();
  for(let i=0;i<50&&writes.filter(w=>w.path.endsWith('/messages')).length===resourceMessageCount;i++)await page.waitForTimeout(50);
  assert.equal(writes.filter(w=>w.path.endsWith('/messages')).length,resourceMessageCount+1);
  assert(writes.filter(w=>w.path.endsWith('/messages')).at(-1).body.message.includes('具体章节'));
  await page.getByText('合成行动结果',{exact:true}).last().waitFor();
  pass('探索新领域立即清空当前地图和对话，刷新保持空白；旧图可再打开，资料按钮直接发送请求');
  hasGoal = false;
  conversations = [];
  await page.reload();
  await openAgent();
  await page.getByText("今天想学什么？", { exact: true }).waitFor();
  await input().fill("我想学习摄影");
  await button("发送问题").click();
  await page.getByText("合成行动结果", { exact: true }).waitFor();
  const latest = writes.filter((w) => w.path === "/agent-conversations").at(-1);
  assert.equal(latest.body.goal_id, null);
  assert.equal(
    writes.filter((w) => w.path.endsWith("/messages")).at(-1).body.node_id,
    null,
  );
  pass("空账号使用未绑定会话，占位目标/节点不外传");
  const writesBeforeMobile = writes.length;
  await page.setViewportSize({ width: 390, height: 844 });
  for (const theme of ["game", "water", "galaxy", "cosmos", "lumen"]) {
    await page
      .getByRole("combobox", { name: "界面主题", exact: true })
      .selectOption(theme);
    await page.waitForFunction(
      () => !document.documentElement.dataset.themeSwitching,
    );
    if (await page.locator(".agent-pane").isVisible())
      await button("关闭 AI 对话").click();
    await button("与 AI 一起规划").first().click();
    await input().waitFor();
    const box = await input().boundingBox();
    assert(box && box.x >= 0 && box.x + box.width <= 391);
    const mapBox = await page
      .locator(".map-region > .react-flow")
      .boundingBox();
    assert(mapBox && mapBox.width > 0 && mapBox.height > 0);
  }
  assert.equal(writes.length, writesBeforeMobile);
  await page.setViewportSize({ width: 1600, height: 1000 });
  pass("五主题手机空账号关闭后可重新打开Agent，输入框不溢出且不隐式调用");
  blocked = true;
  await page.reload();
  await openAgent();
  await input().fill("不得调用DeepSeek");
  await page
    .getByText("对话服务暂不可用。", { exact: true })
    .waitFor();
  assert(await button("发送问题").isDisabled());
  await button('关闭提示').click();
  assert.equal(await page.locator('.assistant-error').count(),0);
  assert(await button('发送问题').isDisabled(),'Closing a hint must not bypass provider authorization');
  pass("DeepSeek授权关闭时禁用发送，不偷跑收费或搜索请求");
  assert.deepEqual(errors, []);
  assert.deepEqual(external, []);
  assert(
    !writes.some(
      (w) =>
        w.path.includes("/accept") ||
        w.path === "/learner-events" ||
        w.path === "/ai/chat",
    ),
  );
  pass("无浏览器异常/外部请求/隐式发布与学习事件写入");
  await writeFile(
    `${out}/report.json`,
    JSON.stringify(
      {
        synthetic: true,
        real_model_calls: 0,
        real_search_calls: 0,
        passed,
        errors,
        external,
        contrast,
        writes: writes.map(({ path }) => path),
      },
      null,
      2,
    ),
  );
} catch(error) {
  await page.screenshot({path:`${out}/ux-failure.png`});
  await writeFile(`${out}/ux-failure.json`,JSON.stringify({synthetic:true,passed,errors,writes,savedView,
    geometry:await page.evaluate(()=>({flow:document.querySelector('.react-flow')?.getBoundingClientRect().toJSON(),
      viewport:document.querySelector('.react-flow__viewport')?.getAttribute('style'),
      nodes:[...document.querySelectorAll('.react-flow__node')].map(n=>({id:n.dataset.id,rect:n.getBoundingClientRect().toJSON(),style:n.getAttribute('style')}))})),
    message:String(error)},null,2));
  throw error;
} finally {
  await browser.close();
}
