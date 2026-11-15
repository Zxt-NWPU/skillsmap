import { learningAdviceFixture } from "./learning-advice-fixture.mjs";
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";
import { goal, graph, events } from "./candidate-review-fixture.mjs";

// Synthetic HTTP only. No daily database, provider or search is reachable.
const url = process.env.SKILLSMAP_WEB_TEST_URL || "http://127.0.0.1:5173/";
const origin = new URL(url).origin;
const browser = await chromium.launch({
  executablePath:
    process.env.SKILLSMAP_BROWSER_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const context = await browser.newContext({
  viewport: { width: 1600, height: 1000 },
  reducedMotion: "reduce",
});
await context.grantPermissions(["clipboard-read", "clipboard-write"]);
const page = await context.newPage();
page.setDefaultTimeout(12000);
const errors = [],
  external = [],
  writes = [],
  results = [];
page.on("pageerror", (e) => errors.push(e.message));
let account = false,
  statusFailure = false,
  reply = "quota",
  delay = 0,
  chatCalls = 0;
let job = {
  job_id: "synthetic-job",
  goal_id: goal.goal_id,
  status: "queued",
  result_patch_id: null,
  error: null,
  warnings: [],
};
let conversation = null;
const raw = "📷我想学习摄影";
const before = JSON.stringify({ graph, events });
const json = (route, value, status = 200) =>
  route.fulfill({ json: value, status });
await page.route("**/*", async (route) => {
  const req = route.request(),
    target = new URL(req.url());
  if (target.origin !== origin) {
    external.push(target.href);
    return route.abort();
  }
  if (!target.pathname.startsWith("/api/v1/")) return route.continue();
  const path = target.pathname.slice("/api/v1".length);
  if (req.method() !== "GET") {
    const body = req.postDataJSON();
    writes.push({
      path,
      body,
      key: req.headers()["idempotency-key"],
      csrf: req.headers()["x-csrf-token"],
    });
    if (path === "/ai/chat") {
      chatCalls++;
      if (delay) await new Promise((resolve) => setTimeout(resolve, delay));
      if (reply === "quota")
        return json(
          route,
          {
            code: "RATE_LIMITED",
            message: "合成频率限制",
            request_id: "synthetic-diagnostic",
            retryable: true,
            stage: "text",
            reason: "quota",
            retry_after_seconds: 2,
          },
          429,
        );
      return json(route, {
        answer: "合成回答",
        model: "glm-4.7-flash",
        vision_model: null,
        sources: [],
        warnings: [],
        search_depth: null,
        usage: {
          input_tokens: 1,
          output_tokens: 1,
          model_calls: 1,
          search_calls: 0,
          search_credits: 0,
        },
      });
    }
    if (path === "/jobs/synthetic-job/cancel") {
      job = { ...job, status: "cancelled" };
      return json(route, job);
    }
    if (path === "/goal-conversations") {
      conversation = {
        conversation_id: "synthetic-conversation",
        conversation_version: 1,
        status: "draft",
        goal_id: null,
        mode: "rules",
        draft_spec: body.draft_spec,
        field_state: {},
        created_at: "2026-10-07T00:00:00Z",
        updated_at: "2026-10-07T00:00:00Z",
        turns: [
          {
            message: body.message,
            created_at: "2026-10-07T00:00:00Z",
            clarification: {
              questions: [],
              ready_to_confirm: false,
              suggested_spec: null,
              warnings: [],
              field_proposals: [
                {
                  field_path: "spec.domain",
                  operation: "set",
                  value: "摄影",
                  status: "explicit",
                  base_conversation_version: 0,
                  evidence: [
                    {
                      turn_index: 0,
                      start: 5,
                      end: 7,
                      quote: "摄影",
                      offset_unit: "unicode_code_point",
                    },
                  ],
                },
              ],
            },
          },
        ],
      };
      return json(route, conversation, 201);
    }
    if (path === "/goal-conversations/synthetic-conversation/draft") {
      assert.equal(req.method(), "PATCH");
      conversation = {
        ...conversation,
        conversation_version: 2,
        draft_spec: body.draft_spec,
      };
      return json(route, conversation);
    }
    throw new Error("Unexpected fixture mutation: " + path);
  }
  if (path === "/auth/session")
    return json(route, {
      user: account
        ? { user_id: "synthetic-user", username: "synthetic_user" }
        : null,
      csrf_token: "synthetic-csrf",
      algorithm_mode: "member_b_live",
    });
  if (path === "/ai/status")
    return statusFailure
      ? json(route, { message: "合成状态读取失败" }, 503)
      : json(route, {
          enabled: true,
          text_ready: true,
          vision_ready: true,
          search_ready: true,
          text_model: "glm-4.7-flash",
          vision_model: "glm-4.6v-flash",
          search_depth: "basic",
        });
  if (path === "/goals") return json(route, [goal]);
  if (path === "/goals/" + goal.goal_id) return json(route, goal);
  if (path === "/learner-events")
    return json(route, { items: events, next_cursor: null });
  if (path.endsWith("/learning-workspace") || path === "/rule-practices")
    return json(
      route,
      { code: "NOT_FOUND", message: "此夹具未配置学习规划或练习" },
      404,
    );
  if (path.endsWith("/graph")) return json(route, graph);
  if (path.endsWith("/patch-proposals")) return json(route, []);
  if (path.endsWith("/jobs")) return json(route, [job]);
  if (path.startsWith("/jobs/")) return json(route, job);
  if (path.endsWith("/graph-versions")) return json(route, []);
  if (path.endsWith("/view-state"))
    return json(route, {
      view_version: 0,
      layout: "map",
      positions: [],
      viewport: { x: 0, y: 0, zoom: 0.65 },
      focused_node_id: null,
    });
  if (path === "/goal-conversations")
    return json(route, conversation ? [conversation] : []);
  if (path.endsWith("/learning-advice")) return json(route, learningAdviceFixture(goal, goal.graph_version ? graph : null));
  throw new Error("Unexpected fixture read: " + path);
});
const button = (name) => page.getByRole("button", { name, exact: true });
const input = () => page.getByRole("textbox", { name: "向 AI 提问" });
const pass = (label) => {
  results.push(label);
  console.log("PASS " + label);
};
const out = new URL(
  "../../../artifacts/reports/a-handoff-20261007/",
  import.meta.url,
);
try {
  await page.goto(url);
  await page.locator(".react-flow__node").first().waitFor();
  if (!(await page.locator(".agent-pane").isVisible()))
    await button("与 AI 一起规划").first().click();
  assert.equal(await page.getByRole("checkbox", { name: "联网查资料" }).count(),0);
  await input().fill("私人输入不得出现在诊断复制");
  await button("发送问题").click();
  await page.getByText('这次暂时没能完成，已有内容已保留。可以稍后再试。', {exact:true}).waitFor();
  assert(await button("发送问题").isDisabled());
  assert.equal(await input().inputValue(), "私人输入不得出现在诊断复制");
  assert.equal(await page.locator('.request-diagnostics').count(),0,'Main chat hides developer diagnostics');
  await button('关闭提示').click();
  assert.equal(await page.locator('.assistant-error').count(),0);
  await page.waitForFunction(
    () => !document.querySelector('button[aria-label="发送问题"]').disabled,
  );
  assert.equal(chatCalls, 1);
  pass("限流倒计时、输入保留、提示可关闭；无工程诊断且到期没有自动重试");
  reply = "ok";
  delay = 3500;
  await button("发送问题").click();
  await page.getByText(/正在处理 · [1-9]/).waitFor();
  await button("停止").click();
  assert.equal(await input().inputValue(), "私人输入不得出现在诊断复制");
  assert.equal(await page.getByText(/已发出的外部调用可能仍计费/).count(),0);
  pass("等待时间与主动停止；保留输入，隐藏工程计费说明");
  statusFailure = true;
  await button("关闭 AI 对话").click();
  await button("与 AI 一起规划").first().click();
  await page
    .getByText("无法读取服务状态，输入已保留。", { exact: false })
    .waitFor();
  assert(await button("发送问题").isDisabled());
  assert.equal(chatCalls, 2);
  statusFailure = false;
  await button("刷新服务状态").first().click();
  await page.waitForFunction(
    () => !document.querySelector('button[aria-label="发送问题"]').disabled,
  );
  pass("状态读取失败禁用发送，刷新只读取状态，不静默切换模拟");
  await button("关闭 AI 对话").click();
  account = true;
  await page.evaluate(() =>
    localStorage.setItem("skillsmap.ui.data-mode.v1", "account"),
  );
  await page.reload();
  await page.locator('.app[data-storage="account"]').waitFor();
  await button('查看地图更新进度').click();
  await button("停止建图").click();
  await button("关闭 AI 对话").click();
  await page.waitForFunction(()=>!document.querySelector('button[aria-label="查看地图更新进度"]'));
  const cancel = writes.filter((w) => w.path.endsWith("/cancel"));
  assert.equal(cancel.length, 1);
  assert(cancel[0].key);
  assert(cancel[0].csrf);
  pass("账号工作台停止图任务使用 CSRF 与独立幂等键");
  job = { ...job, status: "running" };
  await button("账号空间").click();
  await button("高级账号管理").click();
  await page.locator(".server-workspace").waitFor();
  await button("停止").click();
  await page
    .getByText("已停止。", { exact: true })
    .waitFor();
  assert.equal(writes.filter((w) => w.path.endsWith("/cancel")).length, 2);
  pass("高级管理复用任务停止，正式图与历史夹具保持");
  await page.reload();
  await page.locator('.app[data-storage="account"]').waitFor();
  await button('与 AI 一起规划').first().click();
  await page.getByLabel("对话选项", {exact:true}).click();
  await page
    .locator(".agent-pane")
    .getByRole("button", { name: "创建学习目标", exact: true })
    .click();
  await page.getByLabel("想学什么，或补充你的回答", { exact: true }).fill(raw);
  await button("发送并保存").click();
  const panel = page.getByRole("region", { name: "字段提案审阅" });
  await panel.waitFor();
  assert.equal(
    await page.getByLabel("目标领域", { exact: true }).inputValue(),
    "",
  );
  await panel.locator("summary").click();
  assert.equal(await panel.locator("mark").innerText(), "摄影");
  await panel.getByLabel("采纳字段：目标领域").check();
  await button("采纳所选字段").click();
  assert.equal(
    await page.getByLabel("目标领域", { exact: true }).inputValue(),
    "摄影",
  );
  assert.equal(writes.filter((w) => w.path.endsWith("/draft")).length, 0);
  pass("码点原句依据高亮，逐字段采纳只编辑草稿");
  await button("保存草稿").click();
  await panel
    .getByText("草稿已更新，旧提案仅供查看。继续交流可生成新提案。")
    .waitFor();
  assert(await panel.getByLabel("采纳字段：目标领域").isDisabled());
  assert.equal(writes.filter((w) => w.path.endsWith("/draft")).length, 1);
  assert.equal(
    writes.filter(
      (w) =>
        w.path === "/goals" ||
        w.path.endsWith("/confirm") ||
        w.path === "/learner-events",
    ).length,
    0,
  );
  pass("显式 PATCH 保存后旧提案只读，无正式目标或能力记录写入");
  await mkdir(out, { recursive: true });
  await page.screenshot({
    path: new URL("field-proposals-game.png", out).pathname.replace(
      /^\/([A-Za-z]:)/,
      "$1",
    ),
    fullPage: true,
  });
  await button("关闭弹窗").click();
  for (const theme of ["game", "water", "galaxy", "cosmos"]) {
    await page
      .getByRole("combobox", { name: "界面主题", exact: true })
      .selectOption(theme);
    await page.waitForFunction(
      () => !document.documentElement.dataset.themeSwitching,
    );
    await page.getByLabel("对话选项", {exact:true}).click();
    await page
      .locator(".agent-pane")
      .getByRole("button", { name: "创建学习目标", exact: true })
      .click();
    await button(raw).click();
    await panel.waitFor();
    await panel.locator("summary").click();
    assert.equal(await panel.locator("mark").innerText(), "摄影");
    const color = await panel.evaluate((el) => getComputedStyle(el).color);
    assert.equal(
      color,
      await page
        .locator(".goal-conversation")
        .evaluate((el) => getComputedStyle(el).color),
    );
    await button("关闭弹窗").click();
  }
  pass("四主题字段提案恢复、原句高亮与文字配色一致");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByLabel("对话选项", {exact:true}).click();
  await page
    .locator(".agent-pane")
    .getByRole("button", { name: "创建学习目标", exact: true })
    .click();
  await button(raw).click();
  await panel.waitFor();
  const size = await panel.boundingBox();
  assert(size && size.width <= 390 && size.x >= 0);
  assert.equal(
    await page.evaluate(
      () => document.documentElement.scrollWidth > innerWidth,
    ),
    false,
  );
  pass("手机字段审阅单列可滚动，无页面横向溢出");
  const cancelledBodies = await page.evaluate(async () => {
    const { BusinessClient } =
      await import("/src/shared/api/business-client.ts");
    const original = window.fetch;
    const results = [];
    try {
      for (const reason of ["cancelled", "timeout"]) {
        let started, release;
        const reading = new Promise((resolve) => {
          started = resolve;
        });
        const body = new Promise((resolve) => {
          release = resolve;
        });
        window.fetch = async (path) =>
          path.endsWith("/auth/session")
            ? { ok: true, json: async () => ({ csrf_token: "synthetic" }) }
            : {
                ok: true,
                json: () => {
                  started();
                  return body;
                },
              };
        const controller = new AbortController();
        const pending = new BusinessClient().assist(
          {
            message: "合成",
            history: [],
            images: [],
            use_search: false,
            search_query: null,
            explanation_preference: "",
            goal_id: null,
            node_id: null,
            context: null,
          },
          controller.signal,
        );
        await reading;
        if (reason === "timeout")
          controller.abort(
            new DOMException("Synthetic timeout", "TimeoutError"),
          );
        else controller.abort();
        release({ answer: "迟到的合成内容" });
        try {
          await pending;
          results.push("unexpected_success");
        } catch (error) {
          results.push(error.transport);
        }
      }
    } finally {
      window.fetch = original;
    }
    return results;
  });
  assert.deepEqual(cancelledBodies, ["cancelled", "timeout"]);
  pass("响应正文读取期间停止/超时仍拒绝迟到内容，原因分类保留");
  assert.equal(JSON.stringify({ graph, events }), before);
  assert.deepEqual(errors, []);
  assert.deepEqual(external, []);
  await writeFile(
    new URL("results.json", out),
    JSON.stringify(
      { results, external_requests: external.length, errors },
      null,
      2,
    ),
  );
} finally {
  await browser.close();
}
