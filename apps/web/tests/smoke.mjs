import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import { chromium } from "playwright";

const browser = await chromium.launch({
  executablePath:
    process.env.SKILLSMAP_BROWSER_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const context = await browser.newContext({
  viewport: { width: 1440, height: 960 },
  reducedMotion: "reduce",
  acceptDownloads: true,
});
const page = await context.newPage();
// Mock workflow regression is independent of the developer's AI configuration.
await page.route("**/api/v1/ai/status", (route) =>
  route.fulfill({
    json: {
      enabled: false,
      text_ready: false,
      vision_ready: false,
      search_ready: false,
      text_model: "glm-4.7-flash",
      vision_model: "glm-4.6v-flash",
      search_depth: "basic",
    },
  }),
);
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
const results = [];
const state = () =>
  page.evaluate(() =>
    JSON.parse(localStorage.getItem("skillsmap.prototype.v1")),
  );
const active = async () => {
  const w = await state();
  return w.goals.find((g) => g.id === w.activeGoalId);
};
const closeModal = () =>
  page.getByRole("button", { name: "关闭弹窗", exact: true }).click();
const run = async (name, fn) => {
  await fn();
  results.push({ name, result: "pass" });
  console.log("PASS:", name);
};
await mkdir("../../artifacts/reports/web-prototype/screenshots", {
  recursive: true,
});
try {
  await page.goto(process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173");
  await page
    .getByRole("heading", { name: "理解并应用大模型", exact: true })
    .waitFor();
  await run("初始图、三类关系及本地模拟标识", async () => {
    const g = await active();
    assert.equal(g.skills.length, 12);
    assert.deepEqual([...new Set(g.links.map((l) => l.relation))].sort(), [
      "application",
      "composition",
      "prerequisite",
    ]);
    assert.equal(await page.locator(".react-flow__node").count(), 9);
    await page.getByText("本地原型 · 模拟 AI", { exact: true }).waitFor();
    // The approved game prototype opens the selected node panel on desktop.
    assert.equal(await page.locator(".detail-panel").count(), 1);
    const mapSize = await page.locator(".map-region").boundingBox();
    assert.ok(mapSize.width >= 1400 && mapSize.height >= 900);
  });
  await run("语义缩放／展开只改变视图，不修改图和学习事件", async () => {
    const before = await state();
    await page.getByRole("button", { name: "显示知识点", exact: true }).click();
    assert.equal(await page.locator(".react-flow__node").count(), 12);
    const after = await state();
    assert.deepEqual(after.events, before.events);
    assert.deepEqual(after.goals[0].skills, before.goals[0].skills);
    assert.equal(after.goals[0].version, 1);
    await page.getByRole("button", { name: "收起知识点", exact: true }).click();
  });
  await run("层级布局与地图切换，不修改底层关系", async () => {
    const before = await active();
    const styleBefore = await page
      .locator(".react-flow__node")
      .first()
      .getAttribute("style");
    await page.getByRole("button", { name: "层级结构", exact: true }).click();
    await page.locator(".skill-node.vertical").first().waitFor();
    assert.notEqual(
      await page.locator(".react-flow__node").first().getAttribute("style"),
      styleBefore,
    );
    assert.deepEqual((await active()).links, before.links);
    await page.screenshot({
      path: "../../artifacts/reports/web-prototype/screenshots/tree.png",
    });
    await page.getByRole("button", { name: "探索地图", exact: true }).click();
    assert.equal(await page.locator(".skill-node.vertical").count(), 0);
  });
  await run("拒绝图扩展，不影响正式图", async () => {
    await page
      .getByRole("button", { name: "查看节点 Transformer", exact: true })
      .click();
    await page
      .getByRole("button", { name: "让 AI 细分这个节点", exact: true })
      .click();
    await page.getByRole("dialog", { name: "先看看，再决定" }).waitFor();
    await page.screenshot({
      path: "../../artifacts/reports/web-prototype/screenshots/patch-preview.png",
    });
    await page
      .getByRole("button", { name: "拒绝这次变更", exact: true })
      .click();
    assert.equal((await active()).skills.length, 12);
    assert.equal((await active()).version, 1);
  });
  await run("自述与局部自查分开保存，重复提交按钮关闭", async () => {
    await page.getByRole("button", { name: "我已学过", exact: true }).click();
    await page
      .getByLabel("学习说明", { exact: true })
      .fill("合成自述：完成节点范围学习");
    await page
      .getByRole("button", { name: "确认保存自述", exact: true })
      .click();
    await page.getByRole("button", { name: "简单自查", exact: true }).click();
    await page
      .getByRole("button", {
        name: "根据当前输入，动态关注相关位置",
        exact: false,
      })
      .click();
    await page.getByRole("button", { name: "提交答案", exact: true }).click();
    await page.getByText("这道题答对了", { exact: true }).waitFor();
    assert.equal(
      await page.getByRole("button", { name: "提交答案", exact: true }).count(),
      0,
    );
    await page.getByRole("button", { name: "继续学习", exact: true }).click();
    const w = await state();
    assert.equal(w.events.length, 3);
    assert.equal(w.events.at(-1).coverage, "注意力机制的基本作用");
    assert.equal(w.events.at(-1).type, "check");
  });
  await run("接受细分，新增节点不继承父节点状态", async () => {
    await page
      .getByRole("button", { name: "让 AI 细分这个节点", exact: true })
      .click();
    await page
      .getByRole("button", { name: "接受并更新地图", exact: true })
      .click();
    const g = await active();
    assert.equal(g.version, 2);
    assert.equal(g.skills.length, 15);
    assert.equal((await state()).events.length, 3);
    const w = await state();
    const added = g.skills.filter((s) => s.id.includes(":new:"));
    assert.equal(added.length, 3);
    assert.ok(added.every((s) => !w.events.some((e) => e.nodeId === s.id)));
    const oldChildren = g.skills.filter(
      (s) => s.parent === added[0].parent && !s.id.includes(":new:"),
    );
    assert.ok(
      added.every((s) =>
        oldChildren.every((old) => s.position.y >= old.position.y + 210),
      ),
    );
  });
  await run("手动扩展先预览，再确认", async () => {
    await page
      .getByRole("button", { name: "自己补充知识点", exact: true })
      .click();
    await page
      .getByRole("textbox", { name: "你希望添加什么？" })
      .fill("我自己的小练习");
    await page.getByRole("button", { name: "预览补充", exact: true }).click();
    await page.getByText("我自己的小练习", { exact: true }).waitFor();
    await page
      .getByRole("button", { name: "接受并更新地图", exact: true })
      .click();
    assert.equal((await active()).skills.length, 16);
  });
  await run("回退只恢复结构，保留学习事件", async () => {
    const before = await state();
    await page.getByRole("button", { name: "对话管理", exact: true }).click();
    await page
      .getByRole("button", { name: "预览回退上一版", exact: true })
      .click();
    await page
      .getByRole("button", { name: "确认回退结构", exact: true })
      .click();
    assert.equal((await active()).skills.length, 15);
    assert.equal((await active()).version, 4);
    assert.deepEqual((await state()).events, before.events);
  });
  await run("刷新恢复当前图版本与证据", async () => {
    const before = await state();
    await page.reload();
    await page
      .getByRole("heading", { name: "理解并应用大模型", exact: true })
      .waitFor();
    assert.equal((await active()).version, 4);
    assert.deepEqual((await state()).events, before.events);
  });
  await run("模拟版本冲突阻止接受", async () => {
    await page
      .getByRole("button", { name: "查看节点 Transformer", exact: true })
      .click();
    await page
      .getByRole("button", { name: "模拟状态设置", exact: true })
      .click();
    if (!(await page.locator(".developer-options").getAttribute("open"))) await page.locator(".developer-options summary").click();
    await page.getByLabel("模拟服务场景").selectOption("conflict");
    await closeModal();
    await page
      .getByRole("button", { name: "让 AI 细分这个节点", exact: true })
      .click();
    await page.getByRole("dialog", { name: "先看看，再决定" }).waitFor();
    assert.equal(
      await page
        .getByRole("button", { name: "接受并更新地图", exact: true })
        .isDisabled(),
      true,
    );
    await page
      .getByRole("button", { name: "拒绝这次变更", exact: true })
      .click();
    assert.equal((await active()).version, 4);
  });
  await run("模拟超时保留有效图与证据", async () => {
    await page
      .getByRole("button", { name: "模拟状态设置", exact: true })
      .click();
    if (!(await page.locator(".developer-options").getAttribute("open"))) await page.locator(".developer-options summary").click();
    await page.getByLabel("模拟服务场景").selectOption("timeout");
    await closeModal();
    const before = await state();
    await page
      .getByRole("button", { name: "让 AI 细分这个节点", exact: true })
      .click();
    await page
      .getByText("模拟细分超时，已保留当前图和学习记录。", { exact: true })
      .waitFor();
    assert.deepEqual((await state()).events, before.events);
    assert.equal((await active()).version, 4);
    await page
      .getByRole("button", { name: "模拟状态设置", exact: true })
      .click();
    if (!(await page.locator(".developer-options").getAttribute("open"))) await page.locator(".developer-options summary").click();
    await page.getByLabel("模拟服务场景").selectOption("normal");
    await closeModal();
  });
  await run("缺来源候选明确提示，拒绝后图不变", async () => {
    await page
      .getByRole("button", { name: "模拟状态设置", exact: true })
      .click();
    if (!(await page.locator(".developer-options").getAttribute("open"))) await page.locator(".developer-options summary").click();
    await page.getByLabel("模拟服务场景").selectOption("no-source");
    await closeModal();
    await page
      .getByRole("button", { name: "让 AI 细分这个节点", exact: true })
      .click();
    await page
      .getByRole("dialog")
      .getByText(/来源不足：/)
      .waitFor();
    await page
      .getByRole("button", { name: "拒绝这次变更", exact: true })
      .click();
    assert.equal((await active()).version, 4);
    await page
      .getByRole("button", { name: "模拟状态设置", exact: true })
      .click();
    if (!(await page.locator(".developer-options").getAttribute("open"))) await page.locator(".developer-options summary").click();
    await page.getByLabel("模拟服务场景").selectOption("normal");
    await closeModal();
  });
  await run("已有目标边界可调整，图与证据保留", async () => {
    const before = await state();
    await page
      .getByRole("button", { name: "模拟状态设置", exact: true })
      .click();
    await page
      .getByRole("button", { name: "修改能力起点与边界", exact: true })
      .click();
    await page
      .getByRole("textbox", { name: "学习边界与深度" })
      .fill("先做一个本地智能体，不涉及模型训练");
    await page.getByRole("button", { name: "保存边界", exact: true }).click();
    assert.equal(
      (await active()).boundary,
      "先做一个本地智能体，不涉及模型训练",
    );
    assert.equal((await active()).version, 4);
    assert.deepEqual((await state()).events, before.events);
  });
  await run("模拟答疑支持自定义讲解偏好", async () => {
    if (!(await page.locator(".agent-pane").isVisible()))
      await page
        .getByRole("button", { name: "与 AI 一起规划", exact: true }).first()
        .click();
    await page.getByLabel("对话选项", {exact:true}).click();
    await page.locator(".agent-preferences summary").click();
    await page.getByLabel("自定义讲解方式").fill("用厨房做饭的例子");
    await page
      .getByRole("textbox", { name: "向 AI 提问" })
      .fill("注意力应该怎么理解？");
    await page.getByRole("button", { name: "发送问题", exact: true }).click();
    await page.getByText(/【模拟讲解 · 用厨房做饭的例子】/).waitFor();
    await page.screenshot({
      path: "../../artifacts/reports/web-prototype/screenshots/tutor.png",
    });
    await page
      .getByRole("button", { name: "关闭 AI 对话", exact: true })
      .click();
  });
  await run("JSON 与 Markdown 导出可读且标记原型", async () => {
    await page.getByRole("button", { name: "导出", exact: true }).click();
    const downloaded = page.waitForEvent("download");
    await page
      .getByRole("button", { name: "技能图 JSON", exact: false })
      .click();
    const d = await downloaded;
    const stream = await d.createReadStream();
    let text = "";
    for await (const chunk of stream) text += chunk.toString();
    const parsed = JSON.parse(text);
    assert.equal(parsed.prototype, true);
    assert.equal(parsed.goal.version, 4);
    assert.equal(parsed.events.length, 3);
    assert.equal(parsed.contract_preview.contract_version, "0.2.0");
    assert.equal(parsed.contract_preview.graph.content_status, "mock");
    assert.equal(
      parsed.contract_preview.graph.nodes.length,
      parsed.goal.skills.length,
    );
    assert.ok(
      parsed.contract_preview.graph.nodes.every(
        (node) => node.scope.capability_id === null,
      ),
    );
    await writeFile(
      "../../artifacts/reports/web-prototype/contract-export.json",
      JSON.stringify(parsed.contract_preview, null, 2),
    );
    const mdPromise = page.waitForEvent("download");
    await page
      .getByRole("button", { name: "学习路线 Markdown", exact: false })
      .click();
    const md = await mdPromise;
    const mdStream = await md.createReadStream();
    let mdText = "";
    for await (const chunk of mdStream) mdText += chunk.toString();
    assert.ok(mdText.includes("# 理解并应用大模型"));
    assert.ok(mdText.includes("模拟"));
    await closeModal();
  });
  await run("开放目标输入与两轮澄清，新增目标持久化", async () => {
    await page
      .getByRole("button", { name: "创建学习目标", exact: true })
      .click();
    await page
      .getByRole("textbox", { name: "我想学习", exact: true })
      .fill("学习摄影");
    await page
      .getByRole("textbox", { name: "希望把它用在什么地方？" })
      .fill("拍好旅行中的照片");
    await page.getByRole("button", { name: "继续", exact: true }).click();
    await page
      .getByRole("textbox", { name: "你现在会什么？" })
      .fill("只使用过手机拍照");
    await page
      .getByRole("textbox", { name: "学习边界与深度" })
      .fill("先掌握构图，不学习商业后期");
    await page.getByRole("textbox", { name: "所属领域" }).fill("摄影");
    await page
      .getByRole("button", { name: "生成演示地图", exact: true })
      .click();
    await page
      .getByRole("heading", { name: "学习摄影", exact: true })
      .waitFor();
    assert.equal((await state()).goals.length, 3);
    assert.equal((await active()).domain, "摄影");
  });
  await run("跨领域树切换与同领域合并预览", async () => {
    await page
      .getByRole("button", { name: /理解并应用大模型.*人工智能/ })
      .click();
    await page
      .getByRole("button", { name: "创建学习目标", exact: true })
      .click();
    await page
      .getByRole("textbox", { name: "我想学习", exact: true })
      .fill("构建我的智能体");
    await page.getByRole("button", { name: "继续", exact: true }).click();
    await page.getByRole("textbox", { name: "所属领域" }).fill("人工智能");
    await page
      .getByRole("button", { name: "生成演示地图", exact: true })
      .click();
    await page
      .getByRole("heading", { name: "构建我的智能体", exact: true })
      .waitFor();
    await page
      .getByRole("button", { name: "查看节点 综合实践", exact: true })
      .click();
    await page
      .getByRole("button", { name: "预览同领域树合并", exact: true })
      .click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: /理解并应用大模型.*节点/ })
      .click();
    await page
      .getByRole("button", { name: "接受并更新地图", exact: true })
      .click();
    assert.equal((await active()).version, 2);
    assert.equal((await state()).goals.length, 4);
    assert.equal((await state()).events.length, 3);
  });
  await run("窄屏无横向溢出，可收起详情并用列表访问", async () => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page
      .getByRole("button", { name: "收起节点详情", exact: true })
      .click();
    await page
      .getByRole("button", { name: "打开节点列表", exact: true })
      .click();
    assert.equal(
      await page.evaluate(
        () => document.documentElement.scrollWidth > window.innerWidth,
      ),
      false,
    );
    await page.screenshot({
      path: "../../artifacts/reports/web-prototype/screenshots/mobile.png",
    });
    await page.locator(".route-item").first().click();
    await page.locator(".detail-panel").waitFor();
    assert.equal(
      await page.evaluate(
        () => document.documentElement.scrollWidth > window.innerWidth,
      ),
      false,
    );
  });
  await run("水面持续流动、鼠标涟漪与减少动效", async () => {
    const motionContext = await browser.newContext({
      viewport: { width: 1440, height: 960 },
      reducedMotion: "no-preference",
    });
    const p = await motionContext.newPage();
    p.on("pageerror", (e) => errors.push(e.message));
    await p.goto(process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173");
    await p
      .getByRole("heading", { name: "理解并应用大模型", exact: true })
      .waitFor();
    await p
      .getByRole("combobox", { name: "界面主题", exact: true })
      .selectOption("water");
    await p.waitForFunction(
      () => !document.documentElement.dataset.themeSwitching,
    );
    await p.waitForFunction(
      () =>
        Number(document.querySelector(".water-caustics")?.dataset.frames) > 2,
    );
    const before = await p
      .locator(".water-caustics")
      .getAttribute("data-frames");
    await p.mouse.move(750, 730);
    await p.waitForFunction(
      () =>
        Number(document.querySelector(".water-caustics")?.dataset.ripples) > 0,
    );
    assert.notEqual(
      await p.locator(".water-caustics").getAttribute("data-frames"),
      before,
    );
    assert.equal(
      await p
        .locator(".node-orb")
        .first()
        .evaluate((el) => getComputedStyle(el).animationName),
      "node-buoy",
    );
    await p.screenshot({
      path: "../../artifacts/reports/web-prototype/screenshots/water-motion.png",
    });
    await p.getByRole("button", { name: "模拟状态设置", exact: true }).click();
    await p.getByLabel("减少动效").check();
    await p.waitForTimeout(120);
    const staticFrames = await p
      .locator(".water-caustics")
      .getAttribute("data-frames");
    await p.waitForTimeout(180);
    assert.equal(
      await p.locator(".water-caustics").getAttribute("data-frames"),
      staticFrames,
    );
    assert.equal(
      await p
        .locator(".node-orb")
        .first()
        .evaluate((el) => getComputedStyle(el).animationName),
      "none",
    );
    await motionContext.close();
  });
  await run("异常本地数据不被自动覆盖", async () => {
    const p = await context.newPage();
    await p.goto(process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173");
    await p.evaluate(() =>
      localStorage.setItem("skillsmap.prototype.v1", "broken-local-data"),
    );
    await p.reload();
    await p.getByText(/本地记录格式异常/).waitFor();
    assert.equal(
      await p.evaluate(() => localStorage.getItem("skillsmap.prototype.v1")),
      "broken-local-data",
    );
    await p.close();
  });
  assert.deepEqual(errors, [], "Browser runtime errors");
  await writeFile(
    "../../artifacts/reports/web-prototype/smoke-results.json",
    JSON.stringify(
      {
        at: new Date().toISOString(),
        browser: "Local Chrome headless",
        passed: results.length,
        results,
        runtimeErrors: errors,
      },
      null,
      2,
    ),
  );
  console.log(`${results.length} checks passed; no runtime errors.`);
} finally {
  await browser.close();
}
