import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import { chromium } from "playwright";
import { forwardTestApi, testApiUrl } from "./test-api.mjs";
assert.equal(process.env.SKILLSMAP_TEST_API, "http://127.0.0.1:8001");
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
await forwardTestApi(page);
const errors = [],
  results = [];
page.on("pageerror", (error) => errors.push(error.message));
page.setDefaultTimeout(20000);
const out = "../../artifacts/reports/goal-draft-review-20261006";
const button = (name) => page.getByRole("button", { name, exact: true });
const input = (label) => page.getByLabel(label, { exact: true });
const read = (path) =>
  page.evaluate(async (path) => {
    const r = await fetch("/api/v1" + path);
    if (!r.ok) throw new Error("Read failed: " + r.status);
    return r.json();
  }, path);
const passed = (label) => {
  results.push(label);
  console.log("PASS " + label);
};
const spec = {
  title: "学习摄影",
  domain: "摄影",
  purpose: "制作作品集",
  current_level: "有拍摄基础",
  explanation_preference: "举例",
  boundary: {
    included_topics: ["曝光", "构图"],
    excluded_topics: ["商业棚拍"],
    target_depth: "application",
    notes: "验收为完成三张作品",
  },
};
let syntheticSuggestion = true,
  loseDraftResponse = false;
// Only the model suggestion in one UI response is synthetic. Auth, draft writes,
// conflicts, confirmation, reads and storage go to the real disposable PG API.
await page.route("**/api/v1/goal-conversations", async (route) => {
  if (!syntheticSuggestion || route.request().method() !== "POST")
    return route.fallback();
  syntheticSuggestion = false;
  const response = await route.fetch({
    url: testApiUrl(route.request().url()),
  });
  assert.ok(response.ok());
  const data = await response.json();
  data.mode = "model";
  data.turns.at(-1).clarification = {
    questions: [],
    suggested_spec: spec,
    ready_to_confirm: true,
    warnings: ["合成建议fixture，不是真实模型结果"],
  };
  await route.fulfill({ response, json: data });
});
await page.route("**/api/v1/goal-conversations/*/draft", async (route) => {
  if (!loseDraftResponse || route.request().method() !== "PATCH")
    return route.fallback();
  loseDraftResponse = false;
  await route.fetch({ url: testApiUrl(route.request().url()) });
  await route.abort("failed");
});
try {
  await page.goto(process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173/");
  await button("账号空间").click();
  await button("注册").click();
  await input("账号").fill("draftreview_" + Date.now());
  await input("密码").fill("Synthetic-password-2026");
  await button("创建账号").click();
  await page
    .locator(".account-empty")
    .getByRole("button", { name: "创建学习目标", exact: true })
    .click();
  await input("学习目标").fill(spec.title);
  await input("目标用途").fill("制作私人相册");
  await input("想学什么，或补充你的回答").fill("合成UI建议验收");
  await button("发送并保存").click();
  const panel = page.getByRole("region", {
    name: "逐项审阅目标建议",
    exact: true,
  });
  await panel.waitFor();
  await mkdir(out, { recursive: true });
  await panel.screenshot({ path: out + "/suggestions-game.png" });
  assert.ok(await button("采纳所选建议").isDisabled());
  assert.equal(await input("目标领域").inputValue(), "");
  assert.ok(await button("确认目标").isDisabled());
  const first = (await read("/goal-conversations"))[0];
  const path = "/goal-conversations/" + first.conversation_id;
  assert.deepEqual(first.draft_spec, {
    title: spec.title,
    purpose: "制作私人相册",
  });
  passed("模型建议仅展示，无默认选择，不写回草稿或正式目标");
  await input("采纳建议：目标领域").check();
  await button("采纳所选建议").click();
  assert.equal(await input("目标领域").inputValue(), "摄影");
  assert.equal(await input("目标用途").inputValue(), "制作私人相册");
  assert.equal(await input("已有基础").inputValue(), "");
  assert.deepEqual((await read(path)).draft_spec, first.draft_spec);
  await input("想学什么，或补充你的回答").fill("这段回答尚未发送");
  await button("保存草稿").click();
  await page
    .getByText("草稿已保存，没有新增对话；未发送的内容保留。", { exact: true })
    .waitFor();
  const saved = await read(path);
  assert.equal(saved.conversation_version, 2);
  assert.equal(saved.turns.length, 1);
  assert.equal(saved.draft_spec.domain, "摄影");
  assert.equal(
    await input("想学什么，或补充你的回答").inputValue(),
    "这段回答尚未发送",
  );
  assert.equal((await read("/goals")).length, 0);
  assert.equal((await read("/learner-events")).items.length, 0);
  passed("逐项采纳只更新选中字段；独立保存增版本、不增轮次，保留未发送回答");

  await input("目标用途").fill("合成草稿响应丢失说明");
  loseDraftResponse = true;
  await button("保存草稿").click();
  await button("重试保存").waitFor();
  assert.ok(await input("目标用途").isDisabled());
  assert.ok(await button("新的交流").isDisabled());
  await button("重试保存").click();
  await page.locator(".goal-conversation-error").waitFor({ state: "hidden" });
  assert.equal((await read(path)).conversation_version, 3);
  assert.equal((await read(path)).turns.length, 1);
  passed("草稿已落库但响应丢失时冻结输入，同键重试不再加版本");
  await button("关闭弹窗").click();
  await page.reload();
  await page
    .locator(".account-empty")
    .getByRole("button", { name: "创建学习目标", exact: true })
    .click();
  await page
    .locator(`[data-conversation-id="${first.conversation_id}"]`)
    .click();
  assert.equal(await input("目标用途").inputValue(), "合成草稿响应丢失说明");
  assert.equal(await page.locator(".goal-conversation-turn").count(), 1);
  passed("已保存草稿独立刷新恢复，历史对话不被重写");

  await page.evaluate(
    async ({ path, version }) => {
      const auth = await (await fetch("/api/v1/auth/session")).json();
      const r = await fetch("/api/v1" + path + "/draft", {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": auth.csrf_token,
          "Idempotency-Key": crypto.randomUUID(),
        },
        body: JSON.stringify({
          base_conversation_version: version,
          draft_spec: { title: "服务器摄影目标" },
        }),
      });
      if (!r.ok) throw new Error("Remote setup failed");
    },
    { path, version: 3 },
  );
  await input("目标领域").fill("本地影像领域");
  await button("保存草稿").click();
  await button("读取最新交流").click();
  await page.getByText("另一窗口已保存的字段", { exact: true }).waitFor();
  assert.equal(await input("目标领域").inputValue(), "本地影像领域");
  await input("采纳建议：学习目标").check();
  await button("采纳所选建议").click();
  assert.equal(await input("学习目标").inputValue(), "服务器摄影目标");
  assert.equal(await input("目标领域").inputValue(), "本地影像领域");
  await button("保存草稿").click();
  await page
    .getByText("草稿已保存，没有新增对话；未发送的内容保留。", { exact: true })
    .waitFor();
  assert.equal((await read(path)).conversation_version, 5);
  passed("旧窗口保存被拒，读取最新后逐项同步并保留本地改动");

  for (const [label, value] of Object.entries({
    目标用途: spec.purpose,
    已有基础: "零基础",
    包含的内容: "曝光、构图",
    暂不学习的内容: "商业棚拍",
    完成标准与边界备注: spec.boundary.notes,
    讲解偏好: spec.explanation_preference,
  }))
    await input(label).fill(value);
  await input("希望达到的深度").selectOption("application");
  await button("保存草稿").click();
  await page.locator(".goal-conversation-review").waitFor();
  await input("已有基础").fill("");
  await button("保存草稿").click();
  await page.locator(".goal-conversation-review").waitFor({ state: "hidden" });
  assert.equal((await read(path)).draft_spec.current_level, "");
  assert.equal((await read(path)).turns.length, 1);
  await input("已有基础").fill("零基础");
  await button("保存草稿").click();
  await page.locator(".goal-conversation-review").waitFor();
  assert.equal((await read("/goals")).length, 0);
  passed(
    "清空已有字段保持未知，不复活旧模型建议；完整草稿保存也不自动创建目标",
  );

  await mkdir(out, { recursive: true });
  for (const theme of ["game", "water", "galaxy", "cosmos"]) {
    await button("关闭弹窗").click();
    await page
      .getByRole("combobox", { name: "界面主题", exact: true })
      .selectOption(theme);
    await page.waitForFunction(
      () => !document.documentElement.dataset.themeSwitching,
    );
    await page
      .locator(".account-empty")
      .getByRole("button", { name: "创建学习目标", exact: true })
      .click();
    await page
      .locator(`[data-conversation-id="${first.conversation_id}"]`)
      .click();
    await page.locator(".goal-conversation-review").waitFor();
    await page.screenshot({ path: out + "/draft-review-" + theme + ".png" });
  }
  await page.setViewportSize({ width: 390, height: 844 });
  assert.ok(
    await page
      .getByRole("dialog")
      .evaluate((e) => e.getBoundingClientRect().right <= innerWidth),
  );
  await page.screenshot({ path: out + "/draft-review-mobile.png" });
  await page
    .getByLabel("我已核对这份确认稿，同意创建目标", { exact: true })
    .check();
  await button("确认目标").click();
  await page.getByRole("dialog").waitFor({ state: "hidden" });
  const goals = await read("/goals");
  assert.equal(goals.length, 1);
  assert.equal(goals[0].spec.title, "服务器摄影目标");
  assert.equal(goals[0].spec.domain, "本地影像领域");
  assert.equal((await read("/learner-events")).items.length, 0);
  assert.deepEqual(errors, []);
  passed("四主题/手机确认已保存草稿，显式创建且不写能力事件");
  await writeFile(
    out + "/browser.json",
    JSON.stringify(
      { results, errors, model_fixture: true, external_calls: 0 },
      null,
      2,
    ),
  );
} catch (error) {
  await mkdir(out, { recursive: true });
  await page.screenshot({ path: out + "/failure.png" });
  await writeFile(out + "/failure.txt", String(error));
  throw error;
} finally {
  await browser.close();
}
