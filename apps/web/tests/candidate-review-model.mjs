import assert from "node:assert/strict";
import {
  reviewCandidate,
  safeSourceUrl,
} from "../src/features/graph-changes/candidate-review.ts";
import { goal, graph, patch, events } from "./candidate-review-fixture.mjs";
const results = [];
const test = (label, action) => {
  action();
  results.push(label);
  console.log("PASS " + label);
};
test("顺序投影计算净变化，原图/候选/事件不变，历史图目标版本不误报冲突", () => {
  const before = JSON.stringify({ graph, patch, events });
  const r = reviewCandidate(patch, goal, graph, events);
  assert.equal(r.comparable, true);
  assert.equal(r.canAccept, false);
  assert.deepEqual(r.counts, {
    added: 1,
    updated: 1,
    removed: 1,
    edgesAdded: 1,
    edgesUpdated: 1,
    edgesRemoved: 1,
  });
  assert.equal(r.afterEdges.get("prereq").requirement, "optional");
  assert.equal(JSON.stringify({ graph, patch, events }), before);
});
test("范围修改/移除提示原历史，别的目标不计入，映射不复制证据", () => {
  const r = reviewCandidate(patch, goal, graph, events);
  assert.equal(r.records.length, 4);
  assert.equal(r.unaligned.length, 1);
  assert.equal(r.impacted.find((c) => c.id === "foundation").records.length, 2);
  assert.equal(r.impacted.find((c) => c.id === "legacy").records.length, 1);
  assert.equal(r.records.filter((e) => e.node_id === "detail").length, 0);
});
test("字段顺序与范围排序不制造变更；临时新增再删除不计净变化", () => {
  const p = structuredClone(patch);
  p.operations = [
    {
      op: "update_node",
      value: {
        ...graph.nodes[0],
        scope: { ...scopeOf(graph.nodes[0]), coverage: ["函数", "变量"] },
      },
    },
    { op: "add_node", value: { ...graph.nodes[0], node_id: "temporary" } },
    { op: "remove_node", node_id: "temporary" },
  ];
  const r = reviewCandidate(p, goal, graph);
  assert.equal(r.nodeChanges.length, 0);
});
test("过期版本/错误目标/缺失基准不生成可接受的对比", () => {
  for (const [g, tree] of [
    [{ ...goal, goal_version: 3 }, graph],
    [{ ...goal, goal_id: "other" }, graph],
    [goal, null],
    [goal, { ...graph, graph_version: 2 }],
  ]) {
    const r = reviewCandidate(patch, g, tree);
    assert.equal(r.comparable, false);
    assert.equal(r.canAccept, false);
    assert.equal(r.nodeChanges.length, 0);
  }
});
test("重复身份/更新缺失节点/遗留悬空关系/删除不存在关系被阻止", () => {
  for (const ops of [
    [{ op: "add_node", value: graph.nodes[0] }],
    [{ op: "update_node", value: { ...graph.nodes[0], node_id: "missing" } }],
    [{ op: "remove_node", node_id: "legacy" }],
    [{ op: "remove_edge", edge_id: "missing" }],
  ]) {
    const p = {
      ...patch,
      operations: ops,
      validation: { structural: "passed", semantic: "passed", issues: [] },
    };
    const r = reviewCandidate(p, goal, graph);
    assert.equal(r.comparable, false);
    assert.equal(r.canAccept, false);
  }
});
test("通过/待审/失败/已处理门槛保留；初始空图可预览", () => {
  const p = {
    ...patch,
    content_status: "mock",
    validation: { structural: "passed", semantic: "passed", issues: [] },
  };
  assert.equal(reviewCandidate(p, goal, graph).canAccept, true);
  for (const semantic of ["pending", "failed"])
    assert.equal(
      reviewCandidate(
        { ...p, validation: { ...p.validation, semantic } },
        goal,
        graph,
      ).canAccept,
      false,
    );
  for (const status of ["accepted", "rejected", "expired"])
    assert.equal(
      reviewCandidate({ ...p, status }, goal, graph).canAccept,
      false,
    );
  const initial = {
    ...p,
    base_graph_version: 0,
    operations: [{ op: "add_node", value: graph.nodes[1] }],
  };
  assert.equal(
    reviewCandidate(initial, { ...goal, graph_version: 0 }, null).comparable,
    true,
  );
});
test("真实候选仅有通过标签不能发布，必须有当前独立复核绑定", () => {
  const p = {
    ...patch,
    content_status: "sourced",
    validation: { structural: "passed", semantic: "passed", issues: [] },
  };
  assert.equal(reviewCandidate(p, goal, graph).canAccept, false);
  const reviewed = {
    ...p,
    review_summary: { status: "passed", binding_valid: true },
  };
  assert.equal(reviewCandidate(reviewed, goal, graph).canAccept, true);
  assert.equal(
    reviewCandidate(
      {
        ...reviewed,
        review_summary: { status: "passed", binding_valid: false },
      },
      goal,
      graph,
    ).canAccept,
    false,
  );
});
test("来源继承/覆盖和未匹配引用可追溯，不可打开脚本或含凭据链接", () => {
  const p = {
    ...patch,
    sources: [{ ...graph.sources[0], verification_status: "unverified" }],
    operations: [
      {
        op: "update_node",
        value: { ...graph.nodes[0], evidence_refs: ["unknown-ref"] },
      },
    ],
  };
  const r = reviewCandidate(p, goal, graph);
  assert.equal(r.sources.length, 1);
  assert.equal(r.sources[0].verification_status, "unverified");
  assert.deepEqual(r.unresolvedRefs, ["unknown-ref"]);
  for (const url of [
    "javascript:alert(1)",
    "data:text/html,hi",
    "file:///C:/",
    "https://user:pass@example.com",
    "invalid",
  ])
    assert.equal(safeSourceUrl(url), null);
  assert.equal(
    safeSourceUrl("https://example.com/docs"),
    "https://example.com/docs",
  );
});
function scopeOf(node) {
  return structuredClone(node.scope);
}
console.log("Passed " + results.length + " groups");
