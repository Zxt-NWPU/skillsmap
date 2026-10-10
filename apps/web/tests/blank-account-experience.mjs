// Real local HTTP + browser journey. Requires the isolated offline experience profile.
// No API interception, paid models, searches, daily database or delivery account writes.
import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import { chromium } from "playwright";

const url =
  process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173/?start=account";
assert.equal(new URL(url).hostname, "127.0.0.1");
const out = new URL(
  "../../../artifacts/reports/blank-account-experience-" + Date.now() + "/",
  import.meta.url,
);
await mkdir(out, { recursive: true });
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
const page = await context.newPage();
page.setDefaultTimeout(20000);
const errors = [],
  external = [],
  results = [];
const username = "qa_exp_" + Date.now(),
  password = "Synthetic_Experience_20261009";
const button = (name) => page.getByRole("button", { name, exact: true });
const field = (name) => page.getByLabel(name, { exact: true });
const read = (path) =>
  page.evaluate(async (path) => {
    const r = await fetch("/api/v1" + path);
    if (!r.ok) throw new Error("Read failed: " + path + " " + r.status);
    return r.json();
  }, path);
const pass = (name) => {
  results.push(name);
  console.log("PASS " + name);
};
const send = async (text) => {
  await field("向 AI 提问").fill(text);
  await button("发送问题").click();
  await page.waitForFunction(() => {
    const input = document.querySelector('[aria-label="向 AI 提问"]');
    return input?.value === "";
  });
};
const candidate = () =>
  page.getByRole("dialog", { name: "审阅账号候选", exact: true });
const openCandidate = async () => {
  const review = page
    .locator(".agent-action-card")
    .filter({ hasText: "地图候选" })
    .last()
    .getByRole("button", { name: "审查", exact: true });
  await Promise.race([candidate().waitFor(), review.waitFor()]);
  if (!(await candidate().isVisible())) await review.click();
  await candidate().waitFor();
};
const accept = async () => {
  await openCandidate();
  await page
    .getByRole("checkbox", { name: "我已阅读候选及来源提示", exact: true })
    .check();
  await button("接受变更").click();
  await candidate().waitFor({ state: "hidden" });
};
page.on("pageerror", (e) => errors.push(e.message));
page.on("request", (r) => {
  const target = new URL(r.url());
  if (
    ["http:", "https:"].includes(target.protocol) &&
    target.origin !== new URL(url).origin
  )
    external.push(target.origin + target.pathname);
});
let failure;
try {
  await page.goto(url);
  const profile = await read("/experience/status");
  assert.equal(profile.profile, "isolated-offline-experience");
  assert.equal(profile.model_calls_allowed, false);
  assert.equal(profile.search_calls_allowed, false);
  await button("登录 / 注册").click();
  await button("注册").click();
  await field("账号").fill(username);
  await field("密码").fill(password);
  await button("创建账号").click();
  await page
    .getByRole("heading", { name: "从一个学习目标开始", exact: true })
    .waitFor();
  assert.deepEqual(await read("/goals"), []);
  assert.deepEqual((await read("/learner-events")).items, []);
  assert.deepEqual(await read("/agent-conversations"), []);
  assert.deepEqual(await read("/rule-practices"), []);
  pass("真实注册后目标、地图、记录、练习和Agent会话均为空");

  await send("目标：学习Python。用途：制作一个数据整理工具。");
  const targetCard = page
    .locator(".agent-action-card")
    .filter({ hasText: "审查学习目标" })
    .last();
  await targetCard.getByRole("button", { name: "审查", exact: true }).click();
  const goalDialog = page.getByRole("dialog", {
    name: "一起明确学习目标",
    exact: true,
  });
  await goalDialog.waitFor();
  await field("学习目标").fill("Python数据整理");
  await field("目标领域").fill("编程");
  await field("目标用途").fill("整理CSV文件并导出汇总");
  await field("已有基础").fill("没有编程经验");
  await field("包含的内容").fill("Python基础、列表、文件读写");
  await field("暂不学习的内容").fill("模型训练");
  await field("希望达到的深度").selectOption("application");
  await field("完成标准与边界备注").fill("完成一个CSV整理脚本");
  await field("讲解偏好").fill("用小例子讲解");
  await button("保存草稿").click();
  await page
    .getByRole("checkbox", {
      name: "我已核对这份确认稿，同意创建目标",
      exact: true,
    })
    .check();
  await button("确认目标").click();
  await goalDialog.waitFor({ state: "hidden" });
  const goals = await read("/goals");
  assert.equal(goals.length, 1);
  const goalId = goals[0].goal_id;
  assert.equal(goals[0].graph_version, 0);
  const threads = await read("/agent-conversations?goal_id=" + goalId);
  assert.equal(threads.length, 1);
  assert.equal(threads[0].messages.length, 2);
  pass("Agent形成草稿，人工确认后建目标，原对话绑定且保留，未自动发布地图");

  await send("生成地图");
  await openCandidate();
  assert.equal((await read("/goals"))[0].graph_version, 0);
  await accept();
  await page.locator(".react-flow__node").first().waitFor();
  let graph = await read("/goals/" + goalId + "/graph");
  assert.equal(graph.graph_version, 1);
  assert.equal(graph.nodes.length, 12);
  assert.deepEqual(
    new Set(graph.edges.map((e) => e.relation)),
    new Set(["prerequisite", "composition", "application"]),
  );
  pass("后台真实离线队列生成候选，审查接受后才发布三类关系地图");

  const selectedNode = await page
    .locator(".react-flow__node")
    .nth(1)
    .getAttribute("data-id");
  await page.locator(".react-flow__node").nth(1).click();
  await send("细分这个节点");
  await openCandidate();
  await button("否决候选").click();
  await candidate().waitFor({ state: "hidden" });
  assert.equal(
    await page
      .locator(".skill-node.active")
      .evaluate((e) => e.closest(".react-flow__node").getAttribute("data-id")),
    selectedNode,
  );
  assert.equal((await read("/goals/" + goalId + "/graph")).graph_version, 1);
  await send("细分这个节点");
  await accept();
  graph = await read("/goals/" + goalId + "/graph");
  assert.equal(graph.graph_version, 2);
  assert.equal(graph.nodes.length, 15);
  pass("节点细分可否决或接受，正式图版本和节点数量正确");

  await send("下一步学习什么");
  await page
    .locator(".agent-action-card")
    .filter({ hasText: "下一步建议" })
    .last()
    .waitFor();
  await send("我学了Python列表");
  await page
    .locator(".agent-action-card")
    .filter({ hasText: "确认学习自述" })
    .last()
    .getByRole("button", { name: "审查", exact: true })
    .click();
  await field("学过的内容").fill("列表索引\n列表长度");
  await field("学习说明").fill("完成了两个列表练习");
  await button("确认保存自述").click();
  await page
    .getByRole("dialog", { name: "记录学习自述", exact: true })
    .waitFor({ state: "hidden" });
  let records = (await read("/learner-events")).items;
  assert.equal(records.length, 1);
  assert.equal(records[0].assessment, null);
  assert.equal(records[0].scope.capability_id, null);
  await page
    .locator(".agent-action-card")
    .filter({ hasText: "确认学习自述" })
    .last()
    .getByText("已完成", { exact: true })
    .waitFor();
  pass("Agent提议记录学习，用户确认范围和时间后保存，保持自述未验证");

  await button("关闭 AI 对话").click();
  await button("个人记忆").click();
  await page.locator(".journey-evidence summary").first().click();
  await button("更正这条自述").click();
  await field("学过的内容").fill("列表长度");
  await field("学习说明").fill("更正：仅完成列表长度练习");
  await button("保存更正").click();
  await page
    .getByRole("dialog", { name: "更正学习自述", exact: true })
    .waitFor({ state: "hidden" });
  records = (await read("/learner-events")).items;
  assert.equal(records.length, 2);
  assert.equal(records.filter((e) => e.supersedes_event_id).length, 1);
  await button("对话管理").click();
  await page
    .getByText(/已被更正/)
    .first()
    .waitFor();
  await button("学习路线").click();
  await page
    .getByRole("heading", { name: /学习路线|当前路线|下一步|前进路径/ })
    .first()
    .waitFor();
  pass("能力、历史与路线读取真实业务数据，更正追加并保留原记录");

  await button("技能地图").click();
  await page.locator(".react-flow__node").first().click();
  await button("简单自查").click();
  await field("选择练习").selectOption("check-python-list-length");
  await button("开始练习").click();
  await button("3").click();
  await button("提交答案").click();
  await page.getByText("本题通过", { exact: true }).first().waitFor();
  await button("继续学习").click();
  const practice = (await read("/rule-practices"))[0];
  assert.equal(practice.outcome.result, "passed");
  assert.equal(practice.outcome.independence, "unknown");
  assert.equal((await read("/learner-events")).items.length, 2);
  pass("本地规则练习保存题目与作答，本题通过不冒充已掌握证据");

  await button("与 AI 一起规划").first().click();
  await send("我学了字典，暂时准备记录");
  await page
    .locator(".agent-action-card")
    .filter({ hasText: "确认学习自述" })
    .last()
    .getByRole("button", { name: "暂不记录", exact: true })
    .click();
  await page
    .locator(".agent-action-card")
    .filter({ hasText: "确认学习自述" })
    .last()
    .getByText("已否决", { exact: true })
    .waitFor();
  assert.equal((await read("/learner-events")).items.length, 2);
  await send("回退到v1");
  await accept();
  const rolled = await read("/goals/" + goalId + "/graph");
  assert.equal(rolled.graph_version, 3);
  assert.equal(rolled.nodes.length, 12);
  assert.equal((await read("/learner-events")).items.length, 2);
  assert.equal((await read("/rule-practices")).length, 1);
  pass("提议可暂不采纳，对话回退产生新版本并保留学习和练习历史");

  await button("关闭 AI 对话").click();
  await page.locator(".react-flow__node").first().click();
  await button("自己补充知识点").click();
  await field("你希望添加什么？").fill("CSV读写实践");
  await button("预览补充").click();
  await accept();
  const manualGraph = await read("/goals/" + goalId + "/graph");
  assert.equal(manualGraph.graph_version, 4);
  assert.equal(manualGraph.nodes.length, 13);
  assert(manualGraph.nodes.some((n) => n.title === "CSV读写实践"));
  assert.equal((await read("/learner-events")).items.length, 2);
  pass("用户手动补充知识点仍经候选审查，不清空学习事件");
  const themed = {};
  for (const theme of ["game", "water", "galaxy", "cosmos"]) {
    await field("界面主题").selectOption(theme);
    await page.waitForFunction(
      () => !document.documentElement.dataset.themeSwitching,
    );
    assert.equal((await read("/goals/" + goalId + "/graph")).graph_version, 4);
    await button("对话管理").click();
    await page
      .getByText(practice.check.question, { exact: true })
      .first()
      .waitFor();
    await page.screenshot({
      path: new URL("history-" + theme + ".png", out).pathname.replace(
        /^\/([A-Za-z]:)/,
        "$1",
      ),
    });
    themed[theme] = await page.locator(".journey-view").evaluate((e) => {
      const b = e.getBoundingClientRect();
      return { left: b.left, top: b.top };
    });
    await button("技能地图").click();
  }
  assert.deepEqual(themed.game, themed.water);
  assert.deepEqual(themed.game, themed.galaxy);
  assert.deepEqual(themed.game, themed.cosmos);
  pass("四主题共享账号数据与页面位置，对话管理包含真实规则练习");

  await page.getByRole("button", { name: "导出", exact: true }).click();
  await page
    .getByRole("checkbox", {
      name: "包含最近 20 条规则练习（含作答）",
      exact: true,
    })
    .check();
  const downloadEvent = page.waitForEvent("download");
  await page.getByRole("button", { name: /技能图 JSON/ }).click();
  const download = await downloadEvent;
  const exportPath = new URL("account-export.json", out).pathname.replace(
    /^\/([A-Za-z]:)/,
    "$1",
  );
  await download.saveAs(exportPath);
  const { readFile } = await import("node:fs/promises");
  const exported = JSON.parse(await readFile(exportPath, "utf8"));
  assert.equal(exported.export_version, "1.1");
  assert.equal(exported.learner_events.length, 2);
  assert.equal(exported.rule_practices.length, 1);
  assert.equal(exported.graph.graph_version, 4);
  await page.getByRole("button", { name: "关闭弹窗", exact: true }).click();
  pass("实际下载账号图与完整更正历史，练习仅在勾选后进入1.1导出");

  await button("账号空间").click();
  await button("退出账号").click();
  await page.reload();
  await button("登录 / 注册").click();
  await field("账号").fill(username);
  await field("密码").fill(password);
  await button("登录工作台").click();
  await page.locator(".react-flow__node").first().waitFor();
  assert.equal((await read("/goals")).length, 1);
  assert.equal((await read("/learner-events")).items.length, 2);
  assert.equal((await read("/rule-practices")).length, 1);
  const restored = (await read("/agent-conversations?goal_id=" + goalId))[0];
  assert.equal(restored.goal_id, goalId);
  assert(restored.messages.some((m) => m.content === "回退到v1"));
  assert(
    restored.runs.every((r) => r.model_calls === 0 && r.search_calls === 0),
  );
  pass("退出并重新登录后恢复目标、图、学习记录、练习和Agent对话");

  assert.deepEqual(errors, []);
  assert.deepEqual(external, []);
  pass("全程无页面异常、外部浏览器请求、真实模型和搜索");
} catch (e) {
  failure = e;
  await page.screenshot({
    path: new URL("failure.png", out).pathname.replace(/^\/([A-Za-z]:)/, "$1"),
    fullPage: true,
  });
} finally {
  const body = await page
    .locator("body")
    .innerText()
    .catch(() => "");
  await writeFile(
    new URL("report.json", out),
    JSON.stringify(
      {
        results,
        errors,
        external,
        failure: failure?.message,
        body: failure ? body : undefined,
        username,
        delivery_account_used: false,
        actual_model_calls: 0,
        actual_search_calls: 0,
      },
      null,
      2,
    ),
  );
  await browser.close();
}
if (failure) throw failure;
