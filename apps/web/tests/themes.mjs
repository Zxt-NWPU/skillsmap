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
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
const url = process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173";
const out = "../../artifacts/reports/web-prototype";
await mkdir(out + "/screenshots", { recursive: true });
const read = () =>
  page.evaluate(() =>
    JSON.parse(localStorage.getItem("skillsmap.prototype.v1")),
  );
try {
  await page.goto(url);
  await page.locator(".react-flow__node").first().waitFor();
  assert.equal(await page.locator("html").getAttribute("data-theme"), "game");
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
  assert.equal(before.events.at(-1).type, "self-report");
  for (const theme of ["game", "water", "galaxy", "cosmos"]) {
    await page
      .getByRole("combobox", { name: "界面主题", exact: true })
      .selectOption(theme);
    await page.waitForFunction(
      () => !document.documentElement.dataset.themeSwitching,
    );
    assert.deepEqual(
      await read(),
      before,
      "Changing skins must not rewrite a goal, event or viewport",
    );
    assert.equal(await page.locator(".skill-node.reported.active").count(), 1);
    await page.screenshot({
      path: `${out}/screenshots/theme-${theme}-desktop.png`,
    });
  }
  await page.reload();
  await page.locator(".react-flow__node").first().waitFor();
  assert.equal(await page.locator("html").getAttribute("data-theme"), "cosmos");
  assert.deepEqual(await read(), before);
  await page
    .getByRole("combobox", { name: "界面主题", exact: true })
    .selectOption("game");
  await page.setViewportSize({ width: 390, height: 844 });
  if (await page.locator(".detail-panel").count())
    await page
      .getByRole("button", { name: "收起节点详情", exact: true })
      .click();
  await page
    .getByRole("button", { name: "查看节点 Transformer", exact: true })
    .click();
  await page.waitForTimeout(400);
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await page.screenshot({ path: `${out}/screenshots/theme-game-mobile.png` });
  await page.setViewportSize({ width: 1600, height: 1000 });
  await page.getByRole("button", { name: "账号空间", exact: true }).click();
  await page.getByRole("button", { name: "高级账号管理", exact: true }).click();
  await page.locator(".server-workspace.game-theme").waitFor();
  await page
    .getByRole("combobox", { name: "界面主题", exact: true })
    .selectOption("water");
  await page.locator(".server-workspace.water-theme.water-theme").waitFor();
  assert.deepEqual(await read(), before);
  await page.getByRole("button", { name: "返回原型", exact: false }).click();
  assert.equal(await page.locator("html").getAttribute("data-theme"), "water");
  const mobile = await browser.newPage({
    viewport: { width: 390, height: 844 },
  });
  mobile.on("pageerror", (e) => errors.push(e.message));
  await mobile.goto(url);
  await mobile.locator(".react-flow__node").first().waitFor();
  await mobile.waitForTimeout(400);
  assert.equal(await mobile.locator(".detail-panel").count(), 0);
  assert(
    await mobile.getByRole("button", { name: "导出", exact: true }).isVisible(),
  );
  await mobile.screenshot({
    path: `${out}/screenshots/theme-game-mobile-map.png`,
  });
  await mobile.close();
  assert.deepEqual(errors, []);
  const results = [
    "游戏为默认主题",
    "四主题切换保留图、事件、视口及选中节点",
    "主题偏好刷新后保留",
    "手机无横向溢出",
    "账号空间共享主题且保留本地数据",
    "手机初始地图收起详情且可导出",
    "无浏览器运行错误",
  ];
  await writeFile(
    out + "/theme-results.json",
    JSON.stringify({ results, errors }, null, 2),
  );
  console.log(results.join("\n"));
} finally {
  await browser.close();
}
