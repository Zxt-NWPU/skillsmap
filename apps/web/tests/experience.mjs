import assert from "node:assert/strict";
import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";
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
const root = "../../artifacts/reports/web-prototype";
await mkdir(root + "/screenshots", { recursive: true });
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
const results = [];
const state = () =>
  page.evaluate(() => {
    const w = JSON.parse(localStorage.getItem("skillsmap.prototype.v1"));
    const g = w.goals.find((x) => x.id === w.activeGoalId);
    return { skills: g.skills, links: g.links, events: w.events };
  });
try {
  await page.goto(process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173");
  await page.locator(".react-flow__node").first().waitFor();
  await page.waitForTimeout(500);
  const original = await state();
  for (let i = 0; i < 3; i++) {
    await page.getByRole("button", { name: "缩小地图", exact: true }).click();
    await page.waitForTimeout(500);
  }
  assert(
    (await page.locator('.skill-node[data-density="overview"]').count()) > 0,
  );
  assert.equal(
    await page
      .locator(".skill-node small")
      .first()
      .evaluate((el) => getComputedStyle(el).visibility),
    "hidden",
  );
  assert.deepEqual(await state(), original);
  results.push("概览减少标签，缩放不改变图与学习事件");
  for (let i = 0; i < 9; i++) {
    await page.getByRole("button", { name: "放大地图", exact: true }).click();
    await page.waitForTimeout(500);
    if (await page.locator(".node-context").count()) break;
  }
  assert((await page.locator(".node-context").count()) > 0);
  assert.equal(await page.locator(".react-flow__node").count(), 12);
  assert.deepEqual(await state(), original);
  results.push("放大呈现知识点和类型，结构与事件不变");
  await page.screenshot({ path: root + "/screenshots/map-detail-scale.png" });
  await page
    .getByRole("textbox", { name: "搜索地图节点" })
    .fill("不存在的技能xyz");
  await page.locator(".map-empty").waitFor();
  await page
    .locator(".map-empty")
    .getByRole("button", { name: "清空搜索" })
    .click();
  assert((await page.locator(".react-flow__node").count()) > 0);
  results.push("搜索空态可恢复地图");
  await page
    .getByRole("button", { name: "查看节点 Transformer", exact: true })
    .click();
  await page.getByRole("button", { name: "我已学过", exact: true }).click();
  await page
    .getByLabel("学习说明", { exact: true })
    .fill("合成自述：完成节点范围学习");
  await page.getByRole("button", { name: "确认保存自述", exact: true }).click();
  await page.locator(".state-ripple").waitFor();
  const learned = await state();
  assert.equal(learned.events.at(-1).type, "self-report");
  assert.equal(await page.locator(".skill-node.reported.active").count(), 1);
  results.push("状态涟漪来自自述事件，不伪装为检查通过");
  await page
    .getByRole("button", { name: "让 AI 细分这个节点", exact: true })
    .click();
  await page
    .getByRole("button", { name: "接受并更新地图", exact: true })
    .click();
  await page.locator(".node-arriving").first().waitFor();
  assert.equal(await page.locator(".node-arriving").count(), 3);
  assert.deepEqual((await state()).events, learned.events);
  results.push("新分支依次入场，不继承或篡改学习事件");
  await page.waitForTimeout(1900);
  assert.equal(await page.locator(".node-arriving").count(), 0);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(400);
  await page
    .getByRole("combobox", { name: "界面主题", exact: true })
    .selectOption("water");
  await page.waitForFunction(
    () => !document.documentElement.dataset.themeSwitching,
  );
  assert.equal(
    await page.locator(".water-caustics").getAttribute("data-quality"),
    "compact",
  );
  const box = await page.locator(".detail-panel").boundingBox();
  assert(box.width > 350 && box.y > 200 && box.y + box.height < 844);
  const scroll = await page
    .locator(".detail-scroll")
    .evaluate((el) => ({ height: el.clientHeight, full: el.scrollHeight }));
  assert(scroll.height > 0 && scroll.full > scroll.height);
  await page.screenshot({
    path: root + "/screenshots/mobile-bottom-sheet.png",
  });
  results.push("手机底部详情可滚动，水面自动切换轻量纹理");
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.waitForTimeout(200);
  const frames = await page
    .locator(".water-caustics")
    .getAttribute("data-frames");
  await page.waitForTimeout(300);
  assert.equal(
    await page.locator(".water-caustics").getAttribute("data-frames"),
    frames,
  );
  results.push("运行中修改系统减少动效立即停止持续绘制");
  assert.deepEqual(errors, []);
  await writeFile(
    root + "/experience-results.json",
    JSON.stringify({ results, errors }, null, 2),
  );
  console.log(results.join("\n"));
} finally {
  await browser.close();
}
