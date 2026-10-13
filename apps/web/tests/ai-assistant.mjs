import assert from "node:assert/strict";
import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";
import { pathToFileURL } from "node:url";
import { resolve } from "node:path";

// Browser HTTP fixtures only: no cloud keys, external requests or account database.
const nativeSearch = process.env.SKILLSMAP_TEST_SEARCH_PROVIDER === "deepseek";
const workbuddySearch = process.env.SKILLSMAP_TEST_SEARCH_PROVIDER === "workbuddy";
const searchProvider = nativeSearch ? "deepseek" : workbuddySearch ? "workbuddy" : "tavily";
const textModel = nativeSearch ? "deepseek-flash" : workbuddySearch ? "deepseek-v4.1-flash" : "glm-4.7-flash";
const visionModel = nativeSearch ? "deepseek-flash" : workbuddySearch ? "deepseek-v4.1-flash" : "glm-4.6v-flash";
const browser = await chromium.launch({
  executablePath:
    process.env.SKILLSMAP_BROWSER_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
const errors = [],
  requests = [],
  results = [];
page.on("pageerror", (e) => errors.push(e.message));
let ready = true,
  nextFailure = false,
  delay = 0;
const response = {
  answer: "合成回答：矩阵表示线性变换 [S1]。",
  model: textModel,
  vision_model: visionModel,
  sources: [
    {
      citation_id: "S1",
      source_id: `${searchProvider}-search-synthetic`,
      url: "https://example.com/reference",
      title: "合成资料来源",
      verification_status: "unverified",
      checked_at: null,
    },
  ],
  warnings: ["合成测试，不是实际模型返回。"],
  search_depth: nativeSearch ? "native" : "basic",
  search_provider: searchProvider,
  usage: {
    input_tokens: 10,
    output_tokens: 20,
    model_calls: nativeSearch ? 3 : 2,
    search_calls: 1,
    search_credits: nativeSearch || workbuddySearch ? null : 1,
  },
  execution: {max_model_calls:4,model_calls:2,steps:[
    {stage:"planning",attempt:1,status:"passed",codes:[],reasoning_text:'第一轮：核对矩阵内容。<img src="https://example.com/reasoning.png">'},
    {stage:"review",attempt:2,status:"passed",codes:[],reasoning_text:"第二轮：检查解释与资料是否一致。"},
  ]},
};
await page.route("**/api/v1/**", async (route) => {
  const path = new URL(route.request().url()).pathname;
  if (path.endsWith("/auth/session"))
    return route.fulfill({
      json: {
        user: null,
        csrf_token: "synthetic-csrf",
        algorithm_mode: "member_b_live",
      },
    });
  if (path.endsWith("/ai/status"))
    return route.fulfill({
      json: {
        enabled: ready,
        text_ready: ready,
        vision_ready: ready,
        search_ready: ready,
        provider: nativeSearch ? "deepseek" : workbuddySearch ? "workbuddy" : "glm",
        text_model: textModel,
        vision_model: visionModel,
        search_depth: nativeSearch ? "native" : "basic",
        search_provider: searchProvider,
      },
    });
  if (path.endsWith("/ai/chat")) {
    requests.push({
      body: route.request().postDataJSON(),
      csrf: route.request().headers()["x-csrf-token"],
    });
    const failure = nextFailure;
    nextFailure = false;
    if (delay) await new Promise((resolve) => setTimeout(resolve, delay));
    try {
      return await route.fulfill(
        failure
          ? {
              status: 503,
              json: {
                request_id: "synthetic",
                code: "JOB_FAILED",
                message: "合成上游故障",
                retryable: true,
                current_goal_version: null,
                current_graph_version: null,
              },
            }
          : { json: response },
      );
    } catch {
      /* Context changes explicitly abort a pending request. */
    }
    return;
  }
  return route.fulfill({
    status: 404,
    json: { code: "NOT_FOUND", message: "合成未配置接口" },
  });
});
const open = async () => {
  if (!(await page.locator(".agent-pane").isVisible()))
    await page
      .getByRole("button", { name: "与 AI 一起规划", exact: true }).first()
      .click();
};
const input = () => page.getByRole("textbox", { name: "向 AI 提问" });
const send = () => page.getByRole("button", { name: "发送问题", exact: true });
const image = async () => {
  const data = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 200;
    canvas.height = 80;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "white";
    ctx.fillRect(0, 0, 200, 80);
    ctx.fillStyle = "black";
    ctx.font = "24px sans-serif";
    ctx.fillText("A = [1 2; 3 4]", 8, 44);
    return canvas.toDataURL("image/png").split(",")[1];
  });
  return page.getByLabel("上传学习图片").setInputFiles({
    name: "test.png",
    mimeType: "image/png",
    buffer: Buffer.from(data, "base64"),
  });
};
const out = process.env.SKILLSMAP_TEST_ARTIFACT_DIR ? pathToFileURL(resolve(process.env.SKILLSMAP_TEST_ARTIFACT_DIR) + "/") : new URL(
  `../../../artifacts/reports/ai-default-search-${Date.now()}/`,
  import.meta.url,
);
try {
  await page.goto(
    process.env.SKILLSMAP_WEB_TEST_URL || "http://127.0.0.1:5173/",
  );
  await page.locator(".react-flow__node").first().waitFor();
  assert.equal(await page.locator(".agent-pane").count(), 0);
  await open();
  results.push("桌面默认地图，按需打开对话");
  const before = await page.evaluate(() =>
    localStorage.getItem("skillsmap.prototype.v1"),
  );
  // Display settings contain only presentation controls; provider readiness stays out of this dialog.
  await page.waitForFunction(() =>
    document
      .querySelector(".prototype-indicator")
      ?.textContent?.includes("AI 答疑"),
  );
  await page.getByRole("button", { name: "显示设置", exact: true }).click();
  await page.getByRole("dialog").getByLabel("地图效果").waitFor();
  assert(!/DeepSeek|WorkBuddy|GLM|学习者档案|当前能力/.test(await page.getByRole("dialog").innerText()));
  await page.getByRole("button", { name: "关闭弹窗", exact: true }).click();
  await open();
  await page.getByLabel("上传学习图片").waitFor({state:"attached"});
  assert.equal(await page.getByRole("checkbox", { name: "联网查资料" }).count(), 0);
  await image();
  await page.getByAltText("待发送的学习图片").waitFor();
  await input().fill("解释这张矩阵图片");
  await send().click();
  await page.locator(".assistant-sources summary").first().click();
  await page.getByRole("link", { name: /合成资料来源/ }).waitFor();
  assert.equal(await page.getByRole("checkbox", { name: "联网查资料" }).count(), 0);
  assert.equal(requests[0].csrf, "synthetic-csrf");
  assert.equal(requests[0].body.images.length, 1);
  assert(
    requests[0].body.images[0].data_url.startsWith("data:image/jpeg;base64,"),
  );
  assert.equal(requests[0].body.use_search, true);
  assert.equal(requests[0].body.goal_id, null);
  assert(!("model" in requests[0].body));
  assert(!("search_depth" in requests[0].body));
  assert.equal(
    await page.getByRole("link", { name: /合成资料来源/ }).getAttribute("href"),
    "https://example.com/reference",
  );
  results.push("文本/图片/联网入口发送统一后端请求、CSRF 和实际来源链接");
  if (workbuddySearch) {
    const visible = await page.locator(".agent-pane").innerText();
    assert(!/Tavily|DeepSeek\s*原生|免费搜索|0\s*credit/i.test(visible));
    assert.equal(response.search_depth, "basic");
    assert.equal(response.usage.search_credits, null);
    results.push("WorkBuddy basic 搜索来源可显示，未知额度不冒充免费或其他提供者");
  }
  const workProcess = page.locator(".agent-activity").first();
  await workProcess.locator(":scope > summary").click();
  assert.equal(await workProcess.locator(".agent-round-reasoning").count(),2);
  for (const round of await workProcess.locator('.agent-round-reasoning').all()) {
    assert.equal(await round.getAttribute('open'),null,'Completed rounds start folded');
    await round.locator('summary').click();
  }
  assert.match(await workProcess.innerText(),/第一轮：核对矩阵内容/);
  assert.match(await workProcess.innerText(),/第二轮：检查解释与资料是否一致/);
  assert.equal(await workProcess.locator("img,script,iframe").count(),0);
  await workProcess.locator(":scope > summary").click();
  results.push("逐轮推理保留真实返回文本并独立展开；HTML保持普通文本");

  nextFailure = true;
  await image();
  await page.getByAltText("待发送的学习图片").waitFor();
  await input().fill("保留这段失败草稿");
  await send().click();
  await page.getByRole("alert").filter({ hasText: "可以稍后再试" }).waitFor();
  assert.equal(await input().inputValue(), "保留这段失败草稿");
  assert.equal(requests[1].body.use_search, true);
  assert.equal(await page.getByRole("checkbox", { name: "联网查资料" }).count(), 0);
  assert.equal(await page.getByAltText("待发送的学习图片").count(), 1);
  await send().click();
  await page.waitForFunction(
    () => document.querySelectorAll(".assistant-sources").length === 2,
  );
  assert.equal(requests[2].body.history.length, 2);
  assert.equal(requests[2].body.use_search, true);
  assert.equal(await input().inputValue(), "");
  results.push("上游失败保留文本和附件，手动重试携带当前节点对话历史");

  delay = 1200;
  await image();
  await input().fill("我要保留的慢请求草稿");
  await send().click();
  await page.getByRole("button", { name: "停止", exact: true }).click();
  assert.equal(await page.getByRole("checkbox", { name: "联网查资料" }).count(), 0);
  await page.waitForFunction(() => document.querySelector(".agent-composer textarea")?.value === "我要保留的慢请求草稿");
  assert.equal(await input().inputValue(), "我要保留的慢请求草稿");
  assert.equal(await page.getByAltText("待发送的学习图片").count(), 1);
  assert.equal(await page.getByText("已停止，输入和图片已保留。", { exact: true }).count(),0);
  const answers = await page.locator(".assistant-sources").count();
  await page.waitForTimeout(1500);
  assert.equal(await page.locator(".assistant-sources").count(), answers);
  await page.getByRole("button", { name: "移除图片", exact: true }).click();
  results.push("主动停止保留文本/附件，旧回复不混入当前对话，输入可继续编辑");
  await input().fill("旧节点的慢请求");
  await send().click();
  await page.waitForFunction(
    () => document.querySelector('.agent-pane button[aria-label="停止"]'),
  );
  await page.getByRole("button", { name: "关闭 AI 对话", exact: true }).click();
  await page.locator(".react-flow__node").nth(1).click({ force: true });
  await open();
  await page.waitForTimeout(1500);
  assert.equal(await page.locator(".assistant-sources").count(), answers);
  assert.equal(await input().inputValue(), "旧节点的慢请求");
  assert.equal(await page.getByRole("checkbox", { name: "联网查资料" }).count(), 0);
  results.push(
    "搜索服务可用时默认开启，成功/失败/停止/节点切换保留选择且不自动重试",
  );
  assert((await page.locator(".assistant-message-context").count()) > 0);
  delay = 0;
  await input().fill("继续解释新节点");
  await send().click();
  await page.waitForFunction(
    (n) => document.querySelectorAll(".assistant-sources").length === n,
    answers + 1,
  );
  assert(
    requests
      .at(-1)
      .body.history.some((m) => m.content.startsWith("[讨论节点：")),
  );
  assert.equal(requests.at(-1).body.use_search, true);
  assert.equal(await page.getByRole("checkbox", { name: "联网查资料" }).count(), 0);
  await page.getByRole("button", { name: "关闭 AI 对话", exact: true }).click();
  await page.locator(".react-flow__node").first().click({ force: true });
  await open();
  assert.equal(await page.getByRole("checkbox", { name: "联网查资料" }).count(), 0);
  results.push("联网始终可用，续问携带各轮上下文");
  assert.equal(
    await page.evaluate(() => localStorage.getItem("skillsmap.prototype.v1")),
    before,
  );
  results.push("答疑不修改技能图或学习证据");
  await mkdir(out, { recursive: true });
  await page.screenshot({
    path: new URL("assistant-desktop.png", out).pathname.replace(
      /^\/(\w:)/,
      "$1",
    ),
    fullPage: true,
  });
  ready = false;
  await page.getByRole("button", { name: "关闭 AI 对话", exact: true }).click();
  await open();
  await page.waitForFunction(() => !document.querySelector(".assistant-tools"));
  assert((await page.locator(".agent-pane").innerText()).includes("演示"));
  results.push("密钥未配置时明确显示本地模拟，不冒充真实调用");
  assert.deepEqual(errors, []);
  await writeFile(
    new URL("browser-results.json", out),
    JSON.stringify(
      { synthetic: true, search_provider: searchProvider, results, errors, calls: requests.length },
      null,
      2,
    ),
  );
  for (const result of results) console.log("PASS " + result);
} finally {
  await browser.close();
}
