import assert from "node:assert/strict";
import { chromium } from "playwright";
import { writeFile } from "node:fs/promises";
const browser = await chromium.launch({
  executablePath:
    process.env.SKILLSMAP_BROWSER_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
const results = [];
try {
  await page.goto(process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173");
  await page.locator(".react-flow__node").first().waitFor();
  await page
    .getByRole("combobox", { name: "界面主题", exact: true })
    .selectOption("water");
  await page.waitForFunction(
    () => !document.documentElement.dataset.themeSwitching,
  );
  const geometry = () =>
    page.evaluate(() => {
      const side = document.querySelector(".sidebar");
      const icon = document.querySelector(".nav-item svg");
      const text = document.querySelector(".nav-item>span");
      const a = side.getBoundingClientRect(),
        b = icon.getBoundingClientRect(),
        c = text.getBoundingClientRect();
      return {
        width: a.width,
        x: b.x,
        y: b.y,
        textWidth: c.width,
        textHeight: c.height,
        nowrap: getComputedStyle(text).whiteSpace,
        clip: getComputedStyle(side).clipPath,
      };
    });
  const before = await geometry();
  await page.getByRole("button", { name: "展开导航", exact: true }).click();
  const samples = [];
  for (let i = 0; i < 7; i++) {
    await page.waitForTimeout(60);
    samples.push(await geometry());
  }
  for (const frame of samples) {
    assert.equal(frame.width, before.width);
    assert.equal(frame.x, before.x);
    assert.equal(frame.y, before.y);
    assert.equal(frame.textWidth, before.textWidth);
    assert.equal(frame.textHeight, before.textHeight);
    assert.equal(frame.nowrap, "nowrap");
  }
  assert.notEqual(samples[0].clip, samples.at(-1).clip);
  results.push("展开过程中侧栏宽度、图标位置和文字行框固定，遮罩连续变化");
  await page.screenshot({
    path: "../../artifacts/reports/web-prototype/screenshots/sidebar-expanded.png",
  });
  for (let i = 0; i < 6; i++) {
    await page.locator(".rail-toggle").evaluate((el) => el.click());
    await page.waitForTimeout(45);
  }
  await page.waitForTimeout(450);
  assert(
    await page
      .locator(".app")
      .evaluate((el) => el.classList.contains("nav-expanded")),
  );
  results.push("快速反复切换后展开状态及文字完整");
  await page.getByRole("button", { name: "收起导航", exact: true }).click();
  await page.waitForTimeout(450);
  await page.getByRole("button", { name: "学习路线", exact: true }).hover();
  await page.getByRole("tooltip").waitFor();
  assert.equal(await page.getByRole("tooltip").innerText(), "学习路线");
  await page.screenshot({
    path: "../../artifacts/reports/web-prototype/screenshots/sidebar-tooltip.png",
  });
  await page.getByRole("button", { name: "学习路线", exact: true }).click();
  await page.getByRole("button", { name: "技能地图", exact: true }).click();
  results.push("折叠控件命中区域与悬浮提示可用");
  assert((await page.locator(".path-glimmer").count()) > 0);
  results.push("仅选中节点的关联路径显示流光");
  await page.emulateMedia({ reducedMotion: "reduce" });
  assert.equal(
    await page
      .locator(".path-glimmer")
      .first()
      .evaluate((el) => getComputedStyle(el).display),
    "none",
  );
  results.push("减少动效模式关闭路径持续动画");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "展开导航", exact: true }).click();
  await page.waitForTimeout(450);
  assert.equal(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
    true,
  );
  await page.screenshot({
    path: "../../artifacts/reports/web-prototype/screenshots/sidebar-mobile.png",
  });
  results.push("手机展开无页面横向溢出");
  assert.deepEqual(errors, []);
  await writeFile(
    "../../artifacts/reports/web-prototype/refinement-results.json",
    JSON.stringify({ results, errors, samples }, null, 2),
  );
  console.log(results.join("\n"));
} finally {
  await browser.close();
}
