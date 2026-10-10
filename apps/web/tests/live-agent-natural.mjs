// Opt-in real provider demonstration on the normal main UI/API.
// Explicit authorization is mandatory; uses an ordinary account, no other ports/database.
import assert from "node:assert/strict";
import { mkdir, writeFile, readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

assert.ok(
  process.argv.includes("--user-authorized"),
  "Requires fresh human authorization for paid API calls",
);
const report = process.env.SKILLSMAP_LIVE_REPORT || "agent-main-live-20261009";
assert.match(report, /^[a-z0-9-]+$/);
const out = fileURLToPath(
  new URL(`../../../artifacts/reports/${report}/browser/`, import.meta.url),
);
await mkdir(out, { recursive: true });
const browser = await chromium.launch({
  executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const page = await browser.newPage({
  viewport: { width: 1600, height: 1000 },
  reducedMotion: "reduce",
});
page.setDefaultTimeout(20000);
const checks = [],
  turns = [],
  errors = [];
const button = (name) => page.getByRole("button", { name, exact: true });
const read = (path) =>
  page.evaluate(async (path) => {
    const response = await fetch("/api/v1" + path);
    if (!response.ok) throw new Error(`Read ${path}: ${response.status}`);
    return response.json();
  }, path);
const shot = (name) =>
  page.screenshot({ path: `${out}/${name}.png`, fullPage: true });
const save = async () =>
  writeFile(
    `${out}/result.json`,
    JSON.stringify({ checks, turns, errors }, null, 2),
  );
const check = async (name, task) => {
  try {
    await task();
    checks.push({ name, status: "passed" });
  } catch (error) {
    checks.push({ name, status: "failed", error: error.message });
  }
  console.log(JSON.stringify(checks.at(-1)));
  await save();
};
page.on("pageerror", (error) => errors.push(error.message));
const send = async (text) => {
  await page.getByLabel("向 AI 提问", { exact: true }).fill(text);
  await page.waitForFunction(
    () => !document.querySelector('[aria-label="发送问题"]')?.disabled,
  );
  const response = page.waitForResponse(
    (r) => r.url().endsWith("/messages") && r.request().method() === "POST",
    { timeout: 420000 },
  );
  const start = Date.now();
  await button("发送问题").click();
  const r = await response,
    value = await r.json();
  turns.push({
    message: text,
    status: r.status(),
    seconds: (Date.now() - start) / 1000,
    response: value,
  });
  await save();
  console.log(
    JSON.stringify({
      turn: turns.length,
      status: r.status(),
      answer: value.messages?.at(-1)?.content,
    }),
  );
  assert.equal(r.status(), 200, value.code);
  return value;
};
let thread, goal;
try {
  await page.goto("http://127.0.0.1:5173/?start=account");
  const initial = await read("/ai/status");
  assert.equal(initial.text_ready, true);
  assert.equal(initial.text_model, "deepseek-flash");
  await button("登录 / 注册").click();
  await button("注册").click();
  const continuing = process.argv.includes("--continue");
  const existing = process.argv.includes("--exercise-existing");
  if (continuing) await button("登录").click();
  const username = "demo_agent_" + Date.now(),
    password = "Qa_" + crypto.randomUUID() + "!";
  const accountPath = fileURLToPath(
    new URL(
      "../../../runtime/storage/agent-main-demo-account.json",
      import.meta.url,
    ),
  );
  const account = continuing
    ? JSON.parse(await readFile(accountPath, "utf8"))
    : { username, password, url: "http://127.0.0.1:5173/?start=account" };
  await page.getByLabel("账号", { exact: true }).fill(account.username);
  await page.getByLabel("密码", { exact: true }).fill(account.password);
  const authenticated = page.waitForResponse(
    (r) =>
      /\/auth\/(?:login|register)$/.test(r.url()) &&
      r.request().method() === "POST",
  );
  await button(continuing ? "登录工作台" : "创建账号").click();
  assert.equal(
    (await authenticated).status(),
    200,
    "Account authentication failed",
  );
  await page.getByRole("dialog").waitFor({ state: "hidden" });
  if (!continuing)
    await writeFile(accountPath, JSON.stringify(account, null, 2));
  await page.locator(".agent-pane").waitFor();
  if (!continuing) {
    await check("空账号与自然对话入口", async () => {
      assert.deepEqual(await read("/goals"), []);
      assert.deepEqual((await read("/learner-events")).items, []);
      await page.locator(".agent-pane").waitFor();
      await page.getByRole("checkbox", { name: "联网查资料" }).uncheck();
      await shot("01-empty");
    });
    await check("第一轮自然追问，不弹表单", async () => {
      thread = await send("我想学Python列表。");
      assert.equal(thread.autonomous, true);
      assert.equal(thread.goal_id, null);
      assert.equal(await page.getByRole("dialog").count(), 0);
      assert.doesNotMatch(
        thread.messages.at(-1).content,
        /请.*(?:审查|确认字段|填写表单)/,
      );
      await shot("02-first-question");
    });
  } else {
    const conversations = await read(
      "/agent-conversations" + (existing ? "" : "?unbound=true"),
    );
    thread = conversations[0];
    assert.ok(thread);
    if (existing) goal = thread.goal_id;
    await page.locator(".chat-bubble.assistant").first().waitFor();
    await page.getByRole("checkbox", { name: "联网查资料" }).uncheck();
  }
  await check("第二轮自动保存目标和排队建图", async () => {
    if (!existing)
      thread = await send(
        continuing
          ? "就是把两份名字名单合并输出完整名单，保留重复项。按之前的范围开始吧。"
          : "我会变量和if，每周能学三小时，只学列表索引、遍历、append和extend，希望能独立写一个列表整理脚本。用简短例子讲解就好。",
      );
    goal = thread.goal_id;
    assert.ok(goal, "信息充分仍未自动创建目标");
    assert.equal((await read("/goals")).length, 1);
    const job = thread.messages.flatMap((m) => m.actions).find((a) => a.job_id);
    assert.ok(job, "没有自动地图任务");
    await shot("03-map-running");
    let result;
    const deadline = Date.now() + 420000;
    do {
      result = await read("/jobs/" + job.job_id);
      if (!["queued", "running"].includes(result.status)) break;
      await new Promise((r) => setTimeout(r, 1500));
    } while (Date.now() < deadline);
    await writeFile(`${out}/job.json`, JSON.stringify(result, null, 2));
    assert.equal(
      result.status,
      "succeeded",
      "地图未完成: " + result.error?.code,
    );
    thread = await read("/agent-conversations/" + thread.conversation_id);
    await page.reload();
    await page.locator(".agent-pane").waitFor();
    await page.locator(".react-flow__node").first().waitFor();
    await shot("04-map-draft");
    const patch = await read("/patches/" + result.result_patch_id);
    assert.equal(patch.validation.structural, "passed");
    assert.equal(await page.getByRole("dialog").count(), 0);
  });
  if (thread?.goal_id) {
    await check("联网Markdown教学与折叠来源", async () => {
      await page.getByRole("checkbox", { name: "联网查资料" }).check();
      thread = await send(
        "联网找一下Python官方列表文档，简单解释append和extend的区别，各给一个正确的小例子，不要修改地图。",
      );
      assert.ok(thread.messages.at(-1).result.sources.length, "搜索无实际来源");
      await page.locator(".markdown-answer pre").first().waitFor();
      assert.equal(await page.locator(".assistant-sources[open]").count(), 0);
      await shot("05-search-answer");
      await page.getByRole("checkbox", { name: "联网查资料" }).uncheck();
    });
    await check("自动记录自述、恢复后不重复记账", async () => {
      if (await page.getByRole("checkbox", { name: "联网查资料" }).isChecked())
        await page.getByRole("checkbox", { name: "联网查资料" }).uncheck();
      thread = await send(
        "我学会了append与extend的区别，刚刚独立写了一个合并两个列表的小脚本，帮我记录一下。",
      );
      const events = (await read("/learner-events")).items;
      assert.equal(events.length, 1);
      await page.reload();
      await page.locator(".agent-pane").waitFor();
      assert.equal((await read("/learner-events")).items.length, 1);
      assert.equal(
        (await read("/agent-conversations/" + thread.conversation_id)).messages
          .length,
        thread.messages.length,
      );
      await shot("06-record-and-restore");
    });
  }
  await check("四主题和移动端真实会话只读展示", async () => {
    for (const theme of ["game", "water", "galaxy", "cosmos"]) {
      await page
        .getByRole("combobox", { name: "界面主题", exact: true })
        .selectOption(theme);
      await page.waitForTimeout(700);
      await shot("theme-" + theme);
    }
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(500);
    await shot("07-mobile");
    assert.ok(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth + 1,
      ),
    );
    assert.deepEqual(errors, []);
  });
} catch (error) {
  checks.push({ name: "流程前置", status: "failed", error: error.message });
} finally {
  try {
    const conversations = await read("/agent-conversations");
    const runs = conversations.flatMap((c) => c.runs ?? []);
    const jobs = goal ? await read("/goals/" + goal + "/jobs") : [];
    await writeFile(
      `${out}/final-state.json`,
      JSON.stringify(
        {
          conversations,
          jobs,
          model_calls: runs.reduce((n, r) => n + r.model_calls, 0),
          search_calls: runs.reduce((n, r) => n + r.search_calls, 0),
        },
        null,
        2,
      ),
    );
  } catch (error) {
    errors.push("Final state read: " + error.message);
  }
  await save();
  await browser.close();
}
if (checks.some((c) => c.status === "failed")) process.exitCode = 1;
