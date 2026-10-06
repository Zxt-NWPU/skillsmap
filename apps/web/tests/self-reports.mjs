import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import { chromium } from "playwright";
import { forwardTestApi, testApiUrl } from "./test-api.mjs";

// The dedicated server supplies synthetic nodes with two coverage entries.
// Refuse the daily API, which may contain private user records.
assert.equal(process.env.SKILLSMAP_TEST_API, "http://127.0.0.1:8001");
const browser = await chromium.launch({
  executablePath:
    process.env.SKILLSMAP_BROWSER_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const context = await browser.newContext({
  viewport: { width: 1500, height: 950 },
  reducedMotion: "reduce",
});
const page = await context.newPage();
await forwardTestApi(page);
const errors = [],
  results = [];
page.on("pageerror", (error) => errors.push(error.message));
page.setDefaultTimeout(20000);
const button = (name) => page.getByRole("button", { name, exact: true });
const dialog = () => page.getByRole("dialog");
const passed = (label) => {
  results.push(label);
  console.log("PASS " + label);
};
const records = () =>
  page
    .evaluate(async () => (await fetch("/api/v1/learner-events")).json())
    .then((r) => r.items);
const out = "../../artifacts/reports/self-report-acceptance-20261006";
try {
  await page.goto(process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173/");
  const guest = await page.evaluate(() =>
    localStorage.getItem("skillsmap.prototype.v1"),
  );
  const setup = await page.evaluate(async () => {
    const session = await (await fetch("/api/v1/auth/session")).json();
    let csrf = session.csrf_token;
    const write = async (path, body, method = "POST") => {
      const r = await fetch("/api/v1" + path, {
        method,
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrf,
          "Idempotency-Key": crypto.randomUUID(),
        },
        body: JSON.stringify(body),
      });
      if (!r.ok) throw new Error(`Setup ${path}: ${r.status}`);
      return r.json();
    };
    const auth = await write("/auth/register", {
      username: "reports_" + Date.now(),
      password: "Synthetic-password-2026",
    });
    csrf = auth.csrf_token;
    const spec = {
      title: "合成学习记录验收",
      domain: "测试",
      purpose: "合成练习",
      current_level: "入门",
      explanation_preference: "举例",
      boundary: {
        included_topics: ["测试"],
        excluded_topics: [],
        target_depth: "basic",
        notes: "",
      },
    };
    let g = await write("/goals", spec);
    g = await write(
      "/goals/" + g.goal_id,
      { base_goal_version: 1, spec, confirm: true },
      "PATCH",
    );
    let job = await write("/goals/" + g.goal_id + "/generation-jobs", {
      base_goal_version: g.goal_version,
      base_graph_version: 0,
    });
    for (
      let i = 0;
      i < 100 && ["queued", "running"].includes(job.status);
      i++
    ) {
      await new Promise((r) => setTimeout(r, 100));
      job = await (await fetch("/api/v1/jobs/" + job.job_id)).json();
    }
    if (job.status !== "succeeded") throw new Error("Mock generation failed");
    const graph = await write("/patches/" + job.result_patch_id + "/accept", {
      base_goal_version: g.goal_version,
      base_graph_version: 0,
      acknowledge_warnings: true,
    });
    localStorage.setItem("skillsmap.ui.data-mode.v1", "account");
    return { node: graph.nodes[0], goalId: g.goal_id };
  });
  assert.equal(setup.node.scope.coverage.length, 2);
  await page.reload();
  await page
    .locator('.app[data-storage="account"] .react-flow__node')
    .first()
    .waitFor();
  await button("查看节点 " + setup.node.title).click();
  await button("我已学过").click();
  assert.equal((await records()).length, 0);
  assert.ok(await button("确认保存自述").isDisabled());
  await button("取消").click();
  assert.equal((await records()).length, 0);
  passed("打开或取消表单不写记录，空说明不能保存");

  await button("我已学过").click();
  await page
    .getByLabel("学习说明", { exact: true })
    .fill("合成完整范围：完成概念和练习");
  await button("确认保存自述").click();
  await dialog().waitFor({ state: "hidden" });
  const full = (await records())[0];
  assert.deepEqual(full.scope.coverage, setup.node.scope.coverage);
  assert.equal(full.assessment, null);
  assert.equal(await page.locator(".skill-node.reported.active").count(), 1);
  passed("确认后完整自述持久化，保持未验证身份");

  await button("个人能力").click();
  await page.locator(".journey-evidence summary").click();
  await button("更正这条自述").click();
  await page
    .getByRole("checkbox", { name: setup.node.scope.coverage[1], exact: true })
    .uncheck();
  await page
    .getByLabel("学习说明", { exact: true })
    .fill("合成更正：只学习概念");
  await button("保存更正").click();
  await dialog().waitFor({ state: "hidden" });
  const updated = await records();
  const narrow = updated.find((e) => e.supersedes_event_id === full.event_id);
  assert.ok(narrow);
  assert.deepEqual(narrow.scope.coverage, [setup.node.scope.coverage[0]]);
  assert.equal(await page.locator(".journey-evidence").count(), 1);
  await button("学习历史").click();
  await page.getByText(/已被更正/).waitFor();
  await button("返回地图").click();
  assert.equal(await page.locator(".skill-node.reported").count(), 0);
  passed("更正追加新记录、历史保留，局部范围不点亮整个节点");

  await button("个人能力").click();
  await button("记录其他学习").click();
  await page
    .getByLabel("学过的内容", { exact: true })
    .fill("用Python读取CSV文件\n筛选表格行");
  await page
    .getByLabel("学习说明", { exact: true })
    .fill("合成未对齐学习：完成一个小练习");
  await button("确认保存自述").click();
  await dialog().waitFor({ state: "hidden" });
  const unaligned = (await records()).find((e) => !e.node_id);
  assert.equal(unaligned.scope.capability_id, null);
  assert.equal(unaligned.assessment, null);
  await page.reload();
  await button("个人能力").click();
  await page
    .locator(".journey-evidence")
    .filter({ hasText: "合成未对齐学习" })
    .waitFor();
  assert.equal((await records()).length, 3);
  assert.equal(
    await page.evaluate(() => localStorage.getItem("skillsmap.prototype.v1")),
    guest,
  );
  passed("原始学习自述可跨刷新恢复，不自动对齐能力，不覆盖本地演示");

  await button("记录其他学习").click();
  await page.getByLabel("学过的内容", { exact: true }).fill("合成响应丢失练习");
  await page.getByLabel("学习说明", { exact: true }).fill("合成响应丢失说明");
  let lost = false;
  await page.route("**/api/v1/learner-events", async (route) => {
    if (route.request().method() === "POST" && !lost) {
      lost = true;
      await route.fetch({ url: testApiUrl(route.request().url()) });
      await route.abort("failed");
    } else await route.fallback();
  });
  await button("确认保存自述").click();
  await button("重试这次保存").waitFor();
  assert.ok(await page.getByLabel("学习说明", { exact: true }).isDisabled());
  assert.ok(await button("取消").isDisabled());
  await button("重试这次保存").click();
  await dialog().waitFor({ state: "hidden" });
  await page.unroute("**/api/v1/learner-events");
  assert.equal((await records()).length, 4);
  passed("已写入但响应丢失时冻结表单，同一键重试仅保存一次");

  await mkdir(out, { recursive: true });
  for (const theme of ["game", "water", "galaxy", "cosmos"]) {
    await page
      .getByRole("combobox", { name: "界面主题", exact: true })
      .selectOption(theme);
    await page.waitForFunction(
      () => !document.documentElement.dataset.themeSwitching,
    );
    await button("记录其他学习").click();
    await page.getByLabel("学过的内容", { exact: true }).fill("合成主题表单");
    const metrics = await dialog().evaluate((e) => {
      const bounds = e.getBoundingClientRect();
      const input = e.querySelector("textarea");
      const style = getComputedStyle(input);
      return {
        right: bounds.right,
        width: bounds.width,
        color: style.color,
        background: style.backgroundColor,
      };
    });
    assert.ok(metrics.right <= 1500 && metrics.width > 300);
    assert.notEqual(metrics.color, metrics.background);
    await page.screenshot({ path: out + "/self-report-" + theme + ".png" });
    await button("取消").click();
  }
  passed("四主题表单沿用主题输入框与按钮，保留截图供检查");
  await page.setViewportSize({ width: 390, height: 844 });
  await button("记录其他学习").click();
  assert.ok(
    await dialog().evaluate(
      (e) => e.getBoundingClientRect().right <= innerWidth,
    ),
  );
  await page.getByLabel("学过的内容", { exact: true }).fill("合成移动表单");
  await page.getByLabel("学习说明", { exact: true }).fill("合成移动说明");
  await page.screenshot({ path: out + "/self-report-mobile.png" });
  await button("取消").click();
  assert.deepEqual(errors, []);
  passed("390px移动表单可填写且无页面异常");
  await writeFile(
    out + "/browser.json",
    JSON.stringify({ results, errors }, null, 2),
  );
} catch (error) {
  await mkdir(out, { recursive: true });
  await page.screenshot({ path: out + "/failure.png" });
  await writeFile(out + "/failure.txt", String(error));
  throw error;
} finally {
  await browser.close();
}
