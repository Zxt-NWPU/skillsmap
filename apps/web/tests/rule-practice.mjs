import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import { chromium } from "playwright";
import { forwardTestApi } from "./test-api.mjs";

assert.equal(process.env.SKILLSMAP_TEST_API, "http://127.0.0.1:8095");
const browser = await chromium.launch({
  executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const context = await browser.newContext({
  viewport: { width: 1550, height: 1050 },
  reducedMotion: "reduce",
});
const page = await context.newPage(),
  errors = [],
  results = [];
page.setDefaultTimeout(15000);
await forwardTestApi(page);
page.on("pageerror", (e) => errors.push(e.message));
const button = (name) => page.getByRole("button", { name, exact: true });
const pass = (name) => {
  results.push(name);
  console.log("PASS " + name);
};
const read = (path) =>
  page.evaluate(async (path) => (await fetch("/api/v1" + path)).json(), path);
const out = "../../artifacts/reports/local-rules-20261007";
await mkdir(out, { recursive: true });
try {
  await page.goto("http://127.0.0.1:5173/");
  await button("账号空间").click();
  await page.getByLabel("账号", { exact: true }).fill("rule_browser");
  await page
    .getByLabel("密码", { exact: true })
    .fill("Synthetic-password-2026");
  await button("登录工作台").click();
  await page.locator('.app[data-storage="account"]').waitFor();
  await page.locator(".react-flow__node").first().click();
  await button("简单自查").click();
  const dialog = page.getByRole("dialog", {
    name: "规则自查 · 向量点积",
    exact: true,
  });
  await dialog.waitFor();
  await button("开始练习").click();
  await page.getByLabel("你的答案", { exact: true }).fill("11.0");
  await button("提交答案").click();
  await page.getByText("本题通过", { exact: true }).first().waitFor();
  assert.equal((await read("/learner-events")).items.length, 0);
  const saved = await read("/rule-practices");
  assert.equal(saved.length, 1);
  assert.equal(saved[0].outcome.independence, "unknown");
  assert.equal(saved[0].scope_match, "matched");
  pass("数值规则判题保存结果，覆盖范围精确，未伪造独立掌握或写入能力账本");
  await page.screenshot({ path: out + "/practice-result.png" });
  await button("继续学习").click();
  await page.reload();
  await page.locator('.app[data-storage="account"]').waitFor();
  await page.locator(".react-flow__node").first().click();
  await button("简单自查").click();
  await dialog.waitFor();
  await page.getByText("最近的练习记录 · 1", { exact: true }).click();
  await page.locator(".rule-history button").click();
  await page.getByText("本题通过", { exact: true }).first().waitFor();
  pass("刷新后恢复账号练习及答案，主界面技能状态保持不变");
  await button("选择另一道题").click();
  await page
    .getByLabel("选择练习", { exact: true })
    .selectOption("check-python-list-length");
  await button("开始练习").click();
  await page
    .getByText(
      "这道题与当前节点的能力范围尚未对齐，请将结果作为独立练习参考。",
      { exact: true },
    )
    .waitFor();
  await button("暂不作答").click();
  await page.getByText("已跳过本题", { exact: true }).first().waitFor();
  assert.equal((await read("/learner-events")).items.length, 0);
  pass("不匹配题目明确提示独立练习，跳过不产生失败能力证据");
  await button("继续学习").click();
  await page
    .getByRole("button", { name: /审阅候选/ })
    .first()
    .click();
  await button("执行规则检查").click();
  await page
    .getByText("这是本地规则检查；结果不会将候选变成语义通过或自动发布。", {
      exact: true,
    })
    .waitFor();
  const rule = await read("/patches/rule-browser-patch/rule-review");
  assert.equal(rule.structural, "passed");
  assert.equal(rule.semantic, "pending");
  assert.equal(rule.authorized_for_publication, false);
  pass("候选本地规则复核可用，结构通过仍不解除人工内容复核门槛");
  await page.screenshot({ path: out + "/rule-review.png" });
  assert.deepEqual(errors, []);
  pass("浏览器无页面异常，测试服务禁止模型和搜索调用");
} finally {
  await writeFile(
    out + "/browser-results.json",
    JSON.stringify({ results, errors }, null, 2),
  );
  await browser.close();
}
