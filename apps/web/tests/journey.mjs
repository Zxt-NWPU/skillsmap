import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import { chromium } from "playwright";
const browser = await chromium.launch({
  executablePath:
    process.env.SKILLSMAP_BROWSER_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
const out = "../../artifacts/reports/web-prototype";
await mkdir(`${out}/screenshots`, { recursive: true });
const errors = [],
  results = [];
page.on("pageerror", (e) => errors.push(e.message));
const url = process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173";
const read = () =>
  page.evaluate(() =>
    JSON.parse(localStorage.getItem("skillsmap.prototype.v1")),
  );
const tab = (name) => page.getByRole("button", { name, exact: true }).click();
try {
  await page.goto(url);
  await page.locator(".react-flow__node").first().waitFor();
  // Synthetic fixtures in a fresh browser context, never a user's stored profile.
  await page.evaluate(() => {
    const key = "skillsmap.prototype.v1",
      w = JSON.parse(localStorage.getItem(key));
    const g = w.goals.find((g) => g.id === w.activeGoalId),
      s = g.skills.find((s) => s.title === "Transformer");
    const common = {
      goalId: g.id,
      nodeId: s.id,
      title: s.title,
      scope: s.scope,
      coverage: "注意力机制",
    };
    w.events = [
      {
        ...common,
        id: "fixture-report",
        type: "self-report",
        note: "模拟自述记录",
        at: "2026-10-01T08:00:00Z",
      },
      {
        ...common,
        id: "fixture-pass",
        type: "check",
        result: true,
        note: "模拟通过题目",
        at: "2026-10-01T10:00:00Z",
      },
      {
        ...common,
        id: "fixture-review",
        type: "check",
        result: false,
        note: "模拟需回顾题目",
        at: "2026-10-03T09:00:00Z",
      },
    ];
    w.history = [
      {
        id: "fixture-graph",
        goalId: g.id,
        text: "模拟地图调整",
        at: "2026-10-02T08:00:00Z",
      },
    ];
    localStorage.setItem(key, JSON.stringify(w));
  });
  await page.reload();
  await page.locator(".react-flow__node").first().waitFor();
  const before = await read();
  await tab("学习路线");
  await page.locator(".journey-route").waitFor();
  assert.equal(await page.locator(".detail-panel").count(), 0);
  assert.equal(await page.locator(".journey-stage").count(), 3);
  await page.waitForTimeout(350);
  await page.screenshot({
    path: `${out}/screenshots/journey-route-desktop.png`,
  });
  const item = page
    .locator(".journey-route-item")
    .filter({
      has: page.locator(".journey-route-copy strong", {
        hasText: /^Transformer$/,
      }),
    });
  await item.click();
  await page.locator(".detail-panel").waitFor();
  assert.equal(
    await page.locator(".node-summary h2").innerText(),
    "Transformer",
  );
  results.push("分阶段路线、节点详情与默认收起面板正常");
  await page.getByRole("button", { name: "返回地图", exact: true }).click();
  await page.getByRole("button", { name: "打开节点列表", exact: true }).click();
  await page.locator(".journey-nodes").waitFor();
  await page.getByRole("button", { name: "返回地图", exact: true }).click();
  await page.locator(".react-flow__node").first().waitFor();
  assert.equal(await page.locator(".journey-nodes").count(), 0);
  results.push("节点索引返回地图恢复画布");
  await tab("个人记忆");
  assert.equal(await page.locator(".journey-evidence").count(), 1);
  await page.locator(".journey-evidence summary").click();
  assert.equal(await page.locator(".journey-evidence li").count(), 3);
  await page.locator(".journey-evidence summary").click();
  await page.getByRole("button", { name: "学习自述", exact: true }).click();
  assert.match(await page.locator(".journey-proof").innerText(), /未独立验证/);
  await page.getByRole("button", { name: "待回顾", exact: true }).click();
  assert.match(await page.locator(".journey-proof").innerText(), /需要回顾/);
  await page.getByRole("button", { name: "全部", exact: true }).click();
  await page
    .getByRole("textbox", { name: "搜索能力记录" })
    .fill("不存在的能力");
  await page
    .getByRole("heading", { name: "没有匹配的能力记录", exact: true })
    .waitFor();
  await page.getByRole("textbox", { name: "搜索能力记录" }).fill("");
  await page.waitForTimeout(350);
  await page.screenshot({
    path: `${out}/screenshots/journey-memory-desktop.png`,
  });
  results.push("共享能力聚合、证据展开、搜索和自述/检查/回顾筛选正常");
  await tab("对话管理");
  const rows = page.locator(".journey-history-row strong");
  assert.equal(await rows.count(), 4);
  assert.equal(await rows.nth(1).innerText(), "模拟地图调整");
  assert.equal(await page.locator(".journey-day").count(), 3);
  await page.getByRole("button", { name: "地图调整", exact: true }).click();
  assert.equal(await rows.count(), 1);
  await page.getByRole("button", { name: "学习记录", exact: true }).click();
  assert.equal(await rows.count(), 3);
  await page.getByRole("button", { name: "全部记录", exact: true }).click();
  await page.waitForTimeout(350);
  await page.screenshot({
    path: `${out}/screenshots/journey-history-desktop.png`,
  });
  results.push("学习/图调整按日期统一倒序、分组与筛选正常");
  for (const theme of ["game", "water", "galaxy", "cosmos"]) {
    await page
      .getByRole("combobox", { name: "界面主题", exact: true })
      .selectOption(theme);
    await page.waitForFunction(
      () => !document.documentElement.dataset.themeSwitching,
    );
    for (const [name, view] of [
      ["学习路线", "route"],
      ["个人记忆", "memory"],
      ["对话管理", "history"],
    ]) {
      await tab(name);
      await page.locator(`.journey-${view}`).waitFor();
      assert.deepEqual(await read(), before);
    }
  }
  results.push("三个页面切换四种主题均不改写图结构和学习证据");
  await page
    .getByRole("combobox", { name: "界面主题", exact: true })
    .selectOption("game");
  await page.setViewportSize({ width: 390, height: 844 });
  for (const [name, view] of [
    ["学习路线", "route"],
    ["个人记忆", "memory"],
    ["对话管理", "history"],
  ]) {
    await tab(name);
    await page.locator(`.journey-${view}`).waitFor();
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    assert(
      await page
        .locator(".journey-view")
        .evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
    );
    await page.waitForTimeout(350);
    await page.screenshot({
      path: `${out}/screenshots/journey-${view}-mobile.png`,
    });
  }
  results.push("手机三个页面均无横向溢出且有独立滚动区域");
  assert.deepEqual(errors, []);
  results.push("浏览器无运行错误");
  await writeFile(
    `${out}/journey-results.json`,
    JSON.stringify({ results, errors }, null, 2),
  );
  console.log(results.join("\n"));
} finally {
  await browser.close();
}
