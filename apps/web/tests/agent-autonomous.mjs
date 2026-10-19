import { learningAdviceFixture } from "./learning-advice-fixture.mjs";
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { mkdir, writeFile, readFile } from "node:fs/promises";
import {
  goal as baseGoal,
  graph,
  patch as basePatch,
} from "./candidate-review-fixture.mjs";
// Every API request is intercepted. Never reaches the user's live backend.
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
  reducedMotion: process.env.SKILLSMAP_TEST_MOTION==='true' ? "no-preference" : "reduce",
});
page.setDefaultTimeout(12000);
const out = process.env.SKILLSMAP_TEST_ARTIFACT_DIR || "../../artifacts/reports/agent-chat-polish-20261013/browser";
const reply = JSON.parse(
  await readFile(
    "../../packages/contracts/examples/ai-chat-native-search.json",
    "utf8",
  ),
);
reply.warnings = ["DEVELOPER_ONLY_FIXTURE: provider implementation details"];
const execution = {
  max_model_calls: 4,
  model_calls: 2,
  steps: [
    { stage: "planning", attempt: 1, status: "passed", codes: [] },
    { stage: "review", attempt: 2, status: "passed", codes: [] },
  ],
};
await mkdir(out, { recursive: true });
const stamp = "2026-10-09T00:00:00Z",
  writes = [],
  errors = [],
  external = [];
const goal = {
  ...structuredClone(baseGoal),
  goal_version: 2,
  graph_version: 0,
};
const candidate = {
  ...structuredClone(basePatch),
  goal_id: goal.goal_id,
  base_goal_version: 2,
  base_graph_version: 0,
  status: "proposed",
  operations: [
    ...graph.nodes.map((value) => ({ op: "add_node", value })),
    ...graph.edges.map((value) => ({ op: "add_edge", value })),
  ],
  validation: {
    ...basePatch.validation,
    structural: "passed",
    semantic: "pending",
  },
};
let ready = false,
  conversation = null,
  turn = 0;
let projectionReadyAt=0,projectedVersion=null,projectionReads=0,failedSyncs=0;
const expectedSyncFailures=Number(process.env.SKILLSMAP_TEST_SYNC_FAILURES ?? 1);
let savedView={view_version:0,layout:'map',positions:[],viewport:{x:0,y:0,zoom:.65},focused_node_id:null};
const job = {
  job_id: "auto-job",
  goal_id: goal.goal_id,
  status: "succeeded",
  result_patch_id: candidate.patch_id,
  error: null,
  warnings: [],
  automatic: true,
  automatic_publication: "pending",
};
await page.addInitScript(() =>
  localStorage.setItem("skillsmap.ui.data-mode.v1", "account"),
);
page.on("pageerror", (e) => errors.push(e.message));
await page.route("**/*", async (route) => {
  const req = route.request(),
    parsed = new URL(req.url());
  if (parsed.origin !== origin) {
    external.push(parsed.href);
    return route.abort();
  }
  if (!parsed.pathname.startsWith("/api/v1")) return route.continue();
  const path = parsed.pathname.slice(7),
    body = req.method() === "GET" ? null : req.postDataJSON();
  const json = (value) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(value),
    });
  if (body) {
    if(path.endsWith('/view-state') && req.method()==='PUT') {
      assert.equal(body.base_view_version,savedView.view_version);
      savedView={...body.state,view_version:savedView.view_version+1};return json(savedView);
    }
    writes.push({ path, body });
    if (path === "/agent-conversations") {
      assert.equal(body.autonomous, true);
      conversation = {
        conversation_id: "auto-thread",
        conversation_version: 1,
        goal_id: null,
        goal_conversation_id: "auto-draft",
        autonomous: true,
        title: "新学习目标",
        updated_at: stamp,
        messages: [],
        runs: [],
      };
      return json(conversation);
    }
    if (path.endsWith("/messages")) {
      assert.equal(body.autonomous, true);
      assert.equal(
        body.base_conversation_version,
        conversation.conversation_version,
      );
      turn++;
      conversation.conversation_version += 2;
      if (turn === 2) {
        ready = true;
        conversation.goal_id = goal.goal_id;
        conversation.title = goal.spec.title;
        projectionReadyAt=Date.now()+2200;job.status='running';
      }
      const action = {
        action_id: "auto-action-" + turn,
        kind: "goal_draft",
        status: turn===2 ? "queued" : "completed",
        title: turn === 1 ? "学习目标" : "学习地图",
        goal_conversation_id: "auto-draft",
        job_id: turn === 1 ? null : "auto-job",
        patch_id: null,
        node_id: null,
        instruction: body.message,
        data: {
          automatic: true,
          needs_input: turn === 1,
          verification_pending: turn === 2,
        },
      };
      conversation.messages.push(
        {
          message_id: "u" + turn,
          role: "user",
          content: body.message,
          node_id: null,
          context_title: null,
          created_at: stamp,
          actions: [],
        },
        {
          message_id: "a" + turn,
          role: "assistant",
          content:
            turn === 1
              ? "你已经学过哪些相关内容？"
              : "目标已整理好，地图已展开。",
          node_id: null,
          context_title: null,
          created_at: stamp,
          actions: [action],
          execution,
          result: reply,
        },
      );
      return json(conversation);
    }
    throw new Error("Unexpected mutation: " + path);
  }
  if (path === "/auth/session")
    return json({
      user: { user_id: "auto-user", username: "synthetic_auto" },
      csrf_token: "synthetic",
      algorithm_mode: "mock",
    });
  if (path === "/ai/status")
    return json({
      enabled: false,
      text_ready: false,
      vision_ready: false,
      search_ready: false,
      text_model: "deepseek-flash",
      vision_model: "deepseek-flash",
      search_depth: "native",
      agent_mode: "offline",
    });
  if (path === "/goals") return json(ready ? [goal] : []);
  if (path === "/learner-events") return json({ items: [], next_cursor: null });
  if (path.endsWith("/learning-workspace")) return json({
    goal_id:goal.goal_id,goal_version:goal.goal_version,graph_version:0,
    history_cutoff:stamp,event_count:0,ledger:{},plan:{},resources:[],node_titles:{},
    unmapped_events:[],warnings:[],agent_plan:null,agent_plan_stale:false,agent_practices:[],working_patch_id:candidate.patch_id,
  });
  if (path === "/agent-conversations")
    return json(
      conversation &&
        (parsed.searchParams.has("unbound")
          ? !conversation.goal_id
          : parsed.searchParams.get("goal_id") === conversation.goal_id)
        ? [conversation]
        : [],
    );
  if (path.startsWith("/agent-conversations/")) {
    if(turn===2 && Date.now()>=projectionReadyAt) {
      const action=conversation.messages.flatMap(m=>m.actions).find(a=>a.action_id==='auto-action-2');
      if(action) {
        if(!action.patch_id)projectedVersion=conversation.conversation_version;
        action.status='completed';action.patch_id=candidate.patch_id;job.status='succeeded';projectionReads++;
      }
    }
    return json(conversation);
  }
  if (path.endsWith("/patch-proposals")) {
    if(job.status==='succeeded' && projectionReads>0 && failedSyncs<expectedSyncFailures) {
      failedSyncs++;return route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({code:'SERVICE_UNAVAILABLE',message:'Synthetic read failure',retryable:true})});
    }
    return json(job.status==='succeeded' ? [candidate] : []);
  }
  if (path.endsWith("/jobs")) return json(job.status==='succeeded' ? [job] : []);
  if (path.endsWith("/graph-versions") || path === "/rule-practices")
    return json([]);
  if (path.endsWith("/view-state"))
    return json(savedView);
  if (path.startsWith("/patches/")) return json(candidate);
  if (path.endsWith("/learning-advice")) return json(learningAdviceFixture(goal, goal.graph_version ? graph : null));
  throw new Error("Unexpected read: " + path);
});
const input = () => page.getByPlaceholder("告诉我你的目标，或继续问一个问题…");
try {
  await page.goto(url);
  await page
    .getByRole("button", { name: "创建学习目标", exact: true })
    .first()
    .click();
  await input().fill("我想学摄影");
  await page.getByRole("button", { name: "发送问题", exact: true }).click();
  await page.getByText("你已经学过哪些相关内容？", { exact: true }).waitFor();
  assert.equal(await page.getByRole("dialog").count(), 0);
  assert.equal(await page.locator(".agent-action-card").count(), 0);
  assert.equal(
    await page
      .locator(".agent-action-card")
      .getByRole("button", { name: "查看", exact: true })
      .count(),
    0,
  );
  assert.equal(await page.locator(".chat-bubble > span").count(), 0);
  assert.equal(
    await page.getByText("DEVELOPER_ONLY_FIXTURE", { exact: false }).count(),
    0,
  );
  assert.equal(
    await page.locator(".agent-header > div:last-child > button").count(),
    2,
  );
  assert.equal(
    await page
      .locator(".agent-pane")
      .getByRole("button", { name: "恢复对话", exact: true })
      .isVisible(),
    false,
  );
  await page.getByLabel("对话选项", { exact: true }).click();
  assert.equal(
    await page.getByRole("button", { name: "管理对话", exact: true }).isVisible(),
    true,
  );
  await page.keyboard.press("Escape");
  assert.equal(
    await page.locator(".agent-header-menu").getAttribute("open"),
    null,
  );
  const sources = page.locator(".assistant-sources").first();
  assert.equal(await sources.getAttribute("open"), null);
  assert.equal(await sources.getByRole("link").isVisible(), false);
  await sources.locator("summary").click();
  assert.equal(
    await sources.getByRole("link").getAttribute("href"),
    "https://example.com/reference",
  );
  await sources.locator("summary").click();
  await page.screenshot({ path: out + "/01-dialogue.png" });
  await input().fill("完全零基础，想能自己拍出三张照片");
  await page.getByRole("button", { name: "发送问题", exact: true }).click();
  await page.getByText("目标已整理好，地图已展开。", { exact: true }).waitFor();
  await page.getByRole('button',{name:'关闭 AI 对话',exact:true}).click();
  if(process.env.SKILLSMAP_TEST_SYNC_OFFLINE==='true') {
    await page.context().setOffline(true);await page.waitForTimeout(2500);
    await page.context().setOffline(false);
  }
  await page.locator(".react-flow__node").first().waitFor({timeout:30000});
  await page.waitForFunction(()=>document.querySelectorAll('.react-flow__edge-path').length>0);
  assert.equal(turn,2,'Map appears without another message');
  assert(projectionReads>0,'The delayed projection was actually read');
  assert.equal(conversation.conversation_version,projectedVersion,'Job completion did not increment the conversation version');
  assert.equal(failedSyncs,expectedSyncFailures,'Failed workspace reads were retried without model calls');
  assert.equal(await page.locator('.agent-pane').count(),0,'Map synchronizes while chat is hidden');
  if(process.env.SKILLSMAP_TEST_MOTION==='true') {
    await page.locator('.node-arriving .skill-button').first().waitFor();
    assert.equal(await page.locator('.node-arriving .skill-button').first().evaluate(el=>getComputedStyle(el).animationName),'branch-arrive');
    assert.equal(await page.locator('.edge-arriving').first().evaluate(el=>getComputedStyle(el).animationName),'map-link-arrive');
  }
  await page.locator('.game-header-actions').getByRole('button',{name:'与 AI 一起规划',exact:true}).click();
  assert.equal(await page.getByRole("dialog").count(), 0);
  assert.equal(
    await page.getByRole("button", { name: "审阅候选", exact: true }).count(),
    0,
  );
  assert.equal(await page.getByText("我想学摄影", { exact: true }).count(), 1);
  assert.equal(
    await page
      .getByText("完全零基础，想能自己拍出三张照片", { exact: true })
      .count(),
    1,
  );
  assert.equal(
    await page
      .locator(".agent-action-card")
      .getByText("地图已更新", { exact: true })
      .count(),
    1,
  );
  const changes = page.locator(".agent-round-changes");
  assert.equal(await changes.getAttribute("open"), null);
  await changes.locator("summary").click();
  await changes
    .getByText(new RegExp(`新增 ${graph.nodes.length} 个节点`))
    .waitFor();
  assert.equal(await changes.getByRole("button").count(), 0);
  await page.screenshot({ path: out + "/02-draft-map.png" });
  const colors = [];
  for (const theme of ["game", "water", "galaxy", "cosmos", "lumen"]) {
    await page.getByLabel("界面主题").selectOption(theme);
    await page
      .locator(".theme-transition-overlay")
      .waitFor({ state: "hidden" });
    assert.equal(
      await page
        .getByText("目标已整理好，地图已展开。", { exact: true })
        .count(),
      1,
    );
    const sample = await page.evaluate(() => {
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = 1;
      const ctx = canvas.getContext("2d");
      const rgba = (v) => {
        ctx.clearRect(0, 0, 1, 1);
        ctx.fillStyle = v;
        ctx.fillRect(0, 0, 1, 1);
        return [...ctx.getImageData(0, 0, 1, 1).data];
      };
      const mix = (over, under) =>
        over
          .slice(0, 3)
          .map((v, i) => (v * over[3]) / 255 + under[i] * (1 - over[3] / 255));
      const lum = (rgb) =>
        rgb
          .map((v) => v / 255)
          .map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
          .reduce((s, v, i) => s + v * [0.2126, 0.7152, 0.0722][i], 0);
      const samples = [
        ...document.querySelectorAll(
          ".agent-messages .chat-bubble > p, .agent-messages .markdown-answer > p",
        ),
      ].map((el) => {
        let bg = rgba(
          getComputedStyle(document.documentElement).getPropertyValue("--bg"),
        ).slice(0, 3);
        const parents = [];
        for (let e = el; e; e = e.parentElement) parents.unshift(e);
        for (const e of parents)
          bg = mix(rgba(getComputedStyle(e).backgroundColor), bg);
        const style = getComputedStyle(el),
          fg = lum(mix(rgba(style.color), bg)),
          back = lum(bg);
        return {
          font: parseFloat(style.fontSize),
          ratio: (Math.max(fg, back) + 0.05) / (Math.min(fg, back) + 0.05),
        };
      });
      return {
        samples,
        user: getComputedStyle(document.querySelector(".chat-bubble.user"))
          .backgroundColor,
        assistant: getComputedStyle(
          document.querySelector(".chat-bubble.assistant"),
        ).backgroundColor,
      };
    });
    assert.notEqual(sample.user, sample.assistant);
    for (const s of sample.samples) {
      assert(s.font >= 16);
      assert(s.ratio >= 4.5, `${theme}: ${s.ratio}`);
    }
    colors.push({ theme, ...sample });
    await page.screenshot({ path: out + `/chat-${theme}.png` });
  }
  candidate.status = "accepted";
  conversation.messages.at(-1).actions.push({
    action_id: "recorded",
    kind: "learning_report",
    status: "completed",
    title: "学习记录",
    job_id: null,
    patch_id: null,
    node_id: null,
    goal_conversation_id: null,
    instruction: "我学了曝光补偿",
    data: { automatic: true, event_id: "synthetic-event" },
  });
  await page.reload();
  await page.getByRole('button',{name:'与 AI 一起规划',exact:true}).first().click();
  await page.getByText("目标已整理好，地图已展开。", { exact: true }).waitFor();
  await page
    .locator(".agent-round-changes")
    .getByText("地图已更新", { exact: true })
    .waitFor();
  await page
    .locator(".agent-round-changes")
    .getByText("新增学习记录", { exact: true })
    .waitFor();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByLabel("对话选项", { exact: true }).click();
  assert.equal(
    await page
      .getByRole("button", { name: "恢复半屏宽度", exact: true })
      .isVisible(),
    false,
  );
  assert.equal(
    await page.evaluate(
      () => document.documentElement.scrollWidth > innerWidth,
    ),
    false,
  );
  await page.keyboard.press("Escape");
  await page.screenshot({ path: out + "/chat-mobile.png" });
  await page.setViewportSize({ width: 1600, height: 1000 });
  const longReply =
    "# 阅读练习\n\n" +
    Array.from(
      { length: 40 },
      (_, i) => `第 ${i + 1} 段：保持原文和学习记录，阅读历史时不要跳到底部。`,
    ).join("\n\n");
  conversation.messages.find((m) => m.role === "assistant").content = longReply;
  conversation.conversation_version++;
  await page.reload();
  await page.getByRole('button',{name:'与 AI 一起规划',exact:true}).first().click();
  await page.getByRole("heading", { name: "阅读练习", exact: true }).waitFor();
  const inputHeight = await input().evaluate(
    (el) => el.getBoundingClientRect().height,
  );
  await input().fill(
    Array.from({ length: 20 }, () => "长消息输入，不发送。").join("\n"),
  );
  await page.waitForFunction(
    (initial) =>
      document
        .querySelector('[aria-label="向 AI 提问"]')
        .getBoundingClientRect().height > initial,
    inputHeight,
  );
  assert.ok(
    (await input().evaluate((el) => el.getBoundingClientRect().height)) >
      inputHeight,
  );
  assert.ok(
    (await input().evaluate((el) => el.getBoundingClientRect().height)) <= 170,
  );
  await input().fill("");
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
  await page
    .getByRole("button", { name: "复制回复", exact: true })
    .first()
    .click();
  assert.equal(
    (await page.evaluate(() => navigator.clipboard.readText())).replace(
      /\r\n/g,
      "\n",
    ),
    longReply,
  );
  await page.locator(".agent-messages").evaluate((el) => {
    el.scrollTop = 0;
  });
  await page
    .getByRole("button", { name: "回到最新消息", exact: true })
    .waitFor();
  conversation.messages.push({
    message_id: "new-observation",
    role: "assistant",
    content: "新消息已到达。",
    actions: [],
    node_id: null,
    context_title: null,
    created_at: stamp,
  });
  conversation.conversation_version++;
  await page.getByLabel("对话选项", { exact: true }).click();
  await page.getByRole("button", { name: "恢复对话", exact: true }).click();
  await page.getByText("新消息已到达。", { exact: true }).waitFor();
  assert.ok(
    await page.locator(".agent-messages").evaluate((el) => el.scrollTop < 10),
  );
  await page.getByRole("button", { name: "回到最新消息", exact: true }).click();
  assert.ok(
    await page
      .locator(".agent-messages")
      .evaluate((el) => el.scrollHeight - el.scrollTop - el.clientHeight < 10),
  );
  assert.equal(writes.filter((w) => w.path.endsWith("/messages")).length, 2);
  assert(
    !writes.some((w) =>
      /goal-conversations|accept|learner-events/.test(w.path),
    ),
  );
  assert.deepEqual(errors, []);
  assert.deepEqual(external, []);
  await writeFile(
    out + "/result.json",
    JSON.stringify(
      {
        groups: 13,
        delayed_same_version_map:true,failed_sync_reads:failedSyncs,hidden_chat_sync:true,
        intercepted: true,
        real_model_calls: 0,
        real_search_calls: 0,
        writes,
        errors,
        colors,
      },
      null,
      2,
    ),
  );
  console.log(
    "PASS: 13 groups: same-version delayed map, failed read retry and hidden chat, dialogue, menus, folded sources, no developer notes, actual changes, five-theme contrast/typography, mobile, auto binding, read-only reload, full reply copy, growing composer, pinned history scrolling",
  );
} finally {
  await browser.close();
}
