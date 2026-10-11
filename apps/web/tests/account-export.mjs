import { learningAdviceFixture } from "./learning-advice-fixture.mjs";
import assert from "node:assert/strict";
import { readFile, mkdir, writeFile } from "node:fs/promises";
import { chromium } from "playwright";
const fixture = JSON.parse(
  await readFile(
    new URL(
      "../../../packages/contracts/examples/account-goal-export.json",
      import.meta.url,
    ),
    "utf8",
  ),
);
const practice = {
  ...JSON.parse(
    await readFile(
      new URL(
        "../../../packages/contracts/examples/rule-practice-answered.json",
        import.meta.url,
      ),
      "utf8",
    ),
  ),
  goal_id: fixture.goal.goal_id,
  goal_version: fixture.goal.goal_version,
  graph_version: fixture.graph.graph_version,
  scope_match: "unmatched",
};
const out = "../../artifacts/reports/account-export-20261007";
await mkdir(out, { recursive: true });
const url = process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173/",
  origin = new URL(url).origin;
const browser = await chromium.launch({
  executablePath:
    process.env.SKILLSMAP_BROWSER_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const errors = [],
  writes = [],
  external = [],
  results = [];
let failEvents = false,
  downloads = 0;
async function setup(p, account) {
  p.on("pageerror", (e) => errors.push(e.message));
  await p.route("**/*", (route) => {
    if (new URL(route.request().url()).origin !== origin) {
      external.push("blocked-external");
      return route.abort();
    }
    return route.continue();
  });
  await p.route("**/api/v1/**", async (route) => {
    const req = route.request(),
      parsed = new URL(req.url()),
      path = parsed.pathname.replace("/api/v1", "");
    if (req.method() !== "GET") {
      // This case deliberately checks exporting while automatic sync fails.
      if(path.endsWith('/view-state') && req.method()==='PUT') return route.fulfill({status:503,
        json:{code:'SERVICE_UNAVAILABLE',message:'合成视图同步失败',retryable:true,request_id:'synthetic-view'}});
      writes.push(path);
      return route.fulfill({
        status: 500,
        json: { message: "Unexpected synthetic write" },
      });
    }
    const json = (value) => route.fulfill({ json: value });
    if (path === "/auth/session")
      return json({
        user: account
          ? {
              user_id: "synthetic-private-owner",
              username: "synthetic_private_username",
            }
          : null,
        csrf_token: "SYNTHETIC_CSRF_EXTRA",
        algorithm_mode: "mock",
      });
    if (path === "/ai/status")
      return json({
        enabled: false,
        text_ready: false,
        vision_ready: false,
        search_ready: false,
      });
    if (path === "/goals") return json([fixture.goal]);
    if (path.endsWith("/learning-workspace"))
      return route.fulfill({
        status: 404,
        json: { message: "此夹具未配置学习建议" },
      });
    if (path === "/rule-practices") return json([practice]);
    if (path === "/learner-events") {
      if (failEvents)
        return route.fulfill({
          status: 503,
          json: { message: "合成记录读取失败" },
        });
      const all = [
        ...fixture.learner_events,
        {
          ...fixture.learner_events[0],
          event_id: "other-private-record",
          goal_id: "other-goal",
          note: "OTHER_GOAL_PRIVATE_NOTE",
        },
      ];
      return json(
        parsed.searchParams.has("cursor")
          ? { items: all.slice(2), next_cursor: null }
          : { items: all.slice(0, 2), next_cursor: "synthetic-page-2" },
      );
    }
    if (path.endsWith("/learning-advice")) return json(learningAdviceFixture(fixture.goal,fixture.graph,fixture.learner_events ?? []));
    if (path.endsWith("/graph"))
      return json({
        ...fixture.graph,
        transport_debug: "SYNTHETIC_TRANSPORT_EXTRA",
      });
    if (path.endsWith("/view-state")) return json(fixture.view_state);
    if (path.endsWith("/graph-versions")) return json(fixture.graph_versions);
    if (path.endsWith("/patch-proposals") || path.endsWith("/jobs"))
      return json([]);
    throw new Error("Unexpected synthetic read " + path);
  });
}
async function download(p, type, name) {
  const pending = p.waitForEvent("download");
  await p
    .getByRole("button", {
      name: type === "json" ? /技能图 JSON/ : /学习路线 Markdown/,
    })
    .click();
  const file = await pending;
  await file.saveAs(`${out}/${name}.${type === "json" ? "json" : "md"}`);
  downloads++;
  return readFile(`${out}/${name}.${type === "json" ? "json" : "md"}`, "utf8");
}
const openExport = (p) =>
  p.getByRole("button", { name: "导出", exact: true }).click();
const closeExport = (p) =>
  p.getByRole("button", { name: "关闭弹窗", exact: true }).click();
try {
  const p = await browser.newPage({
    viewport: { width: 1600, height: 1000 },
    reducedMotion: "reduce",
  });
  p.setDefaultTimeout(20000);
  await p.addInitScript(() => {
    localStorage.setItem("skillsmap.ui.data-mode.v1", "account");
    localStorage.setItem("skillsmap.ui.theme.v1", "game");
  });
  await setup(p, true);
  await p.goto(url);
  await p
    .locator('.app[data-storage="account"] .react-flow__node')
    .first()
    .waitFor();
  await openExport(p);
  const data = JSON.parse(await download(p, "json", "account-complete"));
  assert.equal(data.export_format, fixture.export_format);
  assert.equal(data.export_version, "1.0");
  assert.equal(data.contract_version, fixture.contract_version);
  assert.deepEqual(data.graph, fixture.graph);
  assert.deepEqual(data.learner_events, fixture.learner_events);
  assert.deepEqual(data.graph_versions, fixture.graph_versions);
  for (const marker of [
    "synthetic-private-owner",
    "synthetic_private_username",
    "SYNTHETIC_CSRF_EXTRA",
    "SYNTHETIC_TRANSPORT_EXTRA",
    "OTHER_GOAL_PRIVATE_NOTE",
  ])
    assert(!JSON.stringify(data).includes(marker));
  results.push(
    "分页加载完整记录，仅当前目标；文件无会话/账号标识/传输额外字段",
  );
  const md = await download(p, "markdown", "account-complete");
  const fence = md.match(/\n(`{3,})json\n/);
  assert(fence);
  const appendix = JSON.parse(
    md.slice(fence.index + fence[0].length, md.lastIndexOf("\n" + fence[1])),
  );
  const normalizeTime = (value) => ({
    ...value,
    exported_at: fixture.exported_at,
  });
  assert.deepEqual(normalizeTime(appendix), normalizeTime(data));
  assert(md.includes("自述未验证"));
  assert(md.includes("更正 event"));
  results.push(
    "Markdown完整附录与JSON一致，旧更正/移除节点/未对齐/局部检查均保持",
  );
  await p
    .getByRole("checkbox", { name: "包含最近 20 条规则练习（含作答）" })
    .check();
  const withPractices = JSON.parse(
    await download(p, "json", "account-with-practices"),
  );
  assert.equal(withPractices.export_version, "1.1");
  assert.deepEqual(withPractices.rule_practices, [practice]);
  const practicesMd = await download(p, "markdown", "account-with-practices");
  assert(practicesMd.includes(practice.check.question));
  results.push("规则练习显式选入1.1两种下载，保留原范围、版本和独立性");
  await p
    .getByRole("checkbox", { name: "包含学习记录（含个人说明）", exact: true })
    .uncheck();
  const redacted = JSON.parse(
    await download(p, "json", "account-without-events"),
  );
  assert.deepEqual(redacted.learner_events, []);
  assert.equal(redacted.learning_records_included, false);
  assert(!("rule_practices" in redacted));
  const redactedMd = await download(p, "markdown", "account-without-events");
  for (const event of fixture.learner_events) {
    assert(!JSON.stringify(redacted).includes(event.note));
    assert(!redactedMd.includes(event.note));
  }
  assert.deepEqual(redacted.graph, fixture.graph);
  results.push("取消记录选项同时作用于两种下载，完整图和版本不被裁剪");
  await closeExport(p);
  for (const theme of ["game", "water", "galaxy", "cosmos"]) {
    await p
      .getByRole("combobox", { name: "界面主题", exact: true })
      .selectOption(theme);
    await p.waitForFunction(
      () => !document.documentElement.dataset.themeSwitching,
    );
    await openExport(p);
    assert.equal(
      await p
        .getByRole("checkbox", { name: "包含学习记录（含个人说明）" })
        .isChecked(),
      false,
    );
    await p.screenshot({ path: `${out}/export-${theme}.png` });
    await closeExport(p);
  }
  await p.setViewportSize({ width: 390, height: 844 });
  await openExport(p);
  assert(
    await p.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth + 2,
    ),
  );
  await p.screenshot({ path: `${out}/export-mobile.png` });
  await closeExport(p);
  await p.setViewportSize({ width: 1600, height: 1000 });
  results.push("四主题/390px导出弹窗可读无溢出，关闭重新打开保留用户选择");
  // The conversation layout intentionally hides auxiliary map controls.
  if(await p.locator('.agent-pane').isVisible()) await p.getByRole("button", { name: "关闭 AI 对话", exact: true }).click();
  await p.getByRole("button", { name: "放大地图", exact: true }).click();
  await openExport(p);
  await p
    .getByText("当前视图未保存，导出使用已保存视图。", { exact: true })
    .waitFor();
  const unsaved = JSON.parse(await download(p, "json", "account-saved-view"));
  assert.deepEqual(unsaved.view_state, fixture.view_state);
  assert(unsaved.warnings.some((w) => w.includes("视图未保存")));
  await closeExport(p);
  failEvents = true;
  await p.getByRole('button',{name:'账号空间',exact:true}).click();
  await p.getByRole('button',{name:'进入账号工作台',exact:true}).click();
  await p.getByText("合成记录读取失败", { exact: true }).first().waitFor();
  await p.getByRole('button',{name:'关闭弹窗',exact:true}).click();
  await openExport(p);
  assert.equal(
    await p.getByRole("button", { name: /技能图 JSON/ }).isEnabled(),
    false,
  );
  assert.equal(
    await p.getByRole("button", { name: /学习路线 Markdown/ }).isEnabled(),
    false,
  );
  results.push("未保存视图明确提示；读取失败时旧缓存不能导出为成功文件");
  await p.close();
  const guest = await browser.newPage({ reducedMotion: "reduce" });
  await setup(guest, false);
  await guest.goto(url);
  await guest.locator(".react-flow__node").first().waitFor();
  await openExport(guest);
  const local = JSON.parse(await download(guest, "json", "guest-legacy"));
  assert.equal(local.prototype, true);
  assert.equal(local.contract_preview.contract_version, "0.2.0");
  assert.equal(
    await guest
      .getByRole("checkbox", { name: "包含学习记录（含个人说明）" })
      .count(),
    0,
  );
  results.push("本地演示原格式保留，与账号新格式明确分开");
  await guest.close();
  assert.deepEqual(errors, []);
  assert.deepEqual(writes, []);
  assert.deepEqual(external, []);
  await writeFile(
    `${out}/browser-results.json`,
    JSON.stringify({ results, downloads, errors, writes, external }, null, 2),
  );
  console.log(results.join("\n"));
} finally {
  await browser.close();
}
