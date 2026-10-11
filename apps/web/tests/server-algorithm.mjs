import { learningAdviceFixture } from "./learning-advice-fixture.mjs";
import assert from "node:assert/strict";
import { readFile, mkdir, writeFile } from "node:fs/promises";
import { chromium } from "playwright";

// UI contract fixtures only. Actual HTTP/PostgreSQL tests live in tests/integration.
const fixture = async (name) =>
  JSON.parse(
    await readFile(
      new URL(
        `../../../packages/contracts/examples/${name}.json`,
        import.meta.url,
      ),
      "utf8",
    ),
  );
const graph = await fixture("normal-graph");
const pending = await fixture("source-missing");
const goal = {
  goal_id: graph.goal_id,
  goal_version: 1,
  graph_version: 1,
  status: "confirmed",
  confirmed_at: "2026-10-04T00:00:00Z",
  spec: {
    title: "合成契约测试目标",
    domain: "测试",
    purpose: "验证界面状态",
    current_level: "合成输入",
    boundary: {
      included_topics: ["基础"],
      excluded_topics: [],
      target_depth: "basic",
      notes: "无排除项",
    },
    explanation_preference: "示例",
  },
};
const view = {
  view_version: 0,
  layout: "map",
  positions: [],
  viewport: { x: 0, y: 0, zoom: 0.65 },
  focused_node_id: null,
};
const browser = await chromium.launch({
  executablePath:
    process.env.SKILLSMAP_BROWSER_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const page = await browser.newPage({
  viewport: { width: 1440, height: 1000 },
  reducedMotion: "reduce",
});
const errors = [],
  results = [];
let mode = "member_b_offline",
  verified = false;
let eventItems = [];
const passed = (label) => {
  results.push(label);
  console.log("PASS " + label);
};
page.on("pageerror", (error) => errors.push(error.message));
page.setDefaultTimeout(15000);
await page.route("**/api/v1/**", async (route) => {
  const path = new URL(route.request().url()).pathname.replace("/api/v1", "");
  let value;
  if (path === "/auth/session")
    value = {
      user: { user_id: "synthetic-ui-user", username: "synthetic_ui" },
      csrf_token: "synthetic-ui-csrf",
      algorithm_mode: mode,
    };
  else if (path === "/goals") value = [goal];
  else if (path === "/learner-events")
    value = { items: eventItems, next_cursor: null };
  else if (path.endsWith("/patch-proposals"))
    value = [
      {
        ...pending,
        goal_id: goal.goal_id,
        base_goal_version: goal.goal_version,
        base_graph_version: goal.graph_version,
        validation: {
          ...pending.validation,
          semantic: verified ? "passed" : "pending",
        },
        content_status: verified ? "mock" : "source_missing",
      },
    ];
  else if (path.endsWith("/view-state")) value = view;
  else if (path.endsWith("/graph-versions")) value = [];
  else if (path.endsWith("/jobs")) value = [];
  else if (path.endsWith("/learning-advice")) value = learningAdviceFixture(goal,graph,[]);
  else if (path.endsWith("/graph")) value = graph;
  else if (path === `/goals/${goal.goal_id}`) value = goal;
  else throw new Error("Unexpected UI test request: " + path);
  await route.fulfill({ json: value });
});
const open = async () => {
  await page.goto(
    process.env.SKILLSMAP_WEB_TEST_URL || "http://127.0.0.1:4173/",
  );
  await page.getByRole("button", { name: "账号空间", exact: true }).click();
  await page.getByRole("button", { name: "高级账号管理", exact: true }).click();
  await page.getByRole("button", { name: /^审阅/ }).first().click();
  await page.getByRole("dialog").waitFor();
};
try {
  await open();
  assert(
    await page.getByText("基础算法 · 未接入模型 · 服务器保存").isVisible(),
  );
  assert(await page.getByText("候选待复核，可预览或否决").isVisible());
  passed("B离线模式与待复核提示明确显示");
  await page.getByRole("checkbox").check();
  assert(
    await page
      .getByRole("button", { name: "接受变更", exact: true })
      .isDisabled(),
  );
  assert(
    await page
      .getByRole("button", { name: "否决候选", exact: true })
      .isEnabled(),
  );
  passed("确认警告不能绕过待复核状态，否决仍可操作");
  await open();
  assert(
    await page
      .getByRole("button", { name: "接受变更", exact: true })
      .isDisabled(),
  );
  passed("刷新后待复核接受限制仍生效");
  mode = "mock";
  verified = true;
  await open();
  assert(await page.getByText("演示算法 · 服务器保存").isVisible());
  assert(
    await page
      .getByRole("button", { name: "接受变更", exact: true })
      .isDisabled(),
  );
  await page.getByRole("checkbox").check();
  assert(
    await page
      .getByRole("button", { name: "接受变更", exact: true })
      .isEnabled(),
  );
  passed("既有演示模式保留警告确认与接受操作");
  mode = "member_b_offline";
  verified = false;
  const node = graph.nodes[0];
  eventItems = [
    {
      event_id: "synthetic-other-scope",
      goal_id: goal.goal_id,
      node_id: node.node_id,
      scope: { ...node.scope, context: node.scope.context + "另一个应用场景" },
      kind: "self_report",
      note: "合成证据：只适用于另一个场景",
      occurred_at: "2026-10-04T00:00:00Z",
      recorded_at: "2026-10-04T00:00:00Z",
      supersedes_event_id: null,
      assessment: null,
    },
  ];
  await page.goto(
    process.env.SKILLSMAP_WEB_TEST_URL || "http://127.0.0.1:4173/",
  );
  await page.getByRole("button", { name: "账号空间", exact: true }).click();
  await page
    .getByRole("button", { name: "进入账号工作台", exact: true })
    .click();
  await page.locator('.app[data-storage="account"]').waitFor();
  await page.locator(".react-flow__node").first().waitFor();
  assert.equal(await page.locator(".skill-node.reported").count(), 0);
  passed("主工作台不按同名节点自动转移不同 scope 的学习自述");
  await page.getByRole("button", { name: "审阅候选", exact: true }).click();
  await page.getByRole("checkbox").check();
  assert(
    await page
      .getByRole("button", { name: "接受变更", exact: true })
      .isDisabled(),
  );
  assert(
    await page
      .getByRole("button", { name: "否决候选", exact: true })
      .isEnabled(),
  );
  passed("主工作台同样禁止接受 B 待复核候选");
  await page.getByRole("button", { name: "关闭弹窗", exact: true }).click();
  mode = "member_b_model";
  eventItems = [
    {
      ...eventItems[0],
      event_id: "synthetic-wide",
      scope: node.scope,
      note: "合成旧范围声明",
    },
    {
      ...eventItems[0],
      event_id: "synthetic-narrow",
      scope: { ...node.scope, coverage: ["合成更窄范围"] },
      note: "合成新范围声明",
      supersedes_event_id: "synthetic-wide",
    },
  ];
  await page.getByRole("button", { name: "刷新账号", exact: true }).click();
  await page.getByRole("button", { name: "个人记忆", exact: true }).click();
  await page.getByText("合成新范围声明", { exact: true }).first().waitFor();
  assert.equal(
    await page.getByText("合成旧范围声明", { exact: true }).count(),
    0,
  );
  await page.getByRole("button", { name: "返回地图", exact: true }).click();
  assert.equal(await page.locator(".skill-node.reported").count(), 0);
  await page.getByText(/账号工作台 · 模型生成 · 待复核/).waitFor();
  passed("模型模式明确展示，更正后的窄范围不再点亮旧范围节点或能力卡");
  await page.getByRole("button", { name: "对话管理", exact: true }).click();
  await page.getByText(/合成旧范围声明 · 已被更正/).waitFor();
  passed("被更正的原始声明保留在审计历史并标明失效");
  await page.getByRole("button", { name: "返回地图", exact: true }).click();
  await page.route("**/api/v1/auth/session", (route) =>
    route.fulfill({
      json: { user: null, csrf_token: "", algorithm_mode: mode },
    }),
  );
  await page.getByRole("button", { name: "刷新账号", exact: true }).click();
  await page
    .getByRole("button", { name: "登录 / 注册", exact: true })
    .waitFor();
  assert.equal(await page.locator(".react-flow__node").count(), 0);
  await page.getByRole("button", { name: "个人记忆", exact: true }).click();
  assert.equal(await page.locator(".journey-proof").count(), 0);
  passed("会话失效立即清空主工作台的图和个人证据");
  assert.deepEqual(errors, []);
  const root = new URL(
    "../../../artifacts/reports/web-prototype/",
    import.meta.url,
  );
  await mkdir(root, { recursive: true });
  await writeFile(
    new URL("server-algorithm.json", root),
    JSON.stringify(
      {
        input_kind: "synthetic_http_contract_fixtures",
        results,
        errors,
        limitations:
          "UI only; no real model, network resources, account persistence or learning effect verified here.",
      },
      null,
      2,
    ),
  );
} finally {
  await browser.close();
}
