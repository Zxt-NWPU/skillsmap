import assert from "node:assert/strict";
import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";
const browser = await chromium.launch({
  executablePath:
    process.env.SKILLSMAP_BROWSER_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
const results = [],
  errors = [],
  samples = [];
page.on("pageerror", (e) => errors.push(e.message));
const url = process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173";
const out = "../../artifacts/reports/web-prototype";
await mkdir(out + "/screenshots", { recursive: true });
const ids = ["game", "water", "galaxy", "cosmos"];
const read = () =>
  page.evaluate(() =>
    JSON.parse(localStorage.getItem("skillsmap.prototype.v1")),
  );
const select = async (id) => {
  await page
    .getByRole("combobox", { name: "界面主题", exact: true })
    .selectOption(id);
  await page.waitForFunction(
    () => !document.documentElement.dataset.themeSwitching,
  );
};
const bounds = async (selectors) =>
  Object.fromEntries(
    await Promise.all(
      selectors.map(async (s) => [s, await page.locator(s).boundingBox()]),
    ),
  );
const same = (actual, expected) => {
  for (const key of Object.keys(expected)) {
    assert(actual[key] && expected[key], key + " must be visible");
    for (const axis of ["x", "y", "width", "height"])
      assert(
        Math.abs(actual[key][axis] - expected[key][axis]) < 1.5,
        key +
          " " +
          axis +
          ": " +
          actual[key][axis] +
          " vs " +
          expected[key][axis],
      );
  }
};
try {
  await page.goto(url);
  await page.locator(".react-flow__node").first().waitFor();
  // Historical water viewport and positions remain intact after opting into atlas.
  await page.evaluate(() => {
    const key = "skillsmap.prototype.v1",
      workspace = JSON.parse(localStorage.getItem(key));
    const goal = workspace.goals.find((g) => g.id === workspace.activeGoalId);
    goal.viewport = { x: 123, y: 321, zoom: 0.71 };
    goal.viewStyle = "water-v1";
    goal.skills[0].position = { x: 678, y: 345 };
    localStorage.setItem(key, JSON.stringify(workspace));
  });
  await page.reload();
  await page.locator(".react-flow__node").first().waitFor();
  await page
    .getByRole("button", { name: "查看节点 Transformer", exact: true })
    .click();
  await page.getByRole("button", { name: "我已学过", exact: true }).click();
  await page
    .getByLabel("学习说明", { exact: true })
    .fill("合成自述：完成节点范围学习");
  await page.getByRole("button", { name: "确认保存自述", exact: true }).click();
  await page.waitForTimeout(350);
  const before = await read();
  let baseline;
  for (const id of ids) {
    await select(id);
    const geometry = await bounds([
      ".game-header",
      ".game-workbench",
      ".game-intro",
      ".map-region>.react-flow",
      ".viewbar",
      ".map-search",
      ".detail-panel",
    ]);
    if (!baseline) baseline = geometry;
    else same(geometry, baseline);
    assert.equal(
      await page.locator("html").getAttribute("data-theme-layout"),
      "atlas",
    );
    assert.equal(await page.locator(".sidebar").isVisible(), false);
    assert.equal(await page.locator(".goal-toolbar").isVisible(), false);
    assert.deepEqual(await read(), before);
    samples.push({ id, geometry });
    await page.screenshot({
      path: out + "/screenshots/atlas-" + id + "-desktop.png",
    });
  }
  results.push("四主题桌面导航、目标区、地图、搜索和详情几何一致，旧数据不变");
  for (const [label, cls] of [
    ["学习路线", "route"],
    ["个人记忆", "memory"],
    ["对话管理", "history"],
  ]) {
    let baseline;
    for (const id of ids) {
      await select(id);
      await page.getByRole("button", { name: label, exact: true }).click();
      await page.locator(".journey-" + cls).waitFor();
      await page.waitForTimeout(350); // Compare the settled layout after the entry transform.
      const geometry = await bounds([
        ".game-header",
        ".game-workbench",
        ".game-intro",
        ".journey-view",
      ]);
      if (!baseline) baseline = geometry;
      else same(geometry, baseline);
      assert.deepEqual(await read(), before);
      if (id === "water" || id === "galaxy")
        await page.screenshot({
          path: out + "/screenshots/atlas-" + id + "-" + cls + ".png",
        });
    }
  }
  results.push("路线、能力、历史共用位置与滚动区域，浏览页面不写学习记录");
  await page.getByRole("button", { name: "技能地图", exact: true }).click();
  let positions;
  for (const id of ids) {
    await select(id);
    const current = await page
      .locator(".react-flow__node")
      .evaluateAll((nodes) =>
        nodes
          .map((n) => ({ id: n.dataset.id, position: n.style.transform }))
          .sort((a, b) => a.id.localeCompare(b.id)),
      );
    if (!positions) positions = current;
    else assert.deepEqual(current, positions);
    if (id === "water")
      assert(await page.locator(".water-caustics").isVisible());
    if (id === "galaxy") assert(await page.locator(".theme-stars").isVisible());
    if (id === "water" || id === "galaxy")
      assert.equal(
        await page
          .locator(".node-orb")
          .first()
          .evaluate((el) => getComputedStyle(el).borderRadius),
        "50%",
      );
    assert.deepEqual(await read(), before);
  }
  await select("water");
  if (await page.locator(".detail-panel").count())
    await page
      .getByRole("button", { name: "收起节点详情", exact: true })
      .click();
  await page.getByRole("button", { name: "放大地图", exact: true }).click();
  await page.waitForTimeout(600);
  assert.deepEqual(await read(), before);
  assert(
    await page.evaluate(() =>
      Object.keys(
        JSON.parse(localStorage.getItem("skillsmap.ui.map-views.v1")),
      ).some((key) => key.startsWith("water:")),
    ),
  );
  results.push(
    "水面/星空皮肤保留、错落图共用，浅绿缩放不改写历史坐标、视口及学习数据",
  );
  await page.reload();
  await page.locator(".react-flow__node").first().waitFor();
  assert.equal(await page.locator("html").getAttribute("data-theme"), "water");
  if (!(await page.locator(".agent-pane").isVisible()))
    await page
      .getByRole("button", { name: "与 AI 一起规划", exact: true }).first()
      .click();
  await page.locator(".agent-pane").waitFor();
  let split;
  for (const id of ids) {
    await select(id);
    const geometry = await bounds([".agent-pane", ".map-region>.react-flow"]);
    if (!split) split = geometry;
    else same(geometry, split);
    assert.equal(await page.locator(".detail-panel").count(), 0);
    assert.deepEqual(await read(), before);
  }
  await page.getByRole("button", { name: "关闭 AI 对话", exact: true }).click();
  results.push("浅绿偏好刷新可恢复，四主题 AI 分屏位置一致且不覆盖学习数据");
  assert((await page.locator(".path-glimmer").count()) > 0);
  await page.emulateMedia({ reducedMotion: "reduce" });
  assert.equal(
    await page
      .locator(".path-glimmer")
      .first()
      .evaluate((el) => getComputedStyle(el).display),
    "none",
  );
  results.push("统一外壳保留选中路径，减少动效关闭持续动画");
  await page.setViewportSize({ width: 390, height: 844 });
  let mobile;
  for (const id of ids) {
    await select(id);
    await page.getByRole("button", { name: "技能地图", exact: true }).click();
    if (await page.locator(".detail-panel").count())
      await page
        .getByRole("button", { name: "收起节点详情", exact: true })
        .click();
    const geometry = await bounds([
      ".game-header",
      ".game-workbench",
      ".game-intro",
      ".map-search",
      ".map-region>.react-flow",
    ]);
    if (!mobile) mobile = geometry;
    else same(geometry, mobile);
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    await page.screenshot({
      path: out + "/screenshots/atlas-" + id + "-mobile.png",
    });
    for (const label of ["学习路线", "个人记忆", "对话管理"]) {
      await page.getByRole("button", { name: label, exact: true }).click();
      assert(
        await page
          .locator(".journey-view")
          .evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
      );
    }
  }
  assert.deepEqual(errors, []);
  results.push("手机四主题地图位置一致、三个页面无溢出，浏览器无运行错误");
  await writeFile(
    out + "/refinement-results.json",
    JSON.stringify({ results, errors, samples }, null, 2),
  );
  console.log(results.join("\n"));
} finally {
  await browser.close();
}
