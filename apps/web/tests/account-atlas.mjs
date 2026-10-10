import assert from "node:assert/strict";
import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";
import { forwardTestApi, testApiUrl } from "./test-api.mjs";
// Actual HTTP + PostgreSQL run. Synthetic accounts only; no real personal records.
const browser = await chromium.launch({
  executablePath:
    process.env.SKILLSMAP_BROWSER_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const context = await browser.newContext({
  viewport: { width: 1600, height: 1000 },
  reducedMotion: "reduce",
});
const page = await context.newPage(),
  errors = [],
  results = [];
await forwardTestApi(page);
page.on("pageerror", (e) => errors.push(e.message));
page.setDefaultTimeout(20000);
const url = process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173/";
const out = "../../artifacts/reports/web-prototype";
const button = (name) => page.getByRole("button", { name, exact: true });
const passed = (label) => {
  results.push(label);
  console.log("PASS " + label);
};
const local = () =>
  page.evaluate(() => localStorage.getItem("skillsmap.prototype.v1"));
const read = (path) =>
  page.evaluate(async (path) => {
    const r = await fetch("/api/v1" + path);
    if (!r.ok) throw new Error(`GET ${path}: ${r.status}`);
    return r.json();
  }, path);
const accept = async () => {
  await page
    .getByRole("dialog", { name: "审阅账号候选", exact: true })
    .waitFor();
  await page.getByRole("checkbox").check();
  await button("接受变更").click();
  await page.getByRole("dialog").waitFor({ state: "hidden" });
};
try {
  await page.goto(url);
  await page.locator(".react-flow__node").first().waitFor();
  const guest = await local();
  await button("账号空间").click();
  await button("注册").click();
  await page.getByLabel("账号", { exact: true }).fill("atlas_" + Date.now());
  await page
    .getByLabel("密码", { exact: true })
    .fill("Synthetic-password-2026");
  await button("创建账号").click();
  await page.locator('.app[data-storage="account"]').waitFor();
  assert.equal(await page.locator(".react-flow__node").count(), 0);
  assert.equal(await local(), guest);
  passed("空账号复用主工作台，没有预置假地图，也不覆盖本地演示");
  await page
    .locator(".account-empty")
    .getByRole("button", { name: "创建学习目标", exact: true })
    .click();
  await page.getByLabel("学习目标", { exact: true }).fill("账号天赋地图验收");
  await page.getByLabel("目标领域", { exact: true }).fill("跨领域");
  await page.getByLabel("目标用途", { exact: true }).fill("完成合成联调项目");
  await page.getByLabel("已有基础", { exact: true }).fill("有编程基础");
  await page
    .getByLabel("完成标准与边界备注", { exact: true })
    .fill("验收为完成一个联调项目，暂不深入部署");
  await page
    .getByLabel("包含的内容", { exact: true })
    .fill("基础概念、核心方法");
  await page.getByLabel("暂不学习的内容", { exact: true }).fill("复杂部署");
  await page.getByLabel("讲解偏好", { exact: true }).fill("举例说明");
  await page
    .getByLabel("希望达到的深度", { exact: true })
    .selectOption("application");
  await page
    .getByLabel("想学什么，或补充你的回答", { exact: true })
    .fill("请核对这份学习目标");
  await button("发送并保存").click();
  await page.locator(".goal-conversation-review").waitFor();
  await page.getByRole("checkbox").check();
  await button("确认目标").click();
  await button("生成候选地图").waitFor();
  assert.equal(await page.locator(".react-flow__node").count(), 0);
  await button("生成候选地图").click();
  await page
    .getByRole("dialog", { name: "审阅账号候选", exact: true })
    .waitFor();
  assert.equal(await page.locator(".react-flow__node").count(), 0);
  await accept();
  await page.locator(".react-flow__node").first().waitFor();
  const goals = await read("/goals"),
    id = goals[0].goal_id;
  assert.equal(goals[0].status, "confirmed");
  assert.equal(goals[0].graph_version, 1);
  assert.deepEqual(goals[0].spec.boundary.included_topics, [
    "基础概念",
    "核心方法",
  ]);
  assert.deepEqual(goals[0].spec.boundary.excluded_topics, ["复杂部署"]);
  assert.equal(goals[0].spec.boundary.target_depth, "application");
  passed("目标保存、显式确认、候选审阅和正式图发布走真实 API");
  await button("查看节点 基础概念").click();
  let lost = false;
  await page.route("**/api/v1/learner-events", async (route) => {
    if (route.request().method() === "POST" && !lost) {
      lost = true;
      await route.fetch({ url: testApiUrl(route.request().url()) });
      await route.abort("failed");
    } else await route.continue();
  });
  await button("我已学过").click();
  await page
    .getByLabel("学习说明", { exact: true })
    .fill("合成学习说明：完成基础练习");
  await button("确认保存自述").click();
  await page.locator(".account-feedback[role=alert]").waitFor();
  await page.unroute("**/api/v1/learner-events");
  await button("重试这次保存").click();
  await page.getByText("学习自述已保存到账号", { exact: true }).waitFor();
  const events = await read("/learner-events");
  assert.equal(events.items.length, 1);
  assert.equal(events.items[0].kind, "self_report");
  assert.equal(await local(), guest);
  passed("响应丢失重试只保存一条自述，浏览器演示记录保持原样");
  await button("简单自查").click();
  await page
    .getByText("真实测评尚未接入，当前账号只记录学习自述。", { exact: true })
    .waitFor();
  assert.equal((await read("/learner-events")).items.length, 1);
  passed("未接入的真实测评不会写入模拟能力证据");
  await mkdir(out + "/screenshots", { recursive: true });
  for (const theme of ["game", "water", "galaxy", "cosmos"]) {
    await page
      .getByRole("combobox", { name: "界面主题", exact: true })
      .selectOption(theme);
    await page.waitForFunction(
      () => !document.documentElement.dataset.themeSwitching,
    );
    assert.equal(await page.locator(".skill-node.reported.active").count(), 1);
    await button("学习路线").click();
    await page.locator(".journey-route").waitFor();
    await button("个人记忆").click();
    await page.locator(".journey-memory").waitFor();
    await page
      .locator(".journey-memory")
      .getByRole("heading", { name: "基础概念", exact: true })
      .waitFor();
    await button("对话管理").click();
    await page.locator(".journey-history").waitFor();
    await button("技能地图").click();
    assert.equal(await local(), guest);
    await page.screenshot({
      path: `${out}/screenshots/account-atlas-${theme}.png`,
    });
  }
  passed("四主题的地图、路线、个人记忆和历史共用账号数据");
  assert.equal(await page.getByRole("button", { name: /^保存视图/ }).count(), 0);
  await button("查看节点 基础概念").click();
  await page.waitForFunction(async ({id,node}) => (await (await fetch(`/api/v1/goals/${id}/view-state`)).json()).focused_node_id === node,
    {id,node:events.items[0].node_id});
  const view = await read(`/goals/${id}/view-state`);
  assert(view.view_version >= 1);
  assert.equal(view.focused_node_id, events.items[0].node_id);
  const canvas = await page.locator('.react-flow').boundingBox();
  await page.mouse.move(canvas.x + 15, canvas.y + 150);
  await page.mouse.down();
  await page.mouse.move(canvas.x + 40, canvas.y + 160, {steps:5});
  await page.mouse.up();
  await page.waitForFunction(async ({id, version}) => (await (await fetch(`/api/v1/goals/${id}/view-state`)).json()).view_version > version,
    {id, version:view.view_version});
  assert.equal((await read(`/goals/${id}`)).graph_version, 1);
  await page.reload();
  await page.locator(".skill-node.reported.active").waitFor();
  assert.equal(
    await page.locator(".app").getAttribute("data-storage"),
    "account",
  );
  assert.equal(await local(), guest);
  passed("选择与拖动自动保存独立视图版本，刷新恢复账号及选中节点，无保存按钮");
  await button("查看节点 基础概念").click();
  await page
    .getByRole("button", { name: /AI 细分|细分知识点|继续细分/ })
    .first()
    .click();
  await page
    .getByRole("dialog", { name: "审阅账号候选", exact: true })
    .waitFor();
  await button("否决候选").click();
  await page.getByRole("dialog").waitFor({ state: "hidden" });
  assert.equal((await read(`/goals/${id}`)).graph_version, 1);
  passed("否决扩展保留正式图与自述");
  await page.getByRole("button", { name: /让 AI 细分这个节点/ }).click();
  await accept();
  assert.equal((await read(`/goals/${id}`)).graph_version, 2);
  await button("对话管理").click();
  await button("预览回退上一版").click();
  await accept();
  assert.equal((await read(`/goals/${id}`)).graph_version, 3);
  assert.equal((await read("/learner-events")).items.length, 1);
  passed("接受扩展及历史回退分别增加图版本，学习证据保留");
  await button("技能地图").click();
  await button("查看节点 基础概念").click();
  await button("自己补充知识点").click();
  await page.getByLabel("你希望添加什么？").fill("合成手动补充知识点");
  await button("预览补充").click();
  await accept();
  assert(
    (await read(`/goals/${id}/graph`)).nodes.some(
      (n) => n.title === "合成手动补充知识点",
    ),
  );
  passed("手动补充通过账号候选审阅后加入正式图");
  const beforeEdit = await read(`/goals/${id}`);
  await button("学习者设置").click();
  await button("修改能力起点与边界").click();
  assert.equal(
    await page.getByLabel("本次暂不学习", { exact: true }).inputValue(),
    "复杂部署",
  );
  await page
    .getByLabel("本次暂不学习", { exact: true })
    .fill("复杂部署、大规模训练");
  await button("保存边界").click();
  await page.getByRole("dialog").waitFor({ state: "hidden" });
  const edited = await read(`/goals/${id}`);
  assert.equal(edited.goal_version, beforeEdit.goal_version + 1);
  assert.equal(edited.graph_version, beforeEdit.graph_version);
  assert.equal((await read("/learner-events")).items.length, 1);
  assert.deepEqual(edited.spec.boundary.excluded_topics, [
    "复杂部署",
    "大规模训练",
  ]);
  passed("结构化边界可编辑并递增目标版本，图与学习记录保留");
  await button("账号空间").click();
  await button("退出账号").click();
  await page.locator('.app[data-storage="guest"]').waitFor();
  assert.equal(await local(), guest);
  await button("账号空间").click();
  await button("注册").click();
  await page
    .getByLabel("账号", { exact: true })
    .fill("atlas_other_" + Date.now());
  await page
    .getByLabel("密码", { exact: true })
    .fill("Synthetic-password-2026");
  await button("创建账号").click();
  await page.locator('.app[data-storage="account"]').waitFor();
  assert.equal(await page.locator(".react-flow__node").count(), 0);
  assert.equal((await read("/learner-events")).items.length, 0);
  passed("退出恢复本地演示，另一个账号不继承前一个账号的图或证据");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(400);
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await page.screenshot({
    path: `${out}/screenshots/account-atlas-mobile.png`,
  });
  assert.deepEqual(errors, []);
  passed("手机布局无横向溢出，浏览器没有运行时错误");
  await writeFile(
    out + "/account-atlas.json",
    JSON.stringify(
      { results, errors, checkedAt: new Date().toISOString() },
      null,
      2,
    ),
  );
} finally {
  await browser.close();
}
