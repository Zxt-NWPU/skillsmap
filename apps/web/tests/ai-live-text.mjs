import assert from "node:assert/strict";
import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";

// Explicit opt-in: at most ONE real text request, no images/search/account writes.
// Credentials are loaded by the running API only; this script never opens config.
if (process.env.SKILLSMAP_LIVE_TEXT_TEST !== "1")
  throw new Error(
    "Set SKILLSMAP_LIVE_TEXT_TEST=1 to authorize one real text call.",
  );
const url = process.env.SKILLSMAP_WEB_TEST_URL || "http://127.0.0.1:5173/";
const base = new URL(url);
assert(["127.0.0.1", "localhost"].includes(base.hostname));
assert.equal(base.protocol, "http:");
const out = new URL(
  "../../../artifacts/reports/ai-live-text-20261007/",
  import.meta.url,
);
const browser = await chromium.launch({
  executablePath:
    process.env.SKILLSMAP_BROWSER_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
const report = {
  real: true,
  started_at: new Date().toISOString(),
  attempts: 0,
  search_calls: 0,
  passed: false,
};
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
await page.route("**/*", async (route) => {
  const request = route.request(),
    target = new URL(request.url());
  if (target.origin !== base.origin) return route.abort();
  if (request.method() === "POST" && target.pathname === "/api/v1/ai/chat") {
    const payload = request.postDataJSON();
    assert.equal(payload.use_search, false);
    assert.deepEqual(payload.images, []);
    assert.equal(payload.goal_id, null);
    assert.equal(payload.node_id, null);
    if (++report.attempts > 1) return route.abort();
  } else if (!["GET", "HEAD"].includes(request.method())) return route.abort();
  return route.continue();
});
try {
  await page.goto(url);
  await page.locator(".react-flow__node").first().waitFor();
  const before = await page.evaluate(() =>
    localStorage.getItem("skillsmap.prototype.v1"),
  );
  if (!(await page.locator(".agent-pane").isVisible()))
    await page
      .getByRole("button", { name: "与 AI 一起规划", exact: true }).first()
      .click();
  const search = page.getByRole("checkbox", { name: "联网查资料" });
  await search.waitFor();
  assert.equal(await search.isChecked(), false);
  const input = page.getByRole("textbox", { name: "向 AI 提问" });
  const prompt = "请用一句简短的话解释什么是向量，不提供链接，也不搜索。";
  await input.fill(prompt);
  const reply = page.waitForResponse(
    (r) => new URL(r.url()).pathname === "/api/v1/ai/chat",
    { timeout: 65000 },
  );
  await page.getByRole("button", { name: "发送问题", exact: true }).click();
  const response = await reply;
  report.http_status = response.status();
  const data = await response.json();
  if (!response.ok()) {
    await page.getByRole("alert").filter({ hasText: data.message }).waitFor();
    assert.equal(await input.inputValue(), prompt);
    assert.equal(await page.locator(".chat-bubble.assistant").count(), 0);
    report.draft_retained = true;
    report.error_code = data.code;
    report.retryable = data.retryable;
    // Store only the published, sanitized error code; no raw upstream response.
    throw new Error("Real API request failed: " + data.code);
  }
  assert.equal(data.model, "glm-4.7-flash");
  assert.equal(data.vision_model, null);
  assert.equal(data.usage.model_calls, 1);
  assert.equal(data.usage.search_calls, 0);
  assert.equal(data.sources.length, 0);
  assert(data.answer.trim().length > 0);
  await page.locator(".chat-bubble.assistant").waitFor();
  assert(
    (
      await page.locator(".chat-bubble.assistant .markdown-answer").innerText()
    ).trim().length > 0,
  );
  assert(
    !(await page.locator(".chat-bubble.assistant > span").innerText()).includes(
      "模拟",
    ),
  );
  assert.equal(await input.inputValue(), "");
  assert.equal(await search.isChecked(), false);
  assert.equal(
    await page.evaluate(() => localStorage.getItem("skillsmap.prototype.v1")),
    before,
  );
  assert.deepEqual(errors, []);
  Object.assign(report, {
    passed: true,
    model: data.model,
    model_calls: data.usage.model_calls,
    search_calls: data.usage.search_calls,
    input_tokens: data.usage.input_tokens,
    output_tokens: data.usage.output_tokens,
    answer_characters: data.answer.length,
    prototype_unchanged: true,
  });
} finally {
  await browser.close();
  await mkdir(out, { recursive: true });
  await writeFile(
    new URL(report.started_at.replace(/[:.]/g, "-") + ".json", out),
    JSON.stringify(report, null, 2),
  );
  await writeFile(
    new URL("results.json", out),
    JSON.stringify(report, null, 2),
  );
  console.log(JSON.stringify(report));
}
