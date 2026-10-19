import assert from "node:assert/strict";
import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";

const out =
  process.env.SKILLSMAP_SHOWCASE_REPORT ||
  `../../artifacts/reports/game-showcase-${new Date().toISOString().replace(/[-:.]/g, "")}`;
await mkdir(out, { recursive: true });
const browser = await chromium.launch({
  executablePath:
    process.env.SKILLSMAP_BROWSER_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const errors = [],
  results = [],
  samples = [],
  writes = [];
const context = await browser.newContext({
  viewport: { width: 1600, height: 1000 },
  reducedMotion: "no-preference",
});
const page = await context.newPage();
page.setDefaultTimeout(15000);
page.on("pageerror", (error) => errors.push(error.message));
await page.addInitScript(() => {
  localStorage.setItem("skillsmap.ui.data-mode.v1", "guest");
  localStorage.setItem("skillsmap.ui.theme.v1", "game");
  localStorage.setItem("skillsmap.ui.map-performance.v1", "full");
});
await page.route("**/api/v1/**", (route) => {
  if (route.request().method() !== "GET")
    writes.push(
      route.request().method() + " " + new URL(route.request().url()).pathname,
    );
  return route.fulfill({
    json: {
      user: null,
      csrf_token: "synthetic-showcase",
      algorithm_mode: "mock",
    },
  });
});
const closeDetails = async () => {
  const button = page.getByRole("button", {
    name: "收起节点详情",
    exact: true,
  });
  if (await button.isVisible()) await button.click();
};
async function aligned(label, target = page) {
  await target.evaluate((label) => {
    window.__focusStage = label;
  }, label);
  await target.waitForTimeout(550);
  const sample = await target.evaluate(() => {
    const field = document.querySelector(".game-focus-field"),
      anchor = document.querySelector(".game-focus-anchor");
    const orb = document.querySelector(
      `.react-flow__node[data-id="${CSS.escape(field.dataset.focusNode)}"] .node-orb`,
    );
    const a = anchor.getBoundingClientRect(),
      b = orb.getBoundingClientRect();
    return {
      node: field.dataset.focusNode,
      dx: a.x - b.x - b.width / 2,
      dy: a.y - b.y - b.height / 2,
    };
  });
  samples.push({ label, ...sample });
  assert(
    Math.abs(sample.dx) < 2 && Math.abs(sample.dy) < 2,
    `${label}: emblem drift ${JSON.stringify(sample)}`,
  );
  return sample;
}
try {
  await page.goto(process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173/");
  await page.locator(".react-flow__node").first().waitFor();
  const original = await page.evaluate(() =>
    JSON.parse(localStorage.getItem("skillsmap.prototype.v1")),
  );
  await page
    .getByRole("button", { name: "查看节点 Transformer", exact: true })
    .click();
  await aligned("focus-node");
  await page.evaluate(() => {
    window.__focusSamples = [];
    const sample = () => {
      const field = document.querySelector(".game-focus-field"),
        anchor = document.querySelector(".game-focus-anchor");
      const orb =
        field &&
        document.querySelector(
          `.react-flow__node[data-id="${CSS.escape(field.dataset.focusNode)}"] .node-orb`,
        );
      if (orb && anchor && !document.documentElement.dataset.themeSwitching) {
        const a = anchor.getBoundingClientRect(),
          b = orb.getBoundingClientRect();
        window.__focusSamples.push({
          stage: window.__focusStage,
          drift: Math.hypot(a.x - b.x - b.width / 2, a.y - b.y - b.height / 2),
          anchor: { x: a.x, y: a.y },
          orb: { x: b.x + b.width / 2, y: b.y + b.height / 2 },
          viewport: document.querySelector(".react-flow__viewport").style
            .transform,
        });
      }
      window.__focusFrame = requestAnimationFrame(sample);
    };
    window.__focusFrame = requestAnimationFrame(sample);
  });
  await page.screenshot({ path: `${out}/01-focus.png` });
  await page.getByRole("button", { name: "放大地图", exact: true }).click();
  await aligned("zoom-in");
  await page.getByRole("button", { name: "缩小地图", exact: true }).click();
  await aligned("zoom-out");
  await closeDetails();
  await aligned("details-closed");
  const pane = await page.locator(".react-flow__pane").boundingBox();
  await page.mouse.move(pane.x + 25, pane.y + 25);
  await page.mouse.down();
  await page.mouse.move(pane.x + 110, pane.y + 85, { steps: 12 });
  await page.mouse.up();
  await aligned("pan");
  await page.getByRole("button", { name: "调整节点布局", exact: true }).click();
  const target = page.locator(".react-flow__node").filter({
    has: page.getByRole("button", {
      name: "查看节点 Transformer",
      exact: true,
    }),
  });
  const box = await target.locator(".node-orb").boundingBox();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(
    box.x + box.width / 2 + 70,
    box.y + box.height / 2 + 45,
    { steps: 12 },
  );
  await page.mouse.up();
  await page.getByRole("button", { name: "完成布局调整", exact: true }).click();
  await aligned("drag-node");
  results.push(
    "徽记在选中、缩放、平移、收起详情、节点拖动后保持图标中心对齐（误差小于2px）",
  );
  await page.getByRole("button", { name: "层级结构", exact: true }).click();
  await aligned("hierarchy");
  assert.equal(
    await page
      .getByRole("button", { name: "调整节点布局", exact: true })
      .count(),
    0,
  );
  assert.equal(await page.locator(".react-flow__node.draggable").count(), 0);
  await page.screenshot({ path: `${out}/02-hierarchy.png` });
  results.push("层级视图保持固定布局，徽记跟随同一聚焦节点");
  await page.getByRole("button", { name: "探索地图", exact: true }).click();
  await page
    .getByRole("button", { name: "与 AI 一起规划", exact: true })
    .first()
    .click();
  await aligned("chat-open");
  const resizer = page.locator(".agent-resizer");
  const handle = await resizer.boundingBox();
  await page.mouse.move(
    handle.x + handle.width / 2,
    handle.y + handle.height / 2,
  );
  await page.mouse.down();
  await page.mouse.move(handle.x + 110, handle.y + handle.height / 2, {
    steps: 12,
  });
  await page.mouse.up();
  await aligned("chat-resize");
  await page.screenshot({ path: `${out}/03-agent.png` });
  await page.getByRole("button", { name: "关闭 AI 对话", exact: true }).click();
  await aligned("chat-closed");
  const tracking = await page.evaluate(() => {
    cancelAnimationFrame(window.__focusFrame);
    return {
      frames: window.__focusSamples.length,
      maximumDrift: Math.max(...window.__focusSamples.map((s) => s.drift)),
      failures: window.__focusSamples.filter((s) => s.drift >= 2),
    };
  });
  await writeFile(
    `${out}/motion-samples.json`,
    JSON.stringify(tracking, null, 2),
  );
  assert(tracking.frames > 30);
  assert(
    tracking.maximumDrift < 2,
    `moving focus drift: ${JSON.stringify(tracking)}`,
  );
  samples.push({ label: "continuous-camera-and-drag", ...tracking });
  results.push("对话面板开关及分屏调宽后背景准确跟随，无对话或推理请求");
  for (const theme of ["water", "galaxy", "cosmos", "game"]) {
    await page.getByLabel("界面主题", { exact: true }).selectOption(theme);
    await page.waitForFunction(
      () => !document.documentElement.dataset.themeSwitching,
    );
    assert.equal(
      await page.locator(".game-focus-field").count(),
      theme === "game" ? 1 : 0,
    );
  }
  await aligned("theme-restored");
  const current = await page.evaluate(() =>
    JSON.parse(localStorage.getItem("skillsmap.prototype.v1")),
  );
  assert.deepEqual(current.events, original.events);
  assert.deepEqual(current.goals, original.goals);
  results.push("四主题可切换，展示效果仅在game启用，学习图及记录不受影响");
  const motion = await page
    .locator(".game-focus-seal")
    .evaluate((el) => getComputedStyle(el).animationName);
  assert.equal(motion, "game-seal-orbit");
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.waitForTimeout(150);
  assert.equal(
    await page
      .locator(".game-focus-seal")
      .evaluate((el) => getComputedStyle(el).animationName),
    "none",
  );
  await aligned("reduced-motion");
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.evaluate(() => {
    localStorage.setItem("skillsmap.ui.map-performance.v1", "economy");
    window.dispatchEvent(new Event("skillsmap-map-performance"));
  });
  await page.locator('.app[data-map-quality="economy"]').waitFor();
  assert.equal(
    await page
      .locator(".game-focus-seal")
      .evaluate((el) => getComputedStyle(el).animationName),
    "none",
  );
  await aligned("economy");
  results.push("完整模式有动态，减少动态及节能模式停止装饰循环，定位仍正确");
  await page.setViewportSize({ width: 390, height: 844 });
  await closeDetails();
  await aligned("mobile");
  const mobileNav = await page.evaluate(() => {
    const heading = document
      .querySelector(".game-intro h1")
      .getBoundingClientRect();
    const nav = document
      .querySelector(".game-workbench")
      .getBoundingClientRect();
    return heading.bottom <= nav.top;
  });
  assert(mobileNav, "mobile heading must not overlap navigation");
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await page.screenshot({ path: `${out}/04-mobile.png` });
  results.push("手机无横向溢出，地图焦点保持对齐");
  const largeData = structuredClone(original);
  const goal = largeData.goals[0],
    base = goal.skills[0];
  goal.skills = Array.from({ length: 350 }, (_, index) => ({
    ...base,
    id: `showcase-scale-${index}`,
    title: index ? `合成主题 ${index}` : "合成大图",
    kind: index > 20 ? "detail" : index ? "foundation" : "goal",
    parent: index > 20 ? "showcase-scale-1" : undefined,
    position: { x: (index % 20) * 240, y: Math.floor(index / 20) * 220 },
  }));
  goal.links = goal.skills
    .slice(1)
    .map((node, index) => ({
      id: `scale-link-${index}`,
    source: node.parent ?? node.id,
    target: node.parent ? node.id : goal.skills[0].id,
    relation: node.parent ? "composition" : "prerequisite",
      requirement: "required",
    }));
  largeData.goals = [goal];
  largeData.activeGoalId = goal.id;
  const largeContext = await browser.newContext({
    viewport: { width: 1600, height: 1000 },
  });
  await largeContext.addInitScript((data) => {
    localStorage.setItem("skillsmap.prototype.v1", JSON.stringify(data));
    localStorage.setItem("skillsmap.ui.map-performance.v1", "auto");
    localStorage.setItem("skillsmap.ui.theme.v1", "game");
  }, largeData);
  const largePage = await largeContext.newPage();
  largePage.on("pageerror", (error) => errors.push(error.message));
  await largePage.route("**/api/v1/**", (route) => {
    if (route.request().method() !== "GET")
      writes.push(route.request().method() + " scale request");
    return route.fulfill({
      json: {
        user: null,
        csrf_token: "synthetic-scale",
        algorithm_mode: "mock",
      },
    });
  });
  await largePage.goto(
    process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173/",
  );
  await largePage
    .locator('.app[data-map-quality="economy"] .react-flow__node')
    .first()
    .waitFor();
  await aligned("large-map-economy", largePage);
  assert.equal(await largePage.locator("animateMotion").count(), 0);
  assert.equal(
    await largePage
      .locator(".game-focus-seal")
      .evaluate((el) => getComputedStyle(el).animationName),
    "none",
  );
  assert((await largePage.locator(".react-flow__node").count()) < 350);
  await largeContext.close();
  results.push(
    "350节点合成大图自动节能、裁剪节点，背景准确定位且不运行装饰循环",
  );
  assert.deepEqual(errors, []);
  assert.deepEqual(writes, []);
  await writeFile(
    `${out}/results.json`,
    JSON.stringify({ results, samples, errors, writes }, null, 2),
  );
  console.log(results.join("\n"));
  console.log("REPORT " + out);
} finally {
  await browser.close();
}
