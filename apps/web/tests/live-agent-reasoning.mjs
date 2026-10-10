// Actual browser -> Vite proxy -> isolated live API. No response fixtures.
// Requires prior human authorization and serve_live_acceptance.py on port8002.
import assert from "node:assert/strict";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { createServer } from "vite";

const out = new URL(
  "../../../artifacts/reports/deepseek-full-20261009/browser/",
  import.meta.url,
);
await mkdir(out, { recursive: true });
const root = fileURLToPath(new URL("../", import.meta.url));
const server = await createServer({
  configFile: false,
  root,
  server: {
    host: "127.0.0.1",
    port: 5175,
    strictPort: true,
    proxy: {
      "/api": { target: "http://127.0.0.1:8002", changeOrigin: false },
      "/__test__": { target: "http://127.0.0.1:8002", changeOrigin: false },
    },
  },
});
await server.listen();
const browser = await chromium.launch({
  executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const context = await browser.newContext({
  viewport: { width: 1600, height: 1000 },
  reducedMotion: "reduce",
});
const page = await context.newPage();
page.setDefaultTimeout(25000);
const resume = process.argv.includes("--resume");
const finishReadOnly = process.argv.includes("--finish-readonly");
let username = "qa_live_full_" + Date.now(),
  password = "Qa_" + crypto.randomUUID() + "!";
const checks = [],
  errors = [],
  warnings = [],
  failures = [],
  external = [];
const button = (name) => page.getByRole("button", { name, exact: true });
const field = (name) => page.getByLabel(name, { exact: true });
const read = (path) =>
  page.evaluate(async (path) => {
    const r = await fetch("/api/v1" + path);
    if (!r.ok) throw new Error("Read failed " + path + " " + r.status);
    return r.json();
  }, path);
const profile = () =>
  page.evaluate(async () => (await fetch("/__test__/status")).json());
const screenshot = (name) =>
  page.screenshot({
    path: fileURLToPath(new URL(name + ".png", out)),
    fullPage: true,
  });
const note = (name, status = "passed", detail = {}) => {
  checks.push({ name, status, ...detail });
  console.log(status.toUpperCase() + " " + name);
};
page.on("pageerror", (e) => errors.push(e.message));
page.on("console", (e) => {
  if (e.type() === "warning" && e.text().includes("React Flow"))
    warnings.push(e.text());
});
page.on("request", (r) => {
  const u = new URL(r.url());
  if (
    ["http:", "https:"].includes(u.protocol) &&
    u.origin !== "http://127.0.0.1:5175"
  )
    external.push(u.origin + u.pathname);
});
page.on("response", async (r) => {
  if (r.url().includes("/api/") && r.status() >= 400) {
    const d = await r.json().catch(() => ({}));
    failures.push({
      path: new URL(r.url()).pathname,
      status: r.status(),
      code: d.code,
    });
  }
});
const send = async (text) => {
  await field("向 AI 提问").fill(text);
  await page.waitForFunction(() => !document.querySelector('[aria-label="发送问题"]')?.disabled);
  const response = page.waitForResponse(
    (r) => r.url().endsWith("/messages") && r.request().method() === "POST",
    { timeout: 450000 },
  );
  const start = Date.now();
  await button("发送问题").click();
  const r = await response,
    value = await r.json();
  if (r.status() !== 200)
    throw new Error("Agent HTTP " + r.status() + " " + value.code);
  await page.waitForFunction(
    () => document.querySelector('[aria-label="向 AI 提问"]')?.value === "",
  );
  return { value, seconds: Math.round((Date.now() - start) / 100) / 10 };
};
const openAgent = async () => {
  if (!(await page.locator(".agent-pane").isVisible()))
    await button("与 AI 一起规划").first().click();
};
let goalId, threadId, failure, finalAudit;
try {
  await page.goto("http://127.0.0.1:5175/?start=account");
  const initial = await profile();
  assert.equal(initial.profile, "isolated-live-acceptance");
  assert.equal(initial.model_limit, 0);
  assert.equal(initial.search_limit, 0);
  if (!resume) {
    assert.equal(initial.model_calls, 0);
    await button("登录 / 注册").click();
    await button("注册").click();
    await field("账号").fill(username);
    await field("密码").fill(password);
    await button("创建账号").click();
    await page
      .getByRole("heading", { name: "从一个学习目标开始", exact: true })
      .waitFor();
    for (const path of [
      "/goals",
      "/agent-conversations",
      "/goal-conversations",
      "/rule-practices",
    ])
      assert.deepEqual(await read(path), []);
    assert.deepEqual((await read("/learner-events")).items, []);
    await screenshot("01-empty-account");
    note("新注册账号五类集合为空，没有自动导入演示树");

    const first = await send(
      "我想学Python列表，会变量和if。只学列表索引、遍历、append和extend，不学习模型训练。每周三小时，希望能够独立完成一个列表整理脚本。请先准备学习目标草稿供我审查，不要生成地图。",
    );
    threadId = first.value.conversation_id;
    assert(
      first.value.messages.at(-1).actions.some((a) => a.kind === "goal_draft"),
    );
    assert.deepEqual(await read("/goals"), []);
    note("真实Agent生成目标审查卡，确认前不建正式目标", "passed", {
      seconds: first.seconds,
    });
    await page
      .locator(".agent-action-card")
      .filter({ hasText: "审查学习目标" })
      .last()
      .getByRole("button", { name: "审查", exact: true })
      .click();
    const draftDialog = page.getByRole("dialog", {
      name: "一起明确学习目标",
      exact: true,
    });
    await draftDialog.waitFor();
    await field("想学什么，或补充你的回答").fill(
      "补充完整目标：学习Python列表，编程领域，用于整理数据；会变量和if，每周三小时；只学列表索引、遍历、append和extend，不学习模型训练。希望能够独立完成一个列表整理脚本，用小例子讲解。请整理字段。",
    );
    const fieldResponse = page.waitForResponse(
      (r) =>
        r.url().includes("/goal-conversations/") &&
        r.request().method() === "POST",
      { timeout: 45000 },
    );
    await button("发送并保存").click();
    const fieldResult = await fieldResponse,
      fieldData = await fieldResult.json();
    assert.equal(fieldResult.status(), 200);
    const clarification = fieldData.turns.at(-1).clarification;
    const proposalCount = clarification.field_proposals?.length ?? 0;
    const fallback = clarification.warnings.some((w) =>
      w.includes("模型澄清不可用"),
    );
    const available = draftDialog.locator(
      '.goal-field-proposal input[type="checkbox"]:not(:disabled)',
    );
    const availableCount = await available.count();
    if (availableCount) {
      await available.first().check();
      await button("采纳所选字段").click();
    }
    await screenshot("02-field-review");
    note(
      "多轮字段提案与逐项采纳",
      fallback || !proposalCount ? "partial" : "passed",
      {
        proposal_count: proposalCount,
        rules_fallback: fallback,
        adoptable_fields: availableCount,
      },
    );
    for (const [name, value] of Object.entries({
      学习目标: "Python列表整理",
      目标领域: "编程",
      目标用途: "整理一组整数并输出统计",
      已有基础: "会变量和if，每周学习三小时",
      包含的内容: "列表索引、列表遍历、append、extend",
      暂不学习的内容: "模型训练",
      完成标准与边界备注: "完成一个列表整理脚本",
      讲解偏好: "用小例子讲解",
    }))
      await field(name).fill(value);
    await field("希望达到的深度").selectOption("application");
    const beforeSave = (await profile()).model_calls;
    await button("保存草稿").click();
    await page
      .getByRole("checkbox", {
        name: "我已核对这份确认稿，同意创建目标",
        exact: true,
      })
      .check();
    await button("确认目标").click();
    await draftDialog.waitFor({ state: "hidden" });
    assert.equal((await profile()).model_calls, beforeSave);
    const goals = await read("/goals");
    assert.equal(goals.length, 1);
    goalId = goals[0].goal_id;
    assert.equal(goals[0].graph_version, 0);
    assert.equal(
      (await read("/agent-conversations?goal_id=" + goalId))[0].conversation_id,
      threadId,
    );
    note("保存和确认草稿不调用模型，原Agent会话绑定正式目标");

  } else {
    const saved = JSON.parse(
      await readFile(new URL("credentials.private.json", out), "utf8"),
    );
    username = saved.username;
    password = saved.password;
    goalId = saved.goal_id;
    threadId = saved.conversation_id;
    await button("登录 / 注册").click();
    await field("账号").fill(username);
    await field("密码").fill(password);
    await button("登录工作台").click();
    await page.getByRole("dialog", { name: "账号空间", exact: true }).waitFor({ state: "hidden" });
    await page.waitForFunction(() => document.querySelector('.app[data-storage="account"]'));
    await page.locator(".agent-pane").waitFor();
    await page.locator(".agent-action-card").last().waitFor();
    assert.equal((await profile()).model_calls, initial.model_calls);
  }

  if (!finishReadOnly) {
    const generated = process.argv.includes("--review-existing")
      ? { value: await read("/agent-conversations/" + threadId), seconds: 0 }
      : await send("先读取已确认的目标状态，再生成这个目标的技能地图。请按确认的学习范围生成完整候选供我审查，首版最多12个节点、描述简短，不发布地图。");
    const jobId = generated.value.messages
      .at(-1)
      .actions.find((a) => a.kind === "generate_map")?.job_id;
    assert(jobId, "Expected actual generation job");
    const started = Date.now();
    let job;
    do {
      job = await read("/jobs/" + jobId);
      if (!["queued", "running"].includes(job.status)) break;
      await page.waitForTimeout(1000);
    } while (Date.now() - started < 450000);
    assert(
      !["queued", "running"].includes(job.status),
      "Generation did not settle",
    );
    const candidateInfo = {
      job_status: job.status,
      error_code: job.error?.code,
      warnings_count: job.warnings.length,
      execution: job.execution,
      seconds: Math.round((Date.now() - started) / 100) / 10,
      agent_seconds: generated.seconds,
    };
    if (job.result_patch_id) {
      const review = page
        .locator(".agent-action-card")
        .filter({ hasText: "地图候选" })
        .last()
        .getByRole("button", { name: "审查", exact: true });
      const dialog = page.getByRole("dialog", {
        name: "审阅账号候选",
        exact: true,
      });
      await Promise.race([dialog.waitFor(), review.waitFor()]);
      if (!(await dialog.isVisible())) await review.click();
      await dialog.waitFor();
      const patch = await read("/patches/" + job.result_patch_id);
      candidateInfo.operations = patch.operations.length;
      candidateInfo.validation = patch.validation;
      candidateInfo.nodes = patch.operations.filter(o => o.op === "add_node").map(o => ({title:o.value.title, kind:o.value.kind}));
      candidateInfo.relations = patch.operations.filter(o => o.op === "add_edge").map(o => o.value.relation);
      for (const tab of ["变更清单", "地图对比", "学习记录", "来源与复核"]) {
        await dialog.getByRole("tab", { name: tab, exact: true }).click();
        await screenshot("03-candidate-" + tab);
      }
      const acknowledgement = page.getByRole("checkbox", { name: "我已阅读候选及来源提示", exact: true });
      if (await acknowledgement.isEnabled()) await acknowledgement.check();
      candidateInfo.acknowledgement_disabled = await acknowledgement.isDisabled();
      candidateInfo.accept_disabled = await button("接受变更").isDisabled();
      assert.equal((await read("/goals"))[0].graph_version, 0);
      if (patch.validation.semantic === "pending")
        assert(candidateInfo.accept_disabled);
      await button("否决候选").click();
      await dialog.waitFor({ state: "hidden" });
      assert.equal(
        (await read("/patches/" + job.result_patch_id)).status,
        "rejected",
      );
      note(
        "真实图候选可预览/否决，未独立复核不能发布",
        job.status === "degraded" ? "partial" : "passed",
        candidateInfo,
      );
    } else {
      await screenshot("03-generation-failure");
      note("真实图生成未保存合法候选", "failed", candidateInfo);
    }
    note("真实发布、节点扩展与回退", "blocked", {
      reason: "未配置独立复核，正式地图仍为版本0；不伪造语义通过",
    });

    const explained = await send(
      "用Markdown解释Python列表append和extend的区别，给一个短代码示例；生成器能不能直接len？这里只答疑，不创建目标、地图或学习记录。",
    );
    assert.equal(explained.value.messages.at(-1).actions.length, 0);
    await page.locator(".markdown-answer").last().waitFor();
    await screenshot("04-real-markdown-answer");
    note("真实Markdown答疑呈现，答疑不创建学习事件", "passed", {
      seconds: explained.seconds,
      answer: explained.value.messages.at(-1).content,
      execution: explained.value.messages.at(-1).execution,
    });

  }

  if (!finishReadOnly) {
    const beforeImage = (await profile()).model_calls;
    if ((await profile()).requests.every((r) => r.http_status !== 402)) {
      const png = await page.evaluate(() => {
        const c = document.createElement("canvas");
        c.width = 600;
        c.height = 180;
        const x = c.getContext("2d");
        x.fillStyle = "white";
        x.fillRect(0, 0, c.width, c.height);
        x.fillStyle = "black";
        x.font = "40px monospace";
        x.fillText("items = [2, 4, 6]", 20, 70);
        x.fillText("len(items) = ?", 20, 140);
        return c.toDataURL("image/png").split(",")[1];
      });
      await field("上传学习图片").setInputFiles({
        name: "synthetic-list.png",
        mimeType: "image/png",
        buffer: Buffer.from(png, "base64"),
      });
      await page.getByAltText("待发送的学习图片").waitFor();
      const pictured = await send(
        "识别图中Python代码并给出len(items)的结果。只答疑，不创建任何目标、地图或记录。",
      );
      const answer = pictured.value.messages.at(-1);
      assert.equal(answer.result.vision_model, "deepseek-flash");
      await screenshot("05-real-image-answer");
      note("合成图片的真实视觉和Agent讲解", "passed", {
        seconds: pictured.seconds,
        two_stage_model_calls: answer.result.usage.model_calls,
        mentions_correct_length: answer.content.includes("3"),
        answer: answer.content,
        execution: answer.execution,
      });
    } else
      note("图片理解", "blocked", { reason: "为后续业务操作保留模型预算" });

    const observed = await send("必须先使用read_goal工具读取本轮真实目标状态，再告诉我包含的学习范围与是否存在正式地图。只答疑，不创建或修改任何数据。");
    const observation = observed.value.messages.at(-1);
    note("真实Agent只读工具与状态反馈", observation.execution?.steps.some(s => s.stage === "inspection") ? "passed" : "failed", {
      seconds: observed.seconds, execution: observation.execution, answer: observation.content,
    });
    await screenshot("05b-readonly-tool-feedback");

    const learned = await send(
      "我已经学了Python列表长度，做过两个例子。请准备学习自述让我审查，先不要保存学习事件。",
    );
    assert(
      learned.value.messages
        .at(-1)
        .actions.some((a) => a.kind === "learning_report"),
    );
    assert.deepEqual((await read("/learner-events")).items, []);
    await page
      .locator(".agent-action-card")
      .filter({ hasText: "确认学习自述" })
      .last()
      .getByRole("button", { name: "审查", exact: true })
      .click();
    await field("学过的内容").fill("列表长度");
    await field("学习说明").fill("完成两个列表长度例子，尚未接受正式测评");
    await button("确认保存自述").click();
    await page
      .getByRole("dialog", { name: "记录学习自述", exact: true })
      .waitFor({ state: "hidden" });
    let records = (await read("/learner-events")).items;
    assert.equal(records.length, 1);
    assert.equal(records[0].assessment, null);
    assert.equal(records[0].scope.capability_id, null);
    const learningAction = learned.value.messages.at(-1).actions.find(a => a.kind === "learning_report");
    assert.equal(learningAction.instruction, "我已经学了Python列表长度，做过两个例子。请准备学习自述让我审查，先不要保存学习事件。");
    await button("关闭 AI 对话").click();
    await button("个人记忆").click();
    await page.locator(".journey-evidence summary").first().click();
    await button("更正这条自述").click();
    await field("学过的内容").fill("列表长度基础");
    await field("学习说明").fill("更正：只完成一个独立例子");
    await button("保存更正").click();
    await page
      .getByRole("dialog", { name: "更正学习自述", exact: true })
      .waitFor({ state: "hidden" });
    records = (await read("/learner-events")).items;
    assert.equal(records.length, 2);
    assert.equal(records.filter((e) => e.supersedes_event_id).length, 1);
    note("真实Agent自述提案经确认才记账，更正追加且不冒充掌握");
  }

  for (const theme of ["game", "water", "galaxy", "cosmos"]) {
    await field("界面主题").selectOption(theme);
    await page.waitForFunction(
      () => !document.documentElement.dataset.themeSwitching,
    );
    for (const tab of ["学习路线", "个人记忆", "对话管理"]) {
      await button(tab).click();
      await screenshot("06-" + theme + "-" + tab);
      assert.equal((await read("/learner-events")).items.length, 2);
    }
    await button("技能地图").click();
    await openAgent();
    await screenshot("08-themed-task-outcome-" + theme);
  }
  note("四主题三业务页面保持真实记录，切换不改图版本");
  await button("技能地图").click();
  await openAgent();
  const auditBeforeRefresh = await profile();
  await page.reload();
  await page.locator(".agent-pane").waitFor();
  const restored = await read("/agent-conversations/" + threadId);
  assert(restored.messages.length >= 10);
  assert.equal((await profile()).model_calls, auditBeforeRefresh.model_calls);
  note("刷新恢复完整对话与对话管理，恢复不增加模型调用");
  await page.setViewportSize({ width: 390, height: 844 });
  for (const theme of ["game", "water", "galaxy", "cosmos"]) {
    await field("界面主题").selectOption(theme);
    await page.waitForFunction(
      () => !document.documentElement.dataset.themeSwitching,
    );
    if (await page.locator(".agent-pane").isVisible())
      await button("关闭 AI 对话").click();
    await openAgent();
    await screenshot("07-mobile-agent-" + theme);
    const inputBox = await field("向 AI 提问").boundingBox();
    assert(inputBox && inputBox.x >= 0 && inputBox.x + inputBox.width <= 391);
    const mapBox = await page
      .locator(".map-region > .react-flow")
      .boundingBox();
    assert(mapBox && mapBox.width > 0 && mapBox.height > 0);
  }
  await page.setViewportSize({ width: 1600, height: 1000 });
  note("四主题390px移动端可重新打开Agent，输入框在视口内");
  await button("关闭 AI 对话").click();
  const exporter = button("导出");
  note("账号图导出与规则练习", "blocked", {
    reason: "真实账号尚未发布正式图；完整路径另在离线账号验收",
    export_disabled: await exporter.isDisabled(),
  });
  await button("账号空间").click();
  const logoutResponse = page.waitForResponse(
    (r) => r.url().endsWith("/auth/logout") && r.request().method() === "POST",
  );
  await button("退出账号").click();
  assert.equal((await logoutResponse).status(), 200);
  await page
    .getByRole("dialog", { name: "账号空间", exact: true })
    .waitFor({ state: "hidden" });
  await page.reload();
  await button("登录 / 注册").click();
  await field("账号").fill(username);
  await field("密码").fill(password);
  const loginResponse = page.waitForResponse(
    (r) => r.url().endsWith("/auth/login") && r.request().method() === "POST",
  );
  await button("登录工作台").click();
  assert.equal((await loginResponse).status(), 200);
  await page
    .getByRole("dialog", { name: "账号空间", exact: true })
    .waitFor({ state: "hidden" });
  await page.waitForFunction(() =>
    document.querySelector('.app[data-storage="account"]'),
  );
  assert.equal((await read("/goals"))[0].goal_id, goalId);
  assert.equal((await read("/learner-events")).items.length, 2);
  assert.equal(
    (await read("/agent-conversations/" + threadId)).conversation_id,
    threadId,
  );
  note("退出重新登录，目标/对话/更正历史保持");

  const other = await browser.newContext();
  const alien = await other.newPage();
  await alien.goto("http://127.0.0.1:5175/?start=account");
  const isolated = await alien.evaluate(
    async ({ goalId, threadId }) => {
      const s = await (await fetch("/api/v1/auth/session")).json();
      const r = await fetch("/api/v1/auth/register", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": s.csrf_token,
        },
        body: JSON.stringify({
          username: "qa_isolation_" + Date.now(),
          password: "Synthetic_Isolation_20261009!",
        }),
      });
      if (!r.ok) throw new Error("Isolation registration failed");
      return {
        goal_status: (await fetch("/api/v1/goals/" + goalId)).status,
        thread_status: (await fetch("/api/v1/agent-conversations/" + threadId))
          .status,
        goals: await (await fetch("/api/v1/goals")).json(),
      };
    },
    { goalId, threadId },
  );
  assert.equal(isolated.goal_status, 404);
  assert.equal(isolated.thread_status, 404);
  assert.deepEqual(isolated.goals, []);
  await other.close();
  note("第二个空账号无法读取第一个账号目标或对话");
  assert.deepEqual(errors, []);
  assert.deepEqual(external, []);
  note("浏览器无异常/模型图片外链或直接外部网络请求");
} catch (e) {
  failure = e;
  note("当前操作未达到预期", "failed", { error: e.message });
  await screenshot("failure").catch(() => {});
} finally {
  finalAudit = await profile().catch(() => null);
  await writeFile(
    new URL(
      finishReadOnly
        ? "report-final.json"
        : resume
          ? "report-resumed.json"
          : "report.json",
      out,
    ),
    JSON.stringify(
      {
        real_browser: true,
        response_fixtures: false,
        username,
        checks,
        errors,
        warnings,
        external,
        failures,
        failure: failure?.message,
        audit: finalAudit,
      },
      null,
      2,
    ),
  );
  await writeFile(
    new URL("credentials.private.json", out),
    JSON.stringify({
      username,
      password,
      goal_id: goalId,
      conversation_id: threadId,
    }),
  );
  await page
    .evaluate(() => fetch("/__test__/stop", { method: "POST" }))
    .catch(() => {});
  await browser.close();
  await server.close();
}
console.log(
  "Report: " +
    fileURLToPath(
      new URL(
        finishReadOnly
          ? "report-final.json"
          : resume
            ? "report-resumed.json"
            : "report.json",
        out,
      ),
    ),
);
if (failure) process.exitCode = 1;
