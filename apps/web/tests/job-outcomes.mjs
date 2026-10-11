import { learningAdviceFixture } from "./learning-advice-fixture.mjs";
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { readFile, mkdir, writeFile } from "node:fs/promises";

// HTTP fixtures only. No model calls or account database; all identities synthetic.
const template = JSON.parse(
  await readFile(
    "../../packages/contracts/examples/source-missing.json",
    "utf8",
  ),
);
const scope = {
  capability_id: null,
  coverage: ["矩阵"],
  depth: "basic",
  context: "合成测试",
};
const goal = {
  goal_id: "goal-demo",
  goal_version: 1,
  graph_version: 0,
  status: "confirmed",
  confirmed_at: "2026-10-06T00:00:00Z",
  spec: {
    title: "合成矩阵目标",
    domain: "数学",
    purpose: "理解矩阵",
    current_level: "入门",
    explanation_preference: "举例",
    boundary: {
      included_topics: ["矩阵"],
      excluded_topics: [],
      target_depth: "basic",
      notes: "",
    },
  },
};
const makePatch = (id) => ({
  ...template,
  patch_id: id,
  base_graph_version: 0,
  kind: "initial",
  reason: "合成候选",
  operations: [
    {
      op: "add_node",
      value: {
        node_id: "synthetic-goal-node",
        title: goal.spec.title,
        description: "合成目标",
        kind: "goal",
        scope,
        evidence_refs: [],
      },
    },
  ],
});
const fault = {
  request_id: "synthetic-job",
  code: "RATE_LIMITED",
  message: "合成模型限流，请稍后重试",
  retryable: true,
  current_goal_version: null,
  current_graph_version: null,
};
const patches = [];
let jobs = [],
  writes = [],
  pollRemaining = 0;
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
const results = [],
  errors = [],
  colors = [];
async function checkOutcome(locator, theme, placement) {
  await locator.waitFor();
  const sample = await locator.evaluate((box) => {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 1;
    const ctx = canvas.getContext("2d");
    const rgba = (value) => {
      ctx.clearRect(0, 0, 1, 1);
      ctx.fillStyle = value;
      ctx.fillRect(0, 0, 1, 1);
      return [...ctx.getImageData(0, 0, 1, 1).data];
    };
    const mix = (over, under) =>
      over
        .slice(0, 3)
        .map((v, i) => (v * over[3]) / 255 + under[i] * (1 - over[3] / 255));
    const light = (rgb) =>
      rgb
        .map((v) => v / 255)
        .map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
        .reduce((s, v, i) => s + v * [0.2126, 0.7152, 0.0722][i], 0);
    let background = rgba(
      getComputedStyle(document.documentElement).getPropertyValue("--bg"),
    ).slice(0, 3);
    const parents = [];
    for (let p = box; p; p = p.parentElement) parents.unshift(p);
    for (const p of parents)
      background = mix(rgba(getComputedStyle(p).backgroundColor), background);
    const bgLight = light(background);
    const text = [...box.querySelectorAll("strong,p,small,summary")]
      .filter((e) => e.getClientRects().length)
      .map((el) => {
        const foreground = light(
          mix(rgba(getComputedStyle(el).color), background),
        );
        return {
          text: el.textContent.slice(0, 50),
          ratio:
            (Math.max(foreground, bgLight) + 0.05) /
            (Math.min(foreground, bgLight) + 0.05),
        };
      });
    return { background, luminance: bgLight, text };
  });
  assert(sample.text.length);
  for (const text of sample.text)
    assert(
      text.ratio >= 4.5,
      `${theme}/${placement}: ${text.text} contrast ${text.ratio}`,
    );
  assert(
    theme === "water" ? sample.luminance > 0.5 : sample.luminance < 0.2,
    `${theme}/${placement}: mismatched light/dark panel`,
  );
  colors.push({ theme, placement, ...sample });
}
page.setDefaultTimeout(15000);
page.on("pageerror", (e) => errors.push(e.message));
await page.addInitScript(() =>
  localStorage.setItem("skillsmap.ui.data-mode.v1", "account"),
);
await page.route("**/api/v1/**", async (route) => {
  const request = route.request(),
    path = new URL(request.url()).pathname.replace("/api/v1", "");
  const json = (value, status = 200) => route.fulfill({ json: value, status });
  if (request.method() !== "GET") {
    writes.push({
      path,
      key: request.headers()["idempotency-key"],
      body: request.postDataJSON(),
    });
    if (path.endsWith("/generation-jobs")) {
      const index = jobs.length;
      const patch = makePatch("synthetic-patch-" + index);
      patches.push(patch);
      const job = {
        job_id: "synthetic-job-" + index,
        goal_id: goal.goal_id,
        status: index ? "succeeded" : "degraded",
        result_patch_id: patch.patch_id,
        error: index ? null : fault,
        warnings: ["合成来源不足，待复核"],
      };
      jobs.unshift(job);
      pollRemaining = index ? 0 : 2;
      return json(
        {
          ...job,
          status: "queued",
          result_patch_id: null,
          error: null,
          warnings: [],
        },
        202,
      );
    }
    throw new Error("Unexpected write: " + path);
  }
  if (path === "/auth/session")
    return json({
      user: { user_id: "synthetic-user", username: "synthetic_user" },
      csrf_token: "synthetic-csrf",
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
  if (path.endsWith("/learning-advice")) return json(learningAdviceFixture(goal,null,[]));
  if (path === "/goals") return json([goal]);
  if (path === "/learner-events") return json({ items: [], next_cursor: null });
  if (path.endsWith("/learning-workspace")) return json({
    goal_id:goal.goal_id,goal_version:goal.goal_version,graph_version:goal.graph_version,
    history_cutoff:"2026-10-09T00:00:00Z",event_count:0,ledger:{},plan:{},resources:[],
    node_titles:{},unmapped_events:[],warnings:[],agent_plan:null,agent_practices:[],agent_plan_stale:false,working_patch_id:null,
  });
  if (path.endsWith("/view-state"))
    return json({
      view_version: 0,
      layout: "map",
      positions: [],
      viewport: { x: 0, y: 0, zoom: 0.65 },
      focused_node_id: null,
    });
  if (path.endsWith("/patch-proposals")) return json(patches);
  if (path.endsWith("/graph-versions")) return json([]);
  if (path.startsWith("/patches/"))
    return json(patches.find((p) => p.patch_id === path.split("/").at(-1)));
  if (path.endsWith("/jobs"))
    return json(
      jobs.map((j, i) =>
        !i && pollRemaining
          ? {
              ...j,
              status: "running",
              result_patch_id: null,
              error: null,
              warnings: [],
            }
          : j,
      ),
    );
  if (path.startsWith("/jobs/")) {
    const j = jobs.find((j) => j.job_id === path.split("/").at(-1));
    pollRemaining = Math.max(0, pollRemaining - 1);
    return json(
      pollRemaining
        ? {
            ...j,
            status: "running",
            result_patch_id: null,
            error: null,
            warnings: [],
          }
        : j,
    );
  }
  if (path === "/goals/" + goal.goal_id) return json(goal);
  throw new Error("Unexpected read: " + path);
});
const button = (name) => page.getByRole("button", { name, exact: true });
const dialog = () =>
  page.getByRole("dialog", { name: "审阅账号候选", exact: true });
const pass = (label) => {
  results.push(label);
  console.log("PASS " + label);
};
const out = "../../artifacts/reports/web-prototype";
try {
  await mkdir(out + "/screenshots", { recursive: true });
  await page.goto(process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173/");
  await page.locator('.app[data-storage="account"]').waitFor();
  await button("生成候选地图").click();
  await dialog().waitFor();
  await dialog().getByText("地图还需完善", { exact: true }).waitFor();
  assert(
    await dialog()
      .getByRole("button", { name: "接受变更", exact: true })
      .isDisabled(),
  );
  assert.equal(writes.length, 1);
  assert.equal(await page.locator(".react-flow__node").count(), 0);
  pass("轮询降级打开骨架预览、显示实际原因且不允许发布");
  for (const theme of ["game", "water", "galaxy", "cosmos"]) {
    await dialog()
      .getByRole("button", { name: "关闭弹窗", exact: true })
      .click();
    await page
      .getByRole("combobox", { name: "界面主题", exact: true })
      .selectOption(theme);
    await page.waitForFunction(
      () => !document.documentElement.dataset.themeSwitching,
    );
    assert.equal(await page.locator('.account-empty .job-outcome,.account-status-stack').count(),0);
    await page.screenshot({
      path: out + "/screenshots/job-outcome-inline-" + theme + ".png",
    });
    await button('账号空间').click();
    await button('查看地图变更').click();
    await dialog().locator(".job-outcome").waitFor();
    await checkOutcome(dialog().locator(".job-outcome"), theme, "dialog");
    assert(
      await dialog()
        .getByRole("button", { name: "重新生成", exact: true })
        .isEnabled(),
    );
    await page.screenshot({
      path: out + "/screenshots/job-outcome-" + theme + ".png",
    });
  }
  pass("四主题地图无重复任务错误框，兼容管理弹窗的对比度通过，保留手动生成入口");
  await dialog().getByRole("button", { name: "重新生成", exact: true }).click();
  await page.waitForFunction(
    () => !document.querySelector('[role="dialog"] .job-outcome'),
  );
  assert.equal(writes.length, 2);
  assert.notEqual(writes[0].key, writes[1].key);
  assert(
    await dialog()
      .getByRole("button", { name: "接受变更", exact: true })
      .isDisabled(),
  );
  assert.equal(jobs[1].status, "degraded");
  pass("重试使用新幂等键保存新候选，旧骨架保留且成功候选仍待复核");
  jobs[0] = {
    ...jobs[0],
    status: "failed",
    result_patch_id: null,
    error: { ...fault, message: "合成搜索失败" },
    warnings: [],
  };
  await page.reload();
  await page.locator('.app[data-storage="account"]').waitFor();
  assert.equal(await page.locator('.job-outcome,.account-status-stack').count(),0);
  assert.equal(await page.locator('[role="dialog"]').count(), 0);
  assert.equal(writes.length, 2);
  pass("刷新恢复失败任务时地图无残留错误框，不自动重试或修改账号记录");
  jobs[0] = {
    ...jobs[0],
    status: "degraded",
    result_patch_id: patches[1].patch_id,
    error: { ...fault, retryable: false, message: "合成鉴权失败" },
  };
  await page.reload();
  await page.locator('.app[data-storage="account"]').waitFor();
  assert.equal(await page.locator('.job-outcome,.account-status-stack').count(),0);
  assert.equal(await button("重新生成").count(), 0);
  await button("账号空间").click();
  await button("高级账号管理").click();
  await page
    .locator(".server-workspace .job-outcome")
    .getByText("合成鉴权失败", { exact: true })
    .waitFor();
  pass("不可直接重试的错误提示先处理原因，高级管理使用相同状态组件");
  assert.deepEqual(errors, []);
  await writeFile(
    out + "/job-outcomes.json",
    JSON.stringify({ results, errors, colors }, null, 2),
  );
  console.log("Passed " + results.length + " groups");
} catch (error) {
  await page.screenshot({ path: out + "/screenshots/job-outcome-failure.png" });
  await writeFile(
    out + "/job-outcomes-failure.txt",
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
