import assert from "node:assert/strict";
import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";
const browser = await chromium.launch({
  executablePath:
    process.env.SKILLSMAP_BROWSER_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } }),
  errors = [],
  results = [];
// This visual/mock regression must never consume locally configured provider credits.
await page.route("**/api/v1/ai/status", (route) =>
  route.fulfill({
    json: {
      enabled: false,
      text_ready: false,
      vision_ready: false,
      search_ready: false,
      text_model: "glm-4.7-flash",
      vision_model: "glm-4.6v-flash",
      search_depth: "basic",
    },
  }),
);
page.on("pageerror", (e) => errors.push(e.message));
const out = "../../artifacts/reports/web-prototype";
await mkdir(out + "/screenshots", { recursive: true });
const url = process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173";
const read = () =>
  page.evaluate(() =>
    JSON.parse(localStorage.getItem("skillsmap.prototype.v1")),
  );
const settled = () =>
  page.waitForFunction(() => !document.documentElement.dataset.themeSwitching);
const select = async (id) => {
  await page
    .getByRole("combobox", { name: "界面主题", exact: true })
    .selectOption(id);
  await settled();
};
try {
  await page.goto(url);
  await page.locator(".react-flow__node").first().waitFor();
  const before = await read();
  const exportBox = await page
    .getByRole("button", { name: "导出", exact: true })
    .boundingBox();
  await page
    .getByRole("combobox", { name: "界面主题", exact: true })
    .selectOption("cosmos");
  await page.waitForFunction(
    () => document.documentElement.dataset.themeSwitching === "true",
  );
  assert(await page.locator(".theme-app").evaluate((el) => el.inert));
  await page.mouse.click(
    exportBox.x + exportBox.width / 2,
    exportBox.y + exportBox.height / 2,
  );
  await page.keyboard.press("Tab");
  assert.equal(await page.getByRole("dialog").count(), 0);
  await page.waitForTimeout(400);
  await page.screenshot({ path: out + "/screenshots/theme-wipe-midpoint.png" });
  await settled();
  await page.locator(".particle-galaxy canvas").first().waitFor();
  assert.equal(await page.locator(".game-header").count(), 1);
  assert.deepEqual(await read(), before);
  results.push("星系真实渲染接入、过渡期间鼠标/键盘锁定且业务数据保留");
  await page.waitForTimeout(400);
  await page.screenshot({ path: out + "/screenshots/cosmos-desktop.png" });
  const anchors = [];
  for (const id of ["game", "water", "galaxy", "cosmos"]) {
    await select(id);
    const box = await page
      .getByRole("combobox", { name: "界面主题", exact: true })
      .boundingBox();
    anchors.push({ x: box.x, y: box.y, width: box.width });
    assert.deepEqual(await read(), before);
  }
  for (const box of anchors) {
    assert(Math.abs(box.x - anchors[0].x) < 2);
    assert(Math.abs(box.y - anchors[0].y) < 2);
    assert(Math.abs(box.width - anchors[0].width) < 2);
  }
  results.push("四主题切换按钮固定同一位置、图和学习记录不变");
  if (!(await page.locator(".agent-pane").isVisible()))
    await page
      .getByRole("button", { name: "与 AI 一起规划", exact: true }).first()
      .click();
  await page.locator(".agent-pane").waitFor();
  await page.waitForTimeout(400);
  let panel = await page.locator(".agent-pane").boundingBox();
  assert(Math.abs(panel.width - 800) < 3);
  let map = await page.locator(".map-region>.react-flow").boundingBox();
  assert(map.x + map.width <= panel.x);
  assert.equal(await page.locator(".detail-panel").count(), 0);
  await page.screenshot({
    path: out + "/screenshots/agent-cosmos-half-screen.png",
  });
  results.push("Agent 默认半屏，地图分开呈现，节点详情不抢占空间");
  const handle = page.getByRole("separator", { name: "调整 AI 对话宽度" }),
    grip = await handle.boundingBox();
  await page.mouse.move(grip.x + grip.width / 2, grip.y + grip.height / 2);
  await page.mouse.down();
  await page.mouse.move(grip.x - 140, grip.y + grip.height / 2, { steps: 8 });
  await page.mouse.up();
  panel = await page.locator(".agent-pane").boundingBox();
  assert(panel.width > 900);
  await handle.focus();
  await page.keyboard.press("ArrowRight");
  const after = await page.locator(".agent-pane").boundingBox();
  assert(after.width < panel.width - 30);
  const savedWidth = after.width;
  await page.reload();
  await page.locator(".react-flow__node").first().waitFor();
  if (!(await page.locator(".agent-pane").isVisible()))
    await page
      .getByRole("button", { name: "与 AI 一起规划", exact: true }).first()
      .click();
  assert(
    Math.abs(
      (await page.locator(".agent-pane").boundingBox()).width - savedWidth,
    ) < 3,
  );
  await page.getByRole("button", { name: "关闭 AI 对话", exact: true }).click();
  if (!(await page.locator(".agent-pane").isVisible()))
    await page
      .getByRole("button", { name: "与 AI 一起规划", exact: true }).first()
      .click();
  assert(
    Math.abs(
      (await page.locator(".agent-pane").boundingBox()).width - savedWidth,
    ) < 3,
  );
  await page.getByLabel("对话选项", {exact:true}).click();
  await page.getByRole("button", { name: "恢复半屏宽度", exact: true }).click();
  assert(
    Math.abs((await page.locator(".agent-pane").boundingBox()).width - 800) < 3,
  );
  results.push("拖动及键盘调宽、刷新和关闭重开保留宽度、恢复半屏正常");
  await page.getByLabel("对话选项", {exact:true}).click();
  await page.locator(".agent-preferences summary").click();
  await page.getByLabel("自定义讲解方式").fill("用游戏关卡解释");
  await page
    .getByRole("textbox", { name: "向 AI 提问" })
    .fill("我应该先学什么？");
  await page.keyboard.press("Enter");
  await page.locator(".chat-bubble.assistant").waitFor();
  assert.match(
    await page.locator(".chat-bubble.assistant").innerText(),
    /游戏关卡/,
  );
  await select("water");
  assert.equal(await page.locator(".chat-bubble.assistant").count(), 1);
  assert.deepEqual(await read(), before);
  results.push("Enter 发送和讲解偏好正常，切换主题保留对话与学习数据");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(100);
  panel = await page.locator(".agent-pane").boundingBox();
  assert(panel.width >= 389 && panel.x === 0);
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  assert.equal(await handle.isVisible(), false);
  await page.screenshot({ path: out + "/screenshots/agent-mobile.png" });
  await page.getByRole("button", { name: "关闭 AI 对话", exact: true }).click();
  await select("cosmos");
  await page.locator(".particle-galaxy canvas").first().waitFor();
  await page.screenshot({ path: out + "/screenshots/cosmos-mobile.png" });
  results.push("手机 Agent 全屏可关闭，四主题入口与星系保留可用布局");
  const fallback = await browser.newPage({
    viewport: { width: 1400, height: 950 },
  });
  fallback.on("pageerror", (e) => errors.push(e.message));
  await fallback.addInitScript(() => {
    document.startViewTransition = undefined;
    const get = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (type, ...args) {
      if (
        type === "webgl" ||
        type === "webgl2" ||
        type === "experimental-webgl"
      )
        return null;
      return get.call(this, type, ...args);
    };
    localStorage.setItem("skillsmap.ui.theme.v1", "cosmos");
  });
  await fallback.goto(url);
  await fallback.locator(".particle-galaxy canvas").nth(1).waitFor();
  assert(await fallback.locator(".particle-galaxy canvas").nth(1).isVisible());
  await fallback
    .getByRole("combobox", { name: "界面主题", exact: true })
    .selectOption("game");
  await fallback.locator(".curtain-cover").waitFor();
  await fallback.waitForFunction(
    () => !document.documentElement.dataset.themeSwitching,
  );
  assert.equal(
    await fallback.locator("html").getAttribute("data-theme"),
    "game",
  );
  await fallback.close();
  results.push(
    "无 WebGL 使用 Canvas 降级，无 View Transition 使用锁定幕布过渡",
  );
  await page.emulateMedia({ reducedMotion: "reduce" });
  await select("game");
  assert.equal(await page.locator(".theme-transition-lock").count(), 0);
  assert.deepEqual(errors, []);
  results.push("减少动效不播放横扫、结束恢复操作、无浏览器运行错误");
  await writeFile(
    out + "/theme-agent-results.json",
    JSON.stringify({ results, errors }, null, 2),
  );
  console.log(results.join("\n"));
} finally {
  await browser.close();
}
