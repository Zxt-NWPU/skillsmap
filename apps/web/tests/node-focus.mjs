import assert from "node:assert/strict";
import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";

const out = `../../artifacts/reports/node-focus-${new Date().toISOString().replace(/[-:.]/g, "")}`;
await mkdir(out, { recursive: true });
const browser = await chromium.launch({
  executablePath:
    process.env.SKILLSMAP_BROWSER_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const page = await browser.newPage({
  viewport: { width: 1600, height: 1000 },
  reducedMotion: "no-preference",
});
const errors = [],
  writes = [],
  results = [],
  samples = [];
page.on("pageerror", (error) => errors.push(error.message));
await page.addInitScript(() => {
  localStorage.setItem("skillsmap.ui.data-mode.v1", "guest");
  localStorage.setItem("skillsmap.ui.map-performance.v1", "full");
});
await page.route("**/api/v1/**", (route) => {
  if (route.request().method() !== "GET") writes.push(route.request().method());
  return route.fulfill({
    json: {
      user: null,
      csrf_token: "synthetic-node-focus",
      algorithm_mode: "mock",
    },
  });
});
const inspect = () => {
  const orb = document.querySelector(".skill-node.active .node-orb");
  const surface = document.querySelector(".map-region > .react-flow");
  if (!orb || !surface) return null;
  const bounds = surface.getBoundingClientRect(),
    a = orb.getBoundingClientRect();
  let left = Math.max(bounds.left, 0),
    right = Math.min(bounds.right, innerWidth),
    top = Math.max(bounds.top, 0),
    bottom = Math.min(bounds.bottom, innerHeight);
  const panel = document.querySelector(".detail-panel");
  if (innerWidth <= 760 && panel) {
    const b = panel.getBoundingClientRect();
    bottom = Math.min(bottom, b.top - 12);
  }
  let mark = null;
  const emblem = document.querySelector(".game-focus-anchor");
  const seal = document.querySelector(".theme-seal");
  const galaxy = document.querySelector(".particle-galaxy[data-center-x]");
  if (emblem) {
    const b = emblem.getBoundingClientRect();
    mark = { x: b.x, y: b.y };
  } else if (seal) {
    const b = seal.getBoundingClientRect();
    mark = { x: b.x + b.width / 2, y: b.y + b.height / 2 };
  } else if (galaxy) {
    const b = galaxy.getBoundingClientRect();
    mark = {
      x: b.x + Number(galaxy.dataset.centerX) * b.width,
      y: b.y + Number(galaxy.dataset.centerY) * b.height,
    };
  }
  const matrix = new DOMMatrixReadOnly(
    document.querySelector(".react-flow__viewport").style.transform,
  );
  return {
    dx: a.x + a.width / 2 - (left + right) / 2,
    dy: a.y + a.height / 2 - (top + bottom) / 2,
    backgroundDrift: mark
      ? Math.hypot(mark.x - a.x - a.width / 2, mark.y - a.y - a.height / 2)
      : 0,
    zoom: matrix.a,
    tx: matrix.e,
    ty: matrix.f,
    visibleWidth: right - left,
    visibleHeight: bottom - top,
  };
};
const centred = async (label) => {
  try {
    await page.waitForFunction(
      (inspect) => {
        const s = (0, eval)("(" + inspect + ")")();
        return (
          s && Math.abs(s.dx) < 2 && Math.abs(s.dy) < 2 && s.backgroundDrift < 2
        );
      },
      inspect.toString(),
      { timeout: 7000 },
    );
  } catch (error) {
    const state = await page.evaluate(inspect);
    await page.screenshot({ path: `${out}/failed-${label}.png` });
    await writeFile(
      `${out}/failed-${label}.json`,
      JSON.stringify({ label, state, errors, samples }, null, 2),
    );
    throw new Error(`Not centred at ${label}: ${JSON.stringify(state)}`, {
      cause: error,
    });
  }
  samples.push({ label, ...(await page.evaluate(inspect)) });
};
const node = (name) =>
  page.getByRole("button", { name: "查看节点 " + name, exact: true });
const closeDetails = async () => {
  const close = page.getByRole("button", { name: "收起节点详情", exact: true });
  if (await close.isVisible()) await close.click();
};
try {
  await page.goto(process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173/");
  await page.locator(".react-flow__node").first().waitFor();
  const before = await page.evaluate(() =>
    localStorage.getItem("skillsmap.prototype.v1"),
  );
  for (const theme of ["game", "water", "galaxy", "cosmos", "lumen"]) {
    await page.getByLabel("界面主题", { exact: true }).selectOption(theme);
    await page.waitForFunction(
      () => !document.documentElement.dataset.themeSwitching,
    );
    const scale = (await page.evaluate(inspect)).zoom;
    await node("Transformer").click();
    await centred(theme + "-click");
    assert(
      Math.abs((await page.evaluate(inspect)).zoom - scale) < 0.001,
      "Click must preserve zoom",
    );
    await node("深度学习").focus();
    await page.keyboard.press("Enter");
    await node("机器学习").focus();
    await page.keyboard.press("Enter");
    await centred(theme + "-latest-intent");
    await page.screenshot({ path: `${out}/${theme}-focused.png` });
    await closeDetails();
    await centred(theme + "-detail-closed");
    if (theme === "water" || theme === "galaxy") {
      // Sample both extremes rather than occasionally passing as the floating
      // orb crosses its layout centre. Advancing time must not move the focus.
      for (const progress of [0, 0.5]) {
        await node("机器学习").evaluate((button, progress) => {
          for (const animation of button.querySelector(".node-orb").getAnimations()) {
            if (animation.animationName !== "node-buoy") continue;
            const timing = animation.effect.getTiming();
            animation.pause();
            animation.currentTime = Number(timing.duration) * (1 + progress) + timing.delay;
          }
        }, progress);
        await centred(`${theme}-buoy-${progress}`);
      }
      assert(
        await node("深度学习").evaluate((button) =>
          button.querySelector(".node-orb").getAnimations().some((animation) =>
            animation.animationName === "node-buoy" && animation.playState === "running")),
        "Unselected nodes retain their floating decoration",
      );
    }
    const pane = await page.locator(".react-flow__pane").boundingBox();
    await page.mouse.move(pane.x + 12, pane.y + 12);
    await page.mouse.down();
    await page.mouse.move(pane.x + 100, pane.y + 65, { steps: 8 });
    await page.mouse.up();
    const afterPan = await page.evaluate(inspect);
    assert(Math.abs(afterPan.dx) > 30);
    await page.waitForTimeout(750);
    const idle = await page.evaluate(inspect);
    assert(
      Math.abs(idle.tx - afterPan.tx) < 1,
      "Manual pan must not be recentered",
    );
    assert(
      idle.backgroundDrift < 2,
      "Backdrop must follow a node even away from centre",
    );
    await node("机器学习").click();
    await centred(theme + "-repeat-click");
    await page
      .getByRole("button", { name: "与 AI 一起规划", exact: true })
      .first()
      .click();
    await centred(theme + "-chat");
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
    await centred(theme + "-split");
    await page
      .getByRole("button", { name: "关闭 AI 对话", exact: true })
      .click();
    await centred(theme + "-chat-closed");
    await page.getByRole("button", { name: "层级结构", exact: true }).click();
    await centred(theme + "-hierarchy");
    assert.equal(await page.locator(".react-flow__node.draggable").count(), 0);
    await page.getByRole("button", { name: "探索地图", exact: true }).click();
    await centred(theme + "-map-restored");
    results.push(
      `${theme}：单击/连续意图/重复点击/详情与聊天布局/层级切换居中，缩放不变；手动平移不被抢回且背景跟随`,
    );
  }
  await page.getByLabel("界面主题", { exact: true }).selectOption("game");
  await page.waitForFunction(
    () => !document.documentElement.dataset.themeSwitching,
  );
  await page.emulateMedia({ reducedMotion: "reduce" });
  await node("Transformer").click();
  await centred("reduced-motion");
  results.push("减少动态时节点直接居中，图与学习记录保持不变");
  await page.setViewportSize({ width: 390, height: 844 });
  await node("机器学习").click();
  await centred("mobile-sheet");
  assert(
    (await page.evaluate(inspect)).visibleHeight > 90,
    "Mobile focus must remain visible above the sheet",
  );
  await page.screenshot({ path: `${out}/mobile-focused.png` });
  results.push("手机节点避让底部详情，在剩余可见地图中居中，无横向溢出");
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  assert.equal(
    await page.evaluate(() => localStorage.getItem("skillsmap.prototype.v1")),
    before,
  );
  assert.deepEqual(errors, []);
  assert.deepEqual(writes, []);
  await writeFile(
    out + "/results.json",
    JSON.stringify({ results, samples, errors, writes }, null, 2),
  );
  console.log(results.join("\n"));
  console.log("REPORT " + out);
} finally {
  await browser.close();
}
