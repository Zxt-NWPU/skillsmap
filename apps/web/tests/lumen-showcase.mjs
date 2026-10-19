import assert from "node:assert/strict";
import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";

const out =
  process.env.SKILLSMAP_LUMEN_REPORT ||
  `../../artifacts/reports/lumen-showcase-${new Date().toISOString().replace(/[-:.]/g, "")}`;
await mkdir(out, { recursive: true });
const browser = await chromium.launch({
  executablePath:
    process.env.SKILLSMAP_BROWSER_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const errors = [],
  writes = [],
  results = [],
  samples = [];
const url = process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173/";
async function fixture({
  quality = "full",
  reducedMotion = "no-preference",
  data,
  fallback = false,
} = {}) {
  const context = await browser.newContext({
    viewport: { width: 1920, height: 1080 },
    reducedMotion,
  });
  await context.addInitScript(
    ({ quality, data, fallback }) => {
      localStorage.setItem("skillsmap.ui.data-mode.v1", "guest");
      localStorage.setItem("skillsmap.ui.theme.v1", "lumen");
      localStorage.setItem("skillsmap.ui.map-performance.v1", quality);
      if (data)
        localStorage.setItem("skillsmap.prototype.v1", JSON.stringify(data));
      if (fallback) {
        const original = HTMLCanvasElement.prototype.getContext;
        HTMLCanvasElement.prototype.getContext = function (...args) {
          return this.classList.contains("lumen-light-field")
            ? null
            : original.apply(this, args);
        };
      }
    },
    { quality, data, fallback },
  );
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  page.on("pageerror", (error) => errors.push(error.message));
  await page.route("**/api/v1/**", (route) => {
    if (route.request().method() !== "GET")
      writes.push(
        route.request().method() +
          " " +
          new URL(route.request().url()).pathname,
      );
    return route.fulfill({
      json: {
        user: null,
        csrf_token: "synthetic-lumen",
        algorithm_mode: "mock",
      },
    });
  });
  await page.goto(url);
  await page.locator(".react-flow__node").first().waitFor();
  await page.locator(".lumen-focus-anchor").waitFor({ state: "attached" });
  return { context, page };
}
async function aligned(page, label) {
  await page.waitForTimeout(750);
  const value = await page.evaluate(() => {
    const field = document.querySelector(".lumen-atmosphere"),
      anchor = document.querySelector(".lumen-focus-anchor");
    const orb = document.querySelector(
      `.react-flow__node[data-id="${CSS.escape(field.dataset.focusNode)}"] .node-orb`,
    );
    const a = anchor.getBoundingClientRect(),
      b = orb.getBoundingClientRect();
    return {
      drift: Math.hypot(a.x - b.x - b.width / 2, a.y - b.y - b.height / 2),
      node: field.dataset.focusNode,
    };
  });
  samples.push({ label, ...value });
  assert(value.drift < 2, `${label} focus drift ${value.drift}`);
  if (["focus", "mobile-focus"].includes(label)) {
    const distance = await page.evaluate(() => {
      const orb = document
        .querySelector(".skill-node.active .node-orb")
        .getBoundingClientRect();
      const surface = document
        .querySelector(".map-region > .react-flow")
        .getBoundingClientRect();
      const panel = document
        .querySelector(".detail-panel")
        ?.getBoundingClientRect();
      const bottom = Math.min(
        surface.bottom,
        innerHeight,
        innerWidth <= 760 && panel ? panel.top - 12 : Infinity,
      );
      return Math.hypot(
        orb.x +
          orb.width / 2 -
          (Math.max(0, surface.left) + Math.min(innerWidth, surface.right)) / 2,
        orb.y + orb.height / 2 - (Math.max(0, surface.top) + bottom) / 2,
      );
    });
    samples.push({ label: label + "-visible-centre", distance });
    assert(
      distance < 3,
      label + " must centre in the visible map: " + distance,
    );
  }
}
const closeDetail = async (page) => {
  const button = page.getByRole("button", {
    name: "收起节点详情",
    exact: true,
  });
  if (await button.isVisible()) await button.click();
};
async function still(page, label) {
  await page.waitForTimeout(200);
  const before = await page
    .locator(".lumen-atmosphere")
    .getAttribute("data-frames");
  await page.waitForTimeout(420);
  assert.equal(
    await page.locator(".lumen-atmosphere").getAttribute("data-frames"),
    before,
    label + " must not animate Canvas",
  );
  assert.equal(
    await page.locator(".lumen-atmosphere").getAttribute("data-motion"),
    "still",
  );
  assert.equal(
    await page
      .locator(".lumen-engraving")
      .evaluate((el) => getComputedStyle(el).animationName),
    "none",
  );
  assert.equal(await page.locator("animateMotion").count(), 0);
}
try {
  const { context, page } = await fixture();
  const original = await page.evaluate(() =>
    JSON.parse(localStorage.getItem("skillsmap.prototype.v1")),
  );
  const options = await page
    .getByRole("combobox", { name: "界面主题", exact: true })
    .locator("option")
    .evaluateAll((els) => els.map((el) => el.value));
  assert.deepEqual(
    new Set(options),
    new Set(["game", "water", "galaxy", "cosmos", "lumen"]),
  );
  await page.getByRole("button", { name: "查看全图", exact: true }).click();
  await aligned(page, "full-map");
  await page.screenshot({ path: `${out}/01-full-map.png` });
  await page
    .getByRole("button", { name: "查看节点 Transformer", exact: true })
    .click();
  await aligned(page, "focus");
  const circular = await page
    .locator(".skill-node.goal .node-orb")
    .evaluate((el) => {
      const b = el.getBoundingClientRect();
      return {
        width: b.width,
        height: b.height,
        radius: getComputedStyle(el).borderRadius,
      };
    });
  assert(
    Math.abs(circular.width - circular.height) < 0.1,
    "goal must remain circular",
  );
  assert.equal(circular.radius, "50%");
  assert.equal(
    await page
      .locator(".detail-panel .theme-frame")
      .evaluate((el) => getComputedStyle(el).display),
    "none",
  );
  assert.equal(
    await page
      .locator(".skill-node.active strong")
      .evaluate((el) => parseFloat(getComputedStyle(el).fontSize)),
    18,
  );
  await page.keyboard.press("Tab");
  const selectedButton = page.getByRole("button", {
    name: "查看节点 Transformer",
    exact: true,
  });
  await selectedButton.focus();
  assert(await selectedButton.evaluate((el) => el.matches(":focus-visible")));
  assert.notEqual(
    await page
      .locator(".skill-node.active .node-orb")
      .evaluate((el) => getComputedStyle(el).outlineStyle),
    "none",
  );
  await page.mouse.move(60, 100);
  await page.screenshot({ path: `${out}/02-focused-map.png` });
  results.push("第五主题自动注册；目标圆形、字体、详情表面和键盘焦点通过");

  await page.evaluate(() => {
    window.__lumenSamples = [];
    const sample = () => {
      const field = document.querySelector(".lumen-atmosphere"),
        anchor = document.querySelector(".lumen-focus-anchor");
      const orb =
        field &&
        document.querySelector(
          `.react-flow__node[data-id="${CSS.escape(field.dataset.focusNode)}"] .node-orb`,
        );
      if (orb && anchor) {
        const a = anchor.getBoundingClientRect(),
          b = orb.getBoundingClientRect();
        window.__lumenSamples.push(
          Math.hypot(a.x - b.x - b.width / 2, a.y - b.y - b.height / 2),
        );
      }
      window.__lumenFrame = requestAnimationFrame(sample);
    };
    sample();
  });
  await page.getByRole("button", { name: "放大地图", exact: true }).click();
  await aligned(page, "zoom");
  await closeDetail(page);
  await aligned(page, "close-detail");
  const pane = await page.locator(".react-flow__pane").boundingBox();
  await page.mouse.move(pane.x + 25, pane.y + 25);
  await page.mouse.down();
  await page.mouse.move(pane.x + 105, pane.y + 85, { steps: 12 });
  await page.mouse.up();
  await aligned(page, "pan");
  await page
    .getByRole("button", { name: "与 AI 一起规划", exact: true })
    .first()
    .click();
  await aligned(page, "agent-open");
  const handle = await page.locator(".agent-resizer").boundingBox();
  await page.mouse.move(
    handle.x + handle.width / 2,
    handle.y + handle.height / 2,
  );
  await page.mouse.down();
  await page.mouse.move(handle.x + 100, handle.y + handle.height / 2, {
    steps: 12,
  });
  await page.mouse.up();
  await aligned(page, "agent-resize");
  await page.screenshot({ path: `${out}/03-agent.png` });
  await page.getByRole("button", { name: "关闭 AI 对话", exact: true }).click();
  await page.getByRole("button", { name: "层级结构", exact: true }).click();
  await aligned(page, "hierarchy");
  assert.equal(
    await page
      .getByRole("button", { name: "调整节点布局", exact: true })
      .count(),
    0,
  );
  assert.equal(await page.locator(".react-flow__node.draggable").count(), 0);
  await page.screenshot({ path: `${out}/04-hierarchy.png` });
  const tracking = await page.evaluate(() => {
    cancelAnimationFrame(window.__lumenFrame);
    return {
      frames: window.__lumenSamples.length,
      maximumDrift: Math.max(...window.__lumenSamples),
    };
  });
  assert(tracking.frames > 30);
  assert(tracking.maximumDrift < 2, JSON.stringify(tracking));
  samples.push({ label: "continuous-camera", ...tracking });
  results.push("连续缩放、平移、对话开关/调宽和固定层级视图：焦点误差小于2px");

  await page.getByRole("button", { name: "探索地图", exact: true }).click();
  for (const [name, filename] of [
    ["个人记忆", "05-memories"],
    ["对话管理", "06-conversations"],
  ]) {
    await page.getByRole("button", { name, exact: true }).click();
    await page.locator(".journey-heading").waitFor();
    await page.waitForTimeout(700);
    assert(
      Number(
        await page
          .locator(".journey-view")
          .evaluate((el) => getComputedStyle(el).opacity),
      ) > 0.99,
    );
    await page.screenshot({ path: `${out}/${filename}.png` });
  }
  await page.getByRole("button", { name: "技能地图", exact: true }).click();
  await page.getByRole("button", { name: "显示设置", exact: true }).click();
  assert.equal(
    await page
      .locator(".modal select")
      .first()
      .evaluate((el) => getComputedStyle(el).colorScheme),
    "dark",
  );
  await page.screenshot({ path: `${out}/07-settings.png` });
  await page.getByRole("button", { name: "关闭弹窗", exact: true }).click();
  for (const theme of ["water", "galaxy", "cosmos", "game", "lumen"]) {
    await page
      .getByRole("combobox", { name: "界面主题", exact: true })
      .selectOption(theme);
    await page.waitForFunction(
      () => !document.documentElement.dataset.themeSwitching,
    );
    assert.equal(
      await page.locator(".lumen-atmosphere").count(),
      theme === "lumen" ? 1 : 0,
    );
    const data = await page.evaluate(() =>
      JSON.parse(localStorage.getItem("skillsmap.prototype.v1")),
    );
    assert.deepEqual(data.events, original.events);
    assert.deepEqual(data.goals, original.goals);
  }
  results.push(
    "记忆/对话管理/设置已截取；五主题切换保留业务数据，旧背景正确卸载",
  );

  // Simulated visibility events are deterministic; no real tab/network state is claimed.
  await page.evaluate(() => {
    Object.defineProperty(document, "hidden", {
      configurable: true,
      get: () => true,
    });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  // The shared performance policy may replace the flowing field with a still one.
  await page.waitForTimeout(200);
  const paused = await page
    .locator(".lumen-atmosphere")
    .getAttribute("data-frames");
  await page.waitForTimeout(420);
  assert.equal(
    await page.locator(".lumen-atmosphere").getAttribute("data-frames"),
    paused,
  );
  assert(
    await page
      .locator(".lumen-atmosphere")
      .evaluate(
        (el) => el.dataset.paused === "true" || el.dataset.motion === "still",
      ),
  );
  await page.evaluate(() => {
    delete document.hidden;
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await page.waitForTimeout(700);
  assert(
    Number(
      await page.locator(".lumen-atmosphere").getAttribute("data-frames"),
    ) > Number(paused),
  );
  await page.emulateMedia({ reducedMotion: "reduce" });
  await still(page, "reduced-motion");
  await page
    .getByRole("button", { name: "查看节点 深度学习", exact: true })
    .click();
  await aligned(page, "static-focus-redraw");
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.evaluate(() => {
    localStorage.setItem("skillsmap.ui.map-performance.v1", "economy");
    window.dispatchEvent(new Event("skillsmap-map-performance"));
  });
  await page.locator('.app[data-map-quality="economy"]').waitFor();
  await still(page, "economy");
  await aligned(page, "economy-focus");
  results.push("模拟后台暂停/恢复；减少动态和节能停止持续循环，静态焦点仍更新");
  await page.setViewportSize({ width: 390, height: 844 });
  await closeDetail(page);
  await page
    .getByRole("button", { name: "查看节点 Transformer", exact: true })
    .click();
  await aligned(page, "mobile-focus");
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await page.screenshot({ path: `${out}/08-mobile.png` });
  await page
    .getByRole("button", { name: "与 AI 一起规划", exact: true })
    .first()
    .click();
  await page.locator(".agent-pane").waitFor();
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await page.screenshot({ path: `${out}/09-mobile-agent.png` });
  results.push("390px手机详情与对话无页面横向溢出");
  await context.close();

  const large = structuredClone(original),
    goal = large.goals[0],
    base = goal.skills[0];
  goal.skills = Array.from({ length: 350 }, (_, index) => ({
    ...base,
    id: `lumen-scale-${index}`,
    title: index
      ? `合成主题 ${index}`
      : "从零开始理解人工智能系统的学习目标与长期实践路径",
    kind: index > 20 ? "detail" : index ? "foundation" : "goal",
    parent: index > 20 ? "lumen-scale-1" : undefined,
    position: { x: (index % 20) * 240, y: Math.floor(index / 20) * 220 },
  }));
  goal.links = goal.skills.slice(1).map((node, index) => ({
    id: `lumen-link-${index}`,
    source: node.parent ?? node.id,
    target: node.parent ? node.id : goal.skills[0].id,
    relation: node.parent ? "composition" : "prerequisite",
    requirement: "required",
  }));
  large.goals = [goal];
  large.activeGoalId = goal.id;
  const scale = await fixture({ quality: "auto", data: large });
  await scale.page.locator('.app[data-map-quality="economy"]').waitFor();
  await still(scale.page, "350-node-auto");
  await aligned(scale.page, "350-node-auto");
  assert((await scale.page.locator(".react-flow__node").count()) < 350);
  await scale.page.screenshot({ path: `${out}/10-large-map.png` });
  await scale.context.close();
  const fallback = await fixture({ fallback: true });
  assert.equal(
    await fallback.page
      .locator(".lumen-atmosphere")
      .getAttribute("data-fallback"),
    "true",
  );
  await fallback.page
    .getByRole("button", { name: "查看节点 Transformer", exact: true })
    .click();
  await aligned(fallback.page, "canvas-unavailable");
  await fallback.page.screenshot({ path: `${out}/11-canvas-fallback.png` });
  await fallback.context.close();
  results.push("350节点合成图自动节能/裁剪；Canvas不可用时节点和焦点仍可操作");
  assert.deepEqual(errors, []);
  assert.deepEqual(writes, []);
  await writeFile(
    `${out}/results.json`,
    JSON.stringify({ results, samples, errors, writes }, null, 2),
  );
  console.log(
    JSON.stringify(
      {
        report: out,
        checks: results.length,
        continuous: tracking,
        errors,
        writes,
      },
      null,
      2,
    ),
  );
} catch (error) {
  await writeFile(
    `${out}/failure.json`,
    JSON.stringify(
      { error: String(error), results, samples, errors, writes },
      null,
      2,
    ),
  );
  throw error;
} finally {
  await browser.close();
}
