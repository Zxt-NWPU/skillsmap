import assert from "node:assert/strict";
import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";
// Explicitly target a disposable API. Forward HTTP; no canned business responses.
const apiUrl = process.env.SKILLSMAP_GOAL_TEST_API;
assert(apiUrl, "Set SKILLSMAP_GOAL_TEST_API to a disposable migrated test API");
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
page.setDefaultTimeout(20000);
const errors = [],
  results = [];
page.on("pageerror", (e) => errors.push(e.message));
const out = "../../artifacts/reports/web-prototype";
await mkdir(out + "/screenshots", { recursive: true });
let loseTurnResponse = false;
await page.route("**/api/v1/**", async (route) => {
  const url = new URL(route.request().url());
  const response = await route.fetch({
    url: apiUrl + url.pathname + url.search,
  });
  if (
    loseTurnResponse &&
    url.pathname.endsWith("/turns") &&
    route.request().method() === "POST"
  ) {
    loseTurnResponse = false;
    await route.abort("failed");
  } else await route.fulfill({ response });
});
const button = (name) => page.getByRole("button", { name, exact: true });
const read = (path) =>
  page.evaluate(async (path) => {
    const r = await fetch("/api/v1" + path);
    if (!r.ok) throw new Error("GET failed: " + r.status);
    return r.json();
  }, path);
const local = () =>
  page.evaluate(() => localStorage.getItem("skillsmap.prototype.v1"));
const open = async () => {
  await page
    .locator(".account-empty")
    .getByRole("button", { name: "创建学习目标", exact: true })
    .click();
  await button("新的交流").waitFor();
};
let conversationId = "";
const resume = () =>
  page.locator(`[data-conversation-id="${conversationId}"]`).click();
const passed = (label) => {
  results.push(label);
  console.log("PASS " + label);
};
try {
  await page.goto(process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173/");
  const health = await read("/health");
  await page.locator(".react-flow__node").first().waitFor();
  const guest = await local();
  await button("账号空间").click();
  await button("注册").click();
  await page.getByLabel("账号", { exact: true }).fill("clarify_" + Date.now());
  await page
    .getByLabel("密码", { exact: true })
    .fill("Synthetic-password-2026");
  await button("创建账号").click();
  await page.locator('.app[data-storage="account"]').waitFor();
  await open();
  await page
    .getByLabel("想学什么，或补充你的回答", { exact: true })
    .fill("想学摄影，但还不会拍摄");
  await button("发送并保存").click();
  await page.locator(".goal-conversation-turn").waitFor();
  const initial = (await read("/goal-conversations"))[0];
  conversationId = initial.conversation_id;
  assert.equal(initial.mode, "rules");
  assert(!(await page.locator(".goal-conversation-warning").allTextContents()).some((text) => /GoalInput|boundary\.notes/.test(text)));
  assert.deepEqual(initial.draft_spec, {});
  assert.equal((await read("/goals")).length, 0);
  assert(
    await page.getByText("规则澄清 · 未调用模型", { exact: true }).isVisible(),
  );
  passed("真实 HTTP 保存自由目标、返回规则追问，不编造基础或创建正式目标");
  await button("关闭弹窗").click();
  await page.reload();
  await page.locator('.app[data-storage="account"]').waitFor();
  await open();
  await resume();
  assert.equal(await page.locator(".goal-conversation-turn").count(), 1);
  await page.evaluate(async (id) => {
    const session = await (await fetch("/api/v1/auth/session")).json();
    const r = await fetch(`/api/v1/goal-conversations/${id}/turns`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": session.csrf_token,
        "Idempotency-Key": crypto.randomUUID(),
      },
      body: JSON.stringify({
        base_conversation_version: 1,
        message: "另一个窗口补充了领域",
        draft_spec: { domain: "摄影" },
      }),
    });
    if (!r.ok) throw new Error("parallel-window setup failed: " + r.status);
  }, initial.conversation_id);
  await page
    .getByLabel("想学什么，或补充你的回答", { exact: true })
    .fill("保留这段尚未发送的回答");
  await button("发送并保存").click();
  await button("读取最新交流").waitFor();
  await button("读取最新交流").click();
  await page
    .getByText("已读取最新交流，保留你未发送的内容，请核对草稿后继续。", {
      exact: true,
    })
    .waitFor();
  assert.equal(
    await page
      .getByLabel("想学什么，或补充你的回答", { exact: true })
      .inputValue(),
    "保留这段尚未发送的回答",
  );
  passed("旧窗口写入被拒绝，读取新版本仍保留未发送回答");
  const values = {
    学习目标: "学习摄影",
    目标领域: "摄影",
    目标用途: "制作作品集",
    已有基础: "零基础，不会拍摄",
    包含的内容: "曝光与构图",
    暂不学习的内容: "商业棚拍",
    完成标准与边界备注: "验收为完成三张作品",
    讲解偏好: "用例子说明",
  };
  for (const [label, value] of Object.entries(values))
    await page.getByLabel(label, { exact: true }).fill(value);
  await page
    .getByLabel("希望达到的深度", { exact: true })
    .selectOption("application");
  await page
    .getByLabel("想学什么，或补充你的回答", { exact: true })
    .fill("请按这份草稿核对我的学习边界和完成标准");
  loseTurnResponse = true;
  await button("发送并保存").click();
  await page.locator(".goal-conversation-error").waitFor();
  assert.equal(
    await page
      .getByLabel("想学什么，或补充你的回答", { exact: true })
      .inputValue(),
    "请按这份草稿核对我的学习边界和完成标准",
  );
  await button("重试保存").click();
  await page.locator(".goal-conversation-review").waitFor();
  assert.equal(
    (await read(`/goal-conversations/${initial.conversation_id}`)).turns.length,
    3,
  );
  assert(await button("确认目标").isDisabled());
  passed("刷新恢复草稿；响应丢失后同键重试只保存一轮，用户确认前不建目标");
  await page.getByLabel("已有基础", { exact: true }).fill("已有编程基础");
  assert(await page.getByRole("checkbox").isDisabled());
  assert(await button("确认目标").isDisabled());
  await page.getByLabel("已有基础", { exact: true }).fill(values["已有基础"]);
  passed("修改草稿会阻止确认旧稿，须重新发送更新确认稿");
  await button("关闭弹窗").click();
  for (const theme of ["game", "water", "galaxy", "cosmos"]) {
    await page
      .getByRole("combobox", { name: "界面主题", exact: true })
      .selectOption(theme);
    await page.waitForFunction(
      () => !document.documentElement.dataset.themeSwitching,
    );
    await open();
    await resume();
    await page.locator(".goal-conversation-review").waitFor();
    assert.equal((await read("/goals")).length, 0);
    await page.screenshot({
      path: `${out}/screenshots/goal-conversation-${theme}.png`,
    });
    await button("关闭弹窗").click();
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await open();
  await resume();
  await page.locator(".goal-conversation-review").waitFor();
  assert(await button("关闭弹窗").evaluate((el) => {
    const r = el.getBoundingClientRect();
    return el.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
  }), "Mobile dialog close button must not be covered by fixed controls");
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await page.screenshot({
    path: out + "/screenshots/goal-conversation-mobile.png",
    fullPage: true,
  });
  passed("四主题会话、确认稿与390px手机使用一致入口，无横向溢出");
  await page.getByRole("checkbox").check();
  await button("确认目标").click();
  await page.getByRole("dialog").waitFor({ state: "hidden" });
  const goals = await read("/goals");
  assert.equal(goals.length, 1);
  assert.equal(goals[0].status, "confirmed");
  assert.equal(goals[0].graph_version, 0);
  assert.equal(goals[0].spec.current_level, "零基础，不会拍摄");
  assert.equal((await read("/learner-events")).items.length, 0);
  await button("生成候选地图").click();
  await page
    .getByRole("dialog", { name: "审阅账号候选", exact: true })
    .waitFor();
  await page.getByRole("checkbox").check();
  await button("接受变更").click();
  await page.getByRole("dialog").waitFor({ state: "hidden" });
  await page.locator(".react-flow__node").first().waitFor();
  assert.equal((await read("/goals"))[0].graph_version, 1);
  assert.equal(await local(), guest);
  assert.deepEqual(errors, []);
  passed(
    "显式确认后创建账号目标，接既有模拟候选审阅流程，本地演示和学习记录保留",
  );
  await writeFile(
    out + "/goal-conversation-results.json",
    JSON.stringify(
      {
        results,
        errors,
        storage: health.storage,
        model_calls: 0,
      },
      null,
      2,
    ),
  );
} catch (error) {
  await page.screenshot({
    path: out + "/screenshots/goal-conversation-failure.png",
    fullPage: true,
  });
  console.log(
    await page
      .locator(".goal-conversation")
      .innerText()
      .catch(() => "dialog missing"),
  );
  console.log("pageerrors", errors);
  throw error;
} finally {
  await browser.close();
}
