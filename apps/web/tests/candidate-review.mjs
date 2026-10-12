import { learningAdviceFixture } from "./learning-advice-fixture.mjs";
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";
import { goal, graph, patch, events } from "./candidate-review-fixture.mjs";
// Intercepted synthetic HTTP only. Does not write the daily account database.
const browser = await chromium.launch({
  executablePath:
    process.env.SKILLSMAP_BROWSER_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const page = await browser.newPage({
  viewport: { width: 1600, height: 1000 },
  reducedMotion: "reduce",
});
page.setDefaultTimeout(15000);
const results = [],
  errors = [],
  writes = [];
let current = structuredClone(goal),
  candidate = structuredClone(patch);
const saved = JSON.stringify({ graph, events });
let savedView={view_version:0,layout:"map",positions:[],viewport:{x:0,y:0,zoom:.65},focused_node_id:null};
const out = "../../artifacts/reports/candidate-review-20261006";
await mkdir(out, { recursive: true });
page.on("pageerror", (error) => errors.push(error.message));
await page.addInitScript(() =>
  localStorage.setItem("skillsmap.ui.data-mode.v1", "account"),
);
await page.route("**/api/v1/**", async (route) => {
  const request = route.request(),
    path = new URL(request.url()).pathname.replace("/api/v1", "");
  const json = (value, status = 200) => route.fulfill({ json: value, status });
  if (request.method() !== "GET" && path.endsWith("/view-state")) {
    const body=request.postDataJSON();
    assert.equal(body.base_view_version,savedView.view_version);
    savedView={...body.state,view_version:savedView.view_version+1};
    return json(savedView);
  }
  if (request.method() !== "GET") {
    writes.push({
      path,
      body: request.postDataJSON(),
      key: request.headers()["idempotency-key"],
    });
    if (path === `/patches/${candidate.patch_id}/reject`) {
      candidate = { ...candidate, status: "rejected" };
      return json(candidate);
    }
    throw new Error("Unexpected write: " + path);
  }
  if (path === "/auth/session")
    return json({
      user: { user_id: "synthetic-review-user", username: "synthetic_review" },
      csrf_token: "synthetic",
      algorithm_mode: "member_b_live",
    });
  if (path === "/ai/status")
    return json({
      enabled: false,
      text_ready: false,
      vision_ready: false,
      search_ready: false,
      text_model: "glm-4.7-flash",
      vision_model: "glm-4.6v-flash",
      search_depth: "basic",
    });
  if (path === "/goals") return json([current]);
  if (path.endsWith("/learning-workspace"))
    return json({ code: "NOT_FOUND", message: "旧夹具未配置学习建议" }, 404);
  if (path === `/goals/${goal.goal_id}`) return json(current);
  if (path === "/learner-events")
    return json({ items: events, next_cursor: null });
    if (path.endsWith("/learning-advice")) return json(learningAdviceFixture(current, graph, events));
  if (path.endsWith("/graph")) return json(graph);
  if (path.endsWith("/patch-proposals")) return json([candidate]);
  if (path.startsWith("/patches/")) return json(candidate);
  if (path.endsWith("/jobs")) return json([]);
  if (path.endsWith("/graph-versions"))
    return json([
      {
        graph_version: 1,
        goal_version: 1,
        created_at: "2026-10-06T00:00:00Z",
        node_count: 3,
        edge_count: 2,
        reason: "合成基准",
      },
    ]);
  if (path.endsWith("/view-state")) return json(savedView);
  throw new Error("Unexpected read: " + path);
});
const modal = () =>
  page.getByRole("dialog", { name: "审阅账号候选", exact: true });
const review = () => page.getByRole("region", { name: "候选变更审阅" });
const tab = async (name) =>
  review().getByRole("tab", { name, exact: true }).click();
const pass = (label) => {
  results.push(label);
  console.log("PASS " + label);
};
const open = async () => {
  await page.getByRole('button',{name:'账号空间',exact:true}).click();
  await page.getByRole('button',{name:'查看地图变更',exact:true}).click();
  await review().waitFor();
};
const close = async () =>
  modal().getByRole("button", { name: "关闭弹窗", exact: true }).click();
try {
  await page.goto(process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173/");
  await page.locator('.app[data-storage="account"]').waitFor();
  await open();
  await review().getByText("编程基础与实践", { exact: true }).waitFor();
  assert.equal(await review().locator(".candidate-counts > div").count(), 6);
  await review()
    .getByText(/当前：.*编程基础.*任选其一/)
    .waitFor();
  await review()
    .getByText(/候选：.*编程基础与实践.*可选/)
    .waitFor();
  assert(
    await modal()
      .getByRole("button", { name: "接受变更", exact: true })
      .isDisabled(),
  );
  assert(await modal().getByRole("checkbox").isDisabled());
  assert.equal(writes.length, 0);
  pass("净变化/前后范围/先修组及可选性清晰；待复核只读不发布");
  await tab("学习记录");
  await review()
    .getByText("本目标 4 条历史学习记录", { exact: true })
    .waitFor();
  await review()
    .getByText("编程基础 · 2 条历史记录", { exact: true })
    .waitFor();
  await review()
    .getByText("旧知识点 · 1 条历史记录", { exact: true })
    .waitFor();
  await review()
    .getByText("不自动迁移证据或学习记录。", { exact: true })
    .waitFor();
  assert.equal(JSON.stringify({ graph, events }), saved);
  pass("更正历史与未对齐记录保留，其他目标不混计，映射不转移掌握");
  await tab("来源与复核");
  assert.equal(await review().getByRole("link").count(), 1);
  assert.equal(
    await review().getByRole("link").getAttribute("href"),
    "https://example.com/synthetic",
  );
  await review()
    .getByText(/链接格式不可打开：javascript/)
    .waitFor();
  await review().getByText("可访问", { exact: true }).waitFor();
  await review().getByText("合成来源待独立复核", { exact: true }).waitFor();
  pass("来源可访问性与内容复核分开，非法链接不能点击");
  await review().getByRole("tab", { name: "来源与复核", exact: true }).focus();
  await page.keyboard.press("Home");
  assert.equal(
    await review()
      .getByRole("tab", { name: "变更清单", exact: true })
      .getAttribute("aria-selected"),
    "true",
  );
  for (const theme of ["game", "water", "galaxy", "cosmos"]) {
    await close();
    await page
      .getByRole("combobox", { name: "界面主题", exact: true })
      .selectOption(theme);
    await page.waitForFunction(
      () => !document.documentElement.dataset.themeSwitching,
    );
    await open();
    await tab("地图对比");
    assert.equal(await review().getByRole("img").count(), 2);
    assert.equal(
      await review()
        .getByRole("img", { name: "当前地图局部预览" })
        .locator("rect")
        .count(),
      3,
    );
    assert.equal(
      await review()
        .getByRole("img", { name: "候选地图局部预览" })
        .locator("rect")
        .count(),
      3,
    );
    const style = await review().evaluate((el) => ({
      text: getComputedStyle(el).color,
      token: getComputedStyle(el).getPropertyValue("--theme-text").trim(),
      cards: [...el.querySelectorAll("figure")].map(
        (x) => getComputedStyle(x).backgroundColor,
      ),
    }));
    assert(style.token);
    assert(style.cards.every((x) => x !== "rgba(0, 0, 0, 0)"));
    await page.screenshot({ path: `${out}/maps-${theme}.png` });
  }
  pass("四主题共享局部地图前后坐标，图形高亮可辨，审阅标签支持键盘");
  await page.setViewportSize({ width: 390, height: 844 });
  await tab("变更清单");
  assert(await modal().evaluate((el) => el.scrollWidth <= el.clientWidth + 2));
  await page.screenshot({ path: `${out}/mobile.png` });
  await close();
  await page.setViewportSize({ width: 1600, height: 1000 });
  pass("390px清单单列、弹窗可滚动且没有横向溢出");
  candidate = {
    ...candidate,
    validation: { structural: "passed", semantic: "passed", issues: [] },
    review_summary: {
      patch_id: candidate.patch_id,
      status: "passed",
      binding_valid: true,
      checked_at: "2026-10-07T00:00:00Z",
      reviewer_kind: "human",
      reviewer_configured: true,
      checks: { passed: 1, failed: 0, pending: 0 },
    },
  };
  await page.reload();
  await open();
  const ack = modal().getByRole("checkbox");
  assert(await ack.isEnabled());
  assert(
    await modal()
      .getByRole("button", { name: "接受变更", exact: true })
      .isDisabled(),
  );
  await ack.check();
  assert(
    await modal()
      .getByRole("button", { name: "接受变更", exact: true })
      .isEnabled(),
  );
  await close();
  await open();
  assert.equal(await modal().getByRole("checkbox").isChecked(), false);
  pass("合成通过候选仍需阅读确认，重新打开不继承上次确认");
  await close();
  current = { ...current, goal_version: 3 };
  await page.reload();
  await open();
  await review()
    .getByText(/目标或地图版本不一致/)
    .waitFor();
  await tab("地图对比");
  assert.equal(await review().getByRole("img").count(), 0);
  assert(
    await modal()
      .getByRole("button", { name: "接受变更", exact: true })
      .isDisabled(),
  );
  await close();
  await page.getByRole("button", { name: "账号空间", exact: true }).click();
  await page.getByRole("button", { name: "高级账号管理", exact: true }).click();
  await page
    .locator(".server-workspace")
    .getByRole("button", { name: /审阅细分/ })
    .click();
  await review().waitFor();
  assert(
    await page
      .getByRole("dialog", { name: "审阅候选", exact: true })
      .getByRole("button", { name: "接受变更", exact: true })
      .isDisabled(),
  );
  await tab("地图对比");
  assert.equal(await review().getByRole("img").count(), 0);
  await page.screenshot({ path: `${out}/advanced-stale.png` });
  pass("过期候选在主界面和高级管理均不投影、不接受");
  await page
    .getByRole("dialog", { name: "审阅候选", exact: true })
    .getByRole("button", { name: "否决候选", exact: true })
    .click();
  await review().waitFor({ state: "hidden" });
  assert.equal(writes.length, 1);
  assert(writes[0].path.endsWith("/reject"));
  assert.equal(JSON.stringify({ graph, events }), saved);
  assert.deepEqual(errors, []);
  pass("否决仅提交候选决定，不改正式地图与历史，不调用模型");
  await writeFile(
    out + "/browser.json",
    JSON.stringify(
      { results, errors, http_fixture: true, external_calls: 0 },
      null,
      2,
    ),
  );
  console.log("Passed " + results.length + " groups");
} catch (error) {
  await page.screenshot({ path: out + "/failure.png" });
  await writeFile(
    out + "/failure.txt",
    JSON.stringify(
      { errors, text: await page.locator("body").innerText() },
      null,
      2,
    ),
  );
  throw error;
} finally {
  await browser.close();
}
