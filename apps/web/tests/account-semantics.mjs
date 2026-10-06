import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { chromium } from "playwright";

// Imports are compiled by Vite; synthetic contracts only, no account database.
const graph = JSON.parse(
  await readFile(
    new URL(
      "../../../packages/contracts/examples/normal-graph.json",
      import.meta.url,
    ),
    "utf8",
  ),
);
const browser = await chromium.launch({
  executablePath:
    process.env.SKILLSMAP_BROWSER_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
try {
  const page = await browser.newPage();
  await page.goto(
    process.env.SKILLSMAP_WEB_TEST_URL || "http://127.0.0.1:5173/",
  );
  const result = await page.evaluate(async (graph) => {
    const { displayWorkspace } =
      await import("/src/features/auth/account-workspace.ts");
    const { effectiveEvents } =
      await import("/src/features/learner/evidence-state.ts");
    const { routeOrder, prerequisiteLabel, prerequisiteSections } =
      await import("/src/features/learner/prerequisites.ts");
    const tree = {
      goal: {
        goal_id: graph.goal_id,
        graph_version: 1,
        spec: {
          title: "合成目标",
          domain: "测试",
          purpose: "测试",
          current_level: "未知",
          boundary: { notes: "" },
        },
      },
      graph,
      versions: [],
    };
    graph.edges[0].requirement = "optional";
    graph.edges[1].prerequisite_group = { group_id: "choice", rule: "any" };
    const workspace = displayWorkspace([tree], [], graph.goal_id);
    const skill = graph.nodes[0];
    const event = {
      event_id: "old",
      goal_id: graph.goal_id,
      node_id: skill.node_id,
      scope: skill.scope,
      kind: "self_report",
      assessment: null,
      supersedes_event_id: null,
      note: "合成宽范围",
      occurred_at: "2026-10-05T00:00:00Z",
    };
    const correction = {
      ...event,
      event_id: "narrow",
      scope: { ...skill.scope, coverage: ["更窄范围"] },
      supersedes_event_id: "old",
    };
    const third = {
      ...correction,
      event_id: "third",
      supersedes_event_id: "narrow",
    };
    const mapped = displayWorkspace(
      [tree],
      [event, correction, third],
      graph.goal_id,
    );
    const check = {
      ...event,
      event_id: "partial",
      kind: "assessment",
      assessment: {
        result: "passed",
        grading_mode: "deterministic",
        independence: "independent",
        coverage: ["局部"],
      },
    };
    const partial = displayWorkspace([tree], [check], graph.goal_id).events[0];
    const full = displayWorkspace(
      [tree],
      [
        {
          ...check,
          assessment: { ...check.assessment, coverage: skill.scope.coverage },
        },
      ],
      graph.goal_id,
    ).events[0];
    const inconclusive = displayWorkspace(
      [tree],
      [
        {
          ...check,
          assessment: { ...check.assessment, result: "inconclusive" },
        },
      ],
      graph.goal_id,
    ).events[0];
    const nodes = ["target", "a", "b"].map((id) => ({ id, kind: "topic" }));
    const edges = ["a", "b"].map((source) => ({
      id: source,
      source,
      target: "target",
      relation: "prerequisite",
      requirement: "required",
      prerequisite_group: { group_id: "g", rule: "any" },
    }));
    const goal = { skills: nodes, links: edges };
    const grouped = [
      ...["a", "b"].map((source) => ({
        ...edges[0],
        id: source,
        source,
        prerequisite_group: { group_id: "one", rule: "any" },
      })),
      ...["c", "d"].map((source) => ({
        ...edges[0],
        id: source,
        source,
        prerequisite_group: { group_id: "two", rule: "any" },
      })),
      {
        ...edges[0],
        id: "extra",
        source: "e",
        requirement: "optional",
        prerequisite_group: { group_id: "three", rule: "any" },
      },
      {
        ...edges[0],
        id: "unrelated",
        target: "other",
        prerequisite_group: { group_id: "other", rule: "any" },
      },
    ];
    return {
      optional: workspace.goals[0].links[0].requirement,
      group: workspace.goals[0].links[1].prerequisite_group,
      retained: mapped.events.length,
      active: effectiveEvents(mapped.events).map((e) => e.id),
      crossGoal: effectiveEvents([
        mapped.events[0],
        { ...mapped.events[1], goalId: "other" },
      ]).map((e) => e.id),
      checkNotRetired: effectiveEvents([
        { ...mapped.events[0], type: "check" },
        mapped.events[1],
      ]).map((e) => e.id),
      partial: partial.result,
      full: full.result,
      inconclusive: inconclusive.result === undefined,
      any: routeOrder(goal).map((n) => n.id),
      all: routeOrder({
        ...goal,
        links: edges.map((e) => ({
          ...e,
          prerequisite_group: { group_id: "g", rule: "all" },
        })),
      }).map((n) => n.id),
      optionalOrder: routeOrder({
        ...goal,
        links: edges.map((e) => ({ ...e, requirement: "optional" })),
      }).map((n) => n.id),
      labels: [
        prerequisiteLabel({ requirement: "optional" }),
        prerequisiteLabel(edges[0]),
      ],
      multiGroups: prerequisiteSections(grouped, "target").map((g) => ({
        label: g.label,
        ids: g.links.map((e) => e.id),
        required: g.required,
      })),
      multiLabels: grouped
        .slice(0, 4)
        .map((link) => prerequisiteLabel(link, grouped)),
      mixedGroup: prerequisiteSections(
        [
          ...grouped,
          { ...edges[0], id: "plain", source: "f", prerequisite_group: null },
        ],
        "target",
      ).map((group) => group.label),
    };
  }, graph);
  assert.equal(result.optional, "optional");
  assert.deepEqual(result.group, { group_id: "choice", rule: "any" });
  console.log("PASS 账号显示映射完整保留边条件");
  assert.equal(result.retained, 3);
  assert.deepEqual(result.active, ["third"]);
  console.log("PASS 多次范围更正不复活旧自述，原始历史保留");
  assert.deepEqual(result.crossGoal, ["old", "narrow"]);
  assert.deepEqual(result.checkNotRetired, ["old", "narrow"]);
  console.log("PASS 跨目标更正及自述更正检查证据不会生效");
  assert.equal(result.partial, false);
  assert.equal(result.full, true);
  assert.equal(result.inconclusive, true);
  console.log("PASS 局部评分不验证更大范围，inconclusive 不显示为失败");
  assert.deepEqual(result.any, ["a", "target", "b"]);
  assert.deepEqual(result.all, ["a", "b", "target"]);
  assert.deepEqual(result.optionalOrder, ["target", "a", "b"]);
  assert(result.labels[0].includes("可选"));
  assert(result.labels[1].includes("任选其一"));
  console.log("PASS any/all/optional 展示排序及标签语义");
  assert.deepEqual(result.multiGroups, [
    { label: "任选其一 · 第1组", ids: ["a", "b"], required: true },
    { label: "任选其一 · 第2组", ids: ["c", "d"], required: true },
    { label: "可选补充", ids: ["extra"], required: false },
  ]);
  assert.deepEqual(result.multiLabels, [
    "任选其一 · 第1组",
    "任选其一 · 第1组",
    "任选其一 · 第2组",
    "任选其一 · 第2组",
  ]);
  assert.deepEqual(result.mixedGroup, [
    "任选其一 · 第1组",
    "任选其一 · 第2组",
    "需要先理解 · 第3组",
    "可选补充",
  ]);
  console.log("PASS 多先修组分别满足、可选项独立展示，其他目标不影响编号");
} finally {
  await browser.close();
}
