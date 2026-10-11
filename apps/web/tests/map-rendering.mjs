import { learningAdviceFixture } from "./learning-advice-fixture.mjs";
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { accountFixture } from "./map-performance-fixture.mjs";
const checkedAt = new Date().toISOString();
const root = "../../artifacts/reports/map-rendering-" + checkedAt.replace(/[-:.]/g, "");
await mkdir(root, { recursive: true });
const browser = await chromium.launch({
  executablePath:
    process.env.SKILLSMAP_BROWSER_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const errors = [],
  writes = [],
  results = [];
async function open(size, options = {}) {
  const fixture = accountFixture(size),
    before = JSON.stringify(fixture);
  const p = await browser.newPage({
    viewport: options.viewport ?? { width: 1600, height: 1000 },
    reducedMotion: options.reduced ? "reduce" : "no-preference",
  });
  p.setDefaultTimeout(25000);
  p.on("pageerror", (e) => errors.push(e.message));
  await p.addInitScript(
    ({ mode, low }) => {
      localStorage.setItem("skillsmap.ui.data-mode.v1", "account");
      localStorage.setItem("skillsmap.ui.theme.v1", "game");
      // Only initialize a new context; reload must retain the actual saved choice.
      if (!localStorage.getItem("skillsmap.ui.map-performance.v1"))
        localStorage.setItem("skillsmap.ui.map-performance.v1", mode);
      if (low)
        Object.defineProperty(navigator, "hardwareConcurrency", {
          get: () => 2,
        });
    },
    { mode: options.mode ?? "auto", low: options.low ?? false },
  );
  await p.route("**/api/v1/**", async (route) => {
    const req = route.request(),
      path = new URL(req.url()).pathname.replace("/api/v1", "");
    if (req.method() !== "GET") {
      writes.push({ method: req.method(), path });
      return route.fulfill({
        status: 500,
        json: { message: "Unexpected test write" },
      });
    }
    const json = (value) => route.fulfill({ json: value });
    if (path === "/auth/session")
      return json({
        user: { user_id: "synthetic-scale-user", username: "synthetic_scale" },
        csrf_token: "synthetic",
        algorithm_mode: "mock",
      });
    if (path === "/ai/status")
      return json({
        enabled: false,
        text_ready: false,
        vision_ready: false,
        search_ready: false,
      });
    if (path === "/goals") return json([fixture.goal]);
    if (path === "/goals/" + fixture.goal.goal_id) return json(fixture.goal);
    if (path === "/learner-events")
      return json({ items: [], next_cursor: null });
    if (path.endsWith("/learning-advice")) return json(learningAdviceFixture(fixture.goal,fixture.graph,fixture.events ?? []));
    if (path.endsWith("/graph")) return json(fixture.graph);
    if (path.endsWith("/view-state"))
      return json({
        view_version: 0,
        layout: "map",
        positions: [],
        viewport: { x: -150, y: -120, zoom: 1.1 },
        focused_node_id: "synthetic-root",
      });
    if (
      ["/patch-proposals", "/graph-versions", "/jobs"].some((s) =>
        path.endsWith(s),
      )
    )
      return json([]);
    throw new Error("Unexpected fixture read " + path);
  });
  await p.goto(process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173/");
  await p
    .locator('.app[data-storage="account"] .react-flow__node')
    .first()
    .waitFor();
  return { p, fixture, before };
}
const quality = (p, value) =>
  p.waitForFunction(
    (value) =>
      document.querySelector(".app")?.getAttribute("data-map-quality") ===
      value,
    value,
  );
async function settings(p, mode) {
  await p.locator(".game-header").getByRole("button", {
    name: "学习者设置", exact: true,
  }).click();
  await p
    .getByRole("combobox", { name: "地图效果", exact: true })
    .selectOption(mode);
  await p.getByRole("button", { name: "关闭弹窗", exact: true }).click();
}
try {
  const { p, fixture, before } = await open(1000);
  await quality(p, "economy");
  assert((await p.locator(".react-flow__node").count()) <= 81);
  assert(
    (await p.locator(".map-scale-chip").textContent()).includes("81 / 1000"),
  );
  assert.equal(await p.locator("animateMotion").count(), 0);
  assert.equal(
    await p.locator(".theme-backdrop").getAttribute("data-reduced"),
    "true",
  );
  results.push("千节点自动局部分支与视口裁剪，背景及连线装饰暂停");
  await p.getByRole("textbox", { name: "搜索地图节点" }).fill("合成知识 999");
  await p
    .getByRole("button", { name: "定位 合成知识 999", exact: true })
    .click();
  const selected = p.getByRole("button", {
    name: "查看节点 合成知识 999",
    exact: true,
  });
  await selected.waitFor({ state: "visible" });
  assert.equal(await selected.getAttribute("aria-pressed"), "true");
  assert((await p.locator(".react-flow__node").count()) < 150);
  // The shared atlas hides the legacy view-options toolbar. Verify the
  // selected node's visible detail instead of waiting for that hidden control.
  await p.getByRole("button", { name: "关闭 AI 对话", exact: true }).click();
  await p.locator(".detail-panel").getByRole("heading", {
    name: "合成知识 999", exact: true,
  }).waitFor({ state: "visible" });
  // Preserve the complete graph in the existing JSON export despite display scope.
  await p.getByRole("button", { name: "导出", exact: true }).click();
  const download = p.waitForEvent("download");
  await p.getByRole("button", { name: /技能图 JSON/ }).click();
  const file = await download;
  await file.saveAs(root + "/synthetic-scale-export.json");
  const exported = JSON.parse(
    await readFile(root + "/synthetic-scale-export.json", "utf8"),
  );
  assert.deepEqual(exported.graph, fixture.graph);
  assert.deepEqual(exported.learner_events, []);
  await p.getByRole("button", { name: "关闭弹窗", exact: true }).click();
  results.push("隐藏知识点仍可搜索定位，导出1000节点/999关系完整且无事件写入");
  for (const theme of ["game", "water", "galaxy", "cosmos"]) {
    await p
      .getByRole("combobox", { name: "界面主题", exact: true })
      .selectOption(theme);
    await p.waitForFunction(
      () => !document.documentElement.dataset.themeSwitching,
    );
    await quality(p, "economy");
    assert.equal(await p.locator("animateMotion").count(), 0);
    if (theme === "cosmos")
      await p.locator('.particle-galaxy[data-quality="economy"]').waitFor();
    await p.screenshot({ path: `${root}/branch-${theme}.png`, timeout: 15000 });
  }
  results.push("四主题保持皮肤；粒子星系使用静态低粒子背景，截图分别留档");
  await p.getByRole("button", { name: "账号空间", exact: true }).click();
  await p.getByRole("button", { name: "高级账号管理", exact: true }).click();
  await p.locator(".server-workspace .react-flow__node").first().waitFor();
  assert.equal(
    await p.locator(".server-workspace").getAttribute("data-map-quality"),
    "economy",
  );
  assert((await p.locator(".react-flow__node").count()) < 150);
  assert.equal(await p.locator("animateMotion").count(), 0);
  assert.equal(JSON.stringify(fixture), before);
  results.push("高级管理复用显示策略与偏好，没有改图或学习记录");
  await p.close();
  const { p: small } = await open(20, { mode: "full" });
  await quality(small, "full");
  await settings(small, "economy");
  await quality(small, "economy");
  await small.reload();
  await quality(small, "economy");
  await settings(small, "full");
  await quality(small, "full");
  await small.emulateMedia({ reducedMotion: "reduce" });
  await small.locator(".app.map-still").waitFor();
  assert.equal(
    await small.locator(".theme-backdrop").getAttribute("data-reduced"),
    "true",
  );
  assert.equal(await small.locator("animateMotion").count(), 0);
  await settings(small, "auto");
  await small.setViewportSize({ width: 390, height: 844 });
  await quality(small, "economy");
  assert(
    await small.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth + 2,
    ),
  );
  await small.screenshot({ path: root + "/mobile-economy.png" });
  results.push(
    "设置可切换并刷新保存，完整模式仍尊重系统减少动效，390px自动节能",
  );
  await small.close();
  const { p: low } = await open(20, { low: true });
  await quality(low, "economy");
  await settings(low, "full");
  await quality(low, "full");
  results.push("合成低硬件提示触发自动节能，用户可手动选择完整动效");
  await low.close();
  assert.deepEqual(writes, []);
  assert.deepEqual(errors, []);
  await writeFile(
    root + "/rendering-results.json",
    JSON.stringify({ checked_at: checkedAt, results, writes, errors }, null, 2),
  );
  console.log(results.join("\n"));
  console.log("Report: " + root);
} finally {
  await browser.close();
}
