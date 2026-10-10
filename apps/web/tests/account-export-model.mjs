import assert from "node:assert/strict";
import { readFile, mkdir, writeFile } from "node:fs/promises";
import {
  buildAccountExport,
  accountExportMarkdown,
} from "../src/features/auth/account-export.ts";
import { CONTRACT_VERSION } from "../../../packages/contracts/api/contracts.ts";
const fixture = JSON.parse(
  await readFile(
    new URL(
      "../../../packages/contracts/examples/account-goal-export.json",
      import.meta.url,
    ),
    "utf8",
  ),
);
const tree = {
  goal: fixture.goal,
  graph: fixture.graph,
  view: fixture.view_state,
  versions: fixture.graph_versions,
  jobs: [],
  patches: [],
};
const options = { includeEvents: true, exportedAt: fixture.exported_at };
let groups = 0;
const test = (label, action) => {
  action();
  groups++;
  console.log("PASS " + label);
};
test("共享版本与导出格式一致，完整图/来源/先修条件及原始记录保持", () => {
  const data = buildAccountExport(tree, fixture.learner_events, options);
  assert.equal(data.contract_version, CONTRACT_VERSION);
  assert.deepEqual(data, fixture);
  assert.equal(data.learner_events.length, 5);
  assert(data.learner_events.some((e) => e.node_id === "removed-node"));
  assert(data.learner_events.some((e) => e.node_id === null));
  assert(data.learner_events.some((e) => e.supersedes_event_id));
});
test("只导出当前目标；关闭记录时JSON与Markdown均不泄露说明", () => {
  const other = {
    ...fixture.learner_events[0],
    goal_id: "other-private-goal",
    note: "OTHER_GOAL_PRIVATE_NOTE",
  };
  const data = buildAccountExport(
    tree,
    [...fixture.learner_events, other],
    options,
  );
  assert(!JSON.stringify(data).includes(other.note));
  const redacted = buildAccountExport(tree, fixture.learner_events, {
    ...options,
    includeEvents: false,
  });
  assert.equal(redacted.learner_events.length, 0);
  for (const e of fixture.learner_events)
    assert(!accountExportMarkdown(redacted).includes(e.note));
  assert.deepEqual(redacted.graph, fixture.graph);
});
test("Schema逐层白名单不包含传输额外字段/待审任务/会话，投影是深拷贝", () => {
  const copy = structuredClone(tree),
    before = JSON.stringify(tree);
  copy.csrf_token = "SYNTHETIC_EXTRA";
  copy.goal.api_key = "SYNTHETIC_EXTRA";
  copy.goal.spec.session = "SYNTHETIC_EXTRA";
  copy.graph.nodes[0].scope.transport = "SYNTHETIC_EXTRA";
  copy.view.viewport.password = "SYNTHETIC_EXTRA";
  copy.versions[0].private_owner = "SYNTHETIC_EXTRA";
  copy.patches.push({ raw_model: "SYNTHETIC_EXTRA" });
  const events = structuredClone(fixture.learner_events);
  events[0].assessment_extra = "SYNTHETIC_EXTRA";
  const data = buildAccountExport(copy, events, options);
  assert(!JSON.stringify(data).includes("SYNTHETIC_EXTRA"));
  data.graph.nodes[0].title = "changed";
  data.learner_events[0].scope.coverage.push("changed");
  assert.equal(JSON.stringify(tree), before);
  assert(!JSON.stringify(events).includes("changed"));
});
test("错误目标/图版本与重复事件被拒绝，旧目标版本地图保留并说明", () => {
  for (const graph of [
    { ...tree.graph, goal_id: "other" },
    { ...tree.graph, graph_version: 99 },
    { ...tree.graph, goal_version: 99 },
    null,
  ])
    assert.throws(() =>
      buildAccountExport({ ...tree, graph }, fixture.learner_events, options),
    );
  assert.throws(() =>
    buildAccountExport(
      tree,
      [...fixture.learner_events, fixture.learner_events[0]],
      options,
    ),
  );
  const historical = buildAccountExport(
    { ...tree, goal: { ...tree.goal, goal_version: 2 } },
    fixture.learner_events,
    { ...options, viewDirty: true },
  );
  assert(historical.warnings.some((w) => w.includes("较早目标版本")));
  assert(historical.warnings.some((w) => w.includes("视图未保存")));
  assert.deepEqual(historical.view_state, tree.view);
});
test("草稿无图仍可导出，畸形字段和时间不制造成功文件", () => {
  const draft = buildAccountExport(
    {
      ...tree,
      graph: null,
      goal: {
        ...tree.goal,
        graph_version: 0,
        status: "draft",
        confirmed_at: null,
      },
    },
    [],
    options,
  );
  assert.equal(draft.graph, null);
  assert.throws(() =>
    buildAccountExport(
      { ...tree, view: { ...tree.view, viewport: { x: NaN, y: 0, zoom: 1 } } },
      [],
      options,
    ),
  );
  assert.throws(() =>
    buildAccountExport(
      {
        ...tree,
        goal: {
          ...tree.goal,
          spec: { ...tree.goal.spec, purpose: { secret: "SYNTHETIC_EXTRA" } },
        },
      },
      [],
      options,
    ),
  );
  assert.throws(() =>
    buildAccountExport(tree, [], { ...options, exportedAt: "wrong" }),
  );
});
test("Markdown附录精确保留JSON，用户HTML/多行/围栏不能逃出结构", () => {
  const copy = structuredClone(tree);
  copy.goal.spec.title = "合成 <img src=x>\n# 注入";
  const records = structuredClone(fixture.learner_events);
  records[0].note = "```\n<script>synthetic</script>\n````";
  const data = buildAccountExport(copy, records, options),
    md = accountExportMarkdown(data);
  const opening = md.match(/\n(`{3,})json\n/);
  assert(opening);
  assert(opening[1].length >= 5);
  const encoded = md.slice(
    opening.index + opening[0].length,
    md.lastIndexOf("\n" + opening[1]),
  );
  assert.deepEqual(JSON.parse(encoded), data);
  assert(md.startsWith("# 合成 \\<img src=x\\>\n> \\# 注入"));
});
const out = new URL(
  "../../../artifacts/reports/account-export-20261007/",
  import.meta.url,
);
test("规则练习显式选入1.1导出，其他目标与关闭记录时不泄露作答", () => {
  const practice = {
    practice_id: "test-practice",
    template_id: "test-template",
    goal_id: tree.goal.goal_id,
    node_id: null,
    goal_version: 1,
    graph_version: 1,
    scope_match: "unmatched",
    check: {
      check_id: "test-practice",
      scope: {
        capability_id: null,
        coverage: ["变量"],
        depth: "basic",
        context: "练习",
      },
      question: "合成题目",
      choices: [],
      rubric_version: "test",
      status: "offered",
      grading_mode: "deterministic",
    },
    answer: { answer: "PRIVATE_PRACTICE_ANSWER", help_used: "unknown" },
    outcome: null,
    created_at: fixture.exported_at,
    updated_at: fixture.exported_at,
    warnings: [],
  };
  const other = {
    ...practice,
    practice_id: "other",
    goal_id: "other-goal",
    answer: { ...practice.answer, answer: "OTHER_PRIVATE_PRACTICE" },
  };
  const data = buildAccountExport(tree, fixture.learner_events, {
    ...options,
    practices: [practice, other],
  });
  assert.equal(data.export_version, "1.1");
  assert.equal(data.rule_practices.length, 1);
  assert.equal(data.rule_practices[0].graph_version, 1);
  assert.equal(data.rule_practices[0].scope_match, "unmatched");
  assert(accountExportMarkdown(data).includes(practice.answer.answer));
  assert(!JSON.stringify(data).includes(other.answer.answer));
  const privateOff = buildAccountExport(tree, fixture.learner_events, {
    ...options,
    includeEvents: false,
    practices: [practice],
  });
  assert.equal(privateOff.export_version, "1.0");
  assert(!JSON.stringify(privateOff).includes(practice.answer.answer));
});
await mkdir(out, { recursive: true });
await writeFile(
  new URL("model.json", out),
  JSON.stringify(
    buildAccountExport(tree, fixture.learner_events, options),
    null,
    2,
  ),
);
console.log("Passed " + groups + " groups");
