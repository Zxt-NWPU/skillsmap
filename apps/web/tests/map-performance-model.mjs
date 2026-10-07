import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { organicLayout } from "../src/features/skill-map/organic-layout.ts";
import { serverLayout } from "../src/features/skill-map/server-layout.ts";
import { treeLayout } from "../src/features/skill-map/tree-layout.ts";
import { mapPerformance } from "../src/features/skill-map/map-performance.ts";
import { eventKey, indexEvents } from "../src/features/learner/event-index.ts";
import { effectiveEvents } from "../src/features/learner/evidence-state.ts";
import {
  prerequisiteLabel,
  prerequisiteLabels,
} from "../src/features/learner/prerequisites.ts";
import { layoutFixture, accountFixture } from "./map-performance-fixture.mjs";
import { visibleSkills } from "../src/features/skill-map/visible-skills.ts";
const hash = (value) =>
  createHash("sha256").update(JSON.stringify(value)).digest("hex");
let groups = 0;
const test = (label, action) => {
  action();
  groups++;
  console.log("PASS " + label);
};
const frozen = {
  details: [
    "334a3cd9f6b74cf7ed6217489fc448b9319ceb45eb025172d652c00666716842",
    "2f3e77bb2ed270842242d8b627ad9623be4fe69f284210e4da04a75ce9eefa32",
    "eb5f985c17c586160e10b21ad7dc3959daaf4680a6b2a505c4206b69410b234e",
  ],
  chain: [
    "565867bd4b8f6e8eb96dde882a425b361ee294517e303eea643248f7e335d6b0",
    "220bf6da17a6076f3fb0e5f57d2b7ee14c3a2415781d751b1bd3471f80846b7a",
    "8328aea9cb6cf4d58b4679adf83598cb616501899d437309e3c6513e4b0db942",
  ],
};
test("20/100/240节点的两种小图坐标与优化前冻结摘要一致", () => {
  for (const shape of ["details", "chain"])
    [20, 100, 240].forEach((size, i) => {
      const f = layoutFixture(size, shape);
      assert.equal(hash(organicLayout(f.nodes, f.edges)), frozen[shape][i]);
    });
});
test("高级浅绿布局索引不改变既有坐标", () => {
  const hashes = [
    "97f3d25f0d25952b0b054ff969c478282d2d8f209eb65a00f0dd37d78a658fe4",
    "7d3f85c631a0cede4f5f939c6928c5bf110465f1994bd5fa503b96d653097645",
    "240f527ae89004e0c90ba977aae9a8b017e01079eb07cb62eb3594e5c8f1900c",
  ];
  [20, 100, 240].forEach((size, i) =>
    assert.equal(hash(serverLayout(accountFixture(size).graph)), hashes[i]),
  );
});
test("3000节点布局完整/有限/确定，不改变图；环和不连通节点不挂起", () => {
  for (const shape of ["details", "chain"]) {
    const f = layoutFixture(3000, shape),
      before = JSON.stringify(f),
      result = organicLayout(f.nodes, f.edges);
    assert.equal(Object.keys(result).length, 3000);
    assert(
      Object.values(result).every(
        (p) => Number.isFinite(p.x) && Number.isFinite(p.y),
      ),
    );
    assert.equal(hash(organicLayout(f.nodes, f.edges)), hash(result));
    assert.equal(JSON.stringify(f), before);
    assert.deepEqual(result["synthetic-root"], { x: 600, y: 480 });
  }
  const f = layoutFixture(500, "chain");
  f.edges.push({
    source: "synthetic-root",
    target: "synthetic-node-2",
    relation: "prerequisite",
  });
  f.nodes.push({ id: "disconnected", kind: "application" });
  assert.equal(Object.keys(organicLayout(f.nodes, f.edges)).length, 501);
});
test("树布局保留固定槽位/父子位置，返回副本不污染后续目标", () => {
  const skills = layoutFixture(20).nodes.map((n) => ({
    ...n,
    scope: "scope",
    position: { x: 0, y: 0 },
    title: n.id,
    subtitle: "",
    description: "",
    minutes: "",
  }));
  const before = JSON.stringify(skills);
  const result = treeLayout(skills);
  assert.deepEqual(result["synthetic-root"], { x: 150, y: 0 });
  const child = skills.find((n) => n.parent);
  assert.equal(result[child.id].x, 1200);
  assert.equal(JSON.stringify(skills), before);
  result["synthetic-root"].x = 999;
  assert.equal(treeLayout(skills)["synthetic-root"].x, 150);
});
test("自动大图/低配/小屏节能，手动覆盖保留减少动效和后台暂停", () => {
  const normal = {
    mode: "auto",
    nodes: 20,
    edges: 19,
    narrow: false,
    lowPower: false,
    reduced: false,
  };
  assert.equal(mapPerformance(normal).motion, true);
  for (const override of [
    { nodes: 300 },
    { edges: 600 },
    { narrow: true },
    { lowPower: true },
    { mode: "economy" },
  ])
    assert.equal(mapPerformance({ ...normal, ...override }).economy, true);
  const full = mapPerformance({
    ...normal,
    mode: "full",
    nodes: 1000,
    reduced: true,
  });
  assert.equal(full.economy, false);
  assert.equal(full.motion, false);
  assert.equal(full.virtualize, true);
  assert.equal(mapPerformance({ ...normal, hidden: true }).motion, false);
});
test("证据索引保留目标/节点/范围边界与有效更正，不按标题合并", () => {
  const records = [
    {
      id: "a",
      goalId: "g",
      nodeId: "n",
      scope: "原范围",
      type: "self-report",
      evidenceKey: "key-a",
    },
    {
      id: "b",
      goalId: "g",
      nodeId: "n",
      scope: "新范围",
      type: "self-report",
      supersedesEventId: "a",
      evidenceKey: "key-b",
    },
    {
      id: "other",
      goalId: "other",
      nodeId: "n",
      scope: "新范围",
      type: "self-report",
      evidenceKey: "key-other",
    },
    {
      id: "unaligned",
      goalId: "g",
      nodeId: "",
      scope: "新范围",
      type: "self-report",
    },
  ];
  const effective = effectiveEvents(records);
  const account = indexEvents(effective, true);
  assert.equal(account.has("key-a"), false);
  assert.deepEqual(
    account.get("key-b").map((e) => e.id),
    ["b"],
  );
  assert.equal(account.size, 2);
  const guest = indexEvents(effective, false);
  assert.deepEqual(
    guest
      .get(eventKey("g", { id: "n", scope: "新范围" }, false))
      .map((e) => e.id),
    ["b"],
  );
  assert.equal(
    guest.has(eventKey("g", { id: "n", scope: "原范围" }, false)),
    false,
  );
});
test("批量先修标签与原all/any/optional多组语义一致", () => {
  const links = [
    {
      id: "a",
      source: "a",
      target: "g",
      relation: "prerequisite",
      prerequisite_group: { group_id: "one", rule: "any" },
    },
    {
      id: "b",
      source: "b",
      target: "g",
      relation: "prerequisite",
      prerequisite_group: { group_id: "one", rule: "any" },
    },
    {
      id: "c",
      source: "c",
      target: "g",
      relation: "prerequisite",
      prerequisite_group: { group_id: "two", rule: "all" },
    },
    {
      id: "d",
      source: "d",
      target: "g",
      relation: "prerequisite",
      requirement: "optional",
    },
    { id: "e", source: "e", target: "other", relation: "prerequisite" },
    { id: "f", source: "g", target: "detail", relation: "composition" },
  ];
  const labels = prerequisiteLabels(links);
  for (const l of links.filter((l) => l.relation === "prerequisite"))
    assert.equal(labels.get(l.id), prerequisiteLabel(l, links));
  assert.equal(labels.has("f"), false);
});
test("局部分支/搜索/显式全展开不改变完整图，深层及环安全", () => {
  const skills = layoutFixture(1000).nodes.map((n, i) => ({
    ...n,
    title: "合成知识 " + i,
  }));
  const before = JSON.stringify(skills),
    root = skills[0];
  assert.equal(visibleSkills(skills, root, true, false, true, "").length, 81);
  const detail = skills.at(-1),
    branch = visibleSkills(skills, detail, true, false, true, "");
  assert(branch.some((n) => n.id === detail.id));
  assert(branch.some((n) => n.id === detail.parent));
  assert(branch.length > 81 && branch.length < 1000);
  assert.equal(visibleSkills(skills, root, true, true, true, "").length, 1000);
  assert.equal(
    visibleSkills(skills, root, true, false, false, "").length,
    1000,
  );
  assert.equal(visibleSkills(skills, root, false, false, true, "").length, 81);
  assert.equal(
    visibleSkills(skills, detail, false, false, true, "").length,
    82,
  );
  assert.equal(
    visibleSkills(skills, root, true, false, true, "合成知识").length,
    6,
  );
  assert.equal(
    visibleSkills(skills, root, true, false, true, "合成知识 999")[0].id,
    detail.id,
  );
  assert.equal(JSON.stringify(skills), before);
  const cyclic = [
    { id: "root", title: "root", kind: "goal" },
    { id: "a", parent: "b", kind: "detail", title: "a" },
    { id: "b", parent: "a", kind: "detail", title: "b" },
  ];
  assert.equal(
    visibleSkills(cyclic, cyclic[1], true, false, true, "").length,
    3,
  );
});
console.log("Passed " + groups + " groups");
