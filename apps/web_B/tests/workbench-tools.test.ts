import assert from 'node:assert/strict';
import test from 'node:test';
import {
  acceptChange, createInitialState, getNodeLearning, isValidState, proposeExpansion,
  recordAssessment, rejectChange, setLearningState, undoGraphChange,
} from '../src/features/skill-map/skill-model.ts';
import {
  createMarkdownReport, getTimeline, layoutSkillHierarchy, proposeManualAddition,
} from '../src/features/skill-map/workbench-tools.ts';

test('manual additions remain previews; rejection leaves the graph and evidence unchanged', () => {
  const state = setLearningState(createInitialState(), 'ai-prompt', 'learned');
  const before = structuredClone(state);
  const candidate = proposeManualAddition(state, 'ai-prompt', '  边界条件检查  ');
  assert.notEqual(candidate, state);
  assert.equal(candidate.pendingChange?.addedNodes[0].title, '边界条件检查');
  assert.equal(candidate.pendingChange?.addedEdges[0].kind, 'composition');
  assert.equal(candidate.pendingChange?.addedNodes[0].kind, 'knowledge');
  assert.deepEqual(candidate.nodes, before.nodes);
  assert.deepEqual(candidate.abilities, before.abilities);
  assert.deepEqual(candidate.edges, before.edges);
  assert.deepEqual(candidate.trees, before.trees);
  assert.deepEqual(state, before, 'input is not mutated');
  assert.deepEqual(rejectChange(candidate), before);
  assert.equal(isValidState(candidate), true);
});

test('hierarchy orders visible prerequisite and composition edges without forcing optional applications', () => {
  const state = createInitialState();
  const nodes = ['ai-python', 'ai-prompt', 'ai-agent', 'ai-assistant'].map((id) => state.nodes[id]);
  const before = structuredClone(nodes);
  const edges = [
    { id: 'prior', source: 'ai-python', target: 'ai-prompt', kind: 'prerequisite' as const },
    { id: 'part', source: 'ai-prompt', target: 'ai-agent', kind: 'composition' as const },
    { id: 'optional', source: 'ai-agent', target: 'ai-assistant', kind: 'application' as const },
  ];
  const edgeBefore = structuredClone(edges);
  const arranged = layoutSkillHierarchy(nodes, edges);
  const byId = Object.fromEntries(arranged.map((node) => [node.id, node]));
  assert.ok(byId['ai-python'].y < byId['ai-prompt'].y);
  assert.ok(byId['ai-prompt'].y < byId['ai-agent'].y);
  assert.equal(byId['ai-assistant'].y, byId['ai-python'].y, 'optional applications do not force a deeper learning level');
  assert.deepEqual(arranged.map((node) => node.id), nodes.map((node) => node.id));
  assert.deepEqual(nodes, before);
  assert.deepEqual(edges, edgeBefore);
  assert.deepEqual(layoutSkillHierarchy(nodes, edges), arranged);
});

test('cyclic and wide hierarchy layouts remain deterministic, finite and within the display bounds', () => {
  const state = createInitialState();
  const source = state.nodes['ai-prompt'];
  const nodes = Array.from({ length: 40 }, (_, i) => ({ ...source, id: `wide-${i}` }));
  const edges = [
    { id: 'cycle-a', source: 'wide-0', target: 'wide-1', kind: 'composition' as const },
    { id: 'cycle-b', source: 'wide-1', target: 'wide-0', kind: 'prerequisite' as const },
  ];
  const result = layoutSkillHierarchy(nodes, edges);
  assert.equal(result.length, nodes.length);
  assert.ok(result.every((node) => Number.isFinite(node.x) && Number.isFinite(node.y)
    && Math.abs(node.x) <= 430 && Math.abs(node.y) <= 280));
  assert.deepEqual(layoutSkillHierarchy(nodes, edges), result);
  assert.deepEqual(layoutSkillHierarchy([], edges), []);
  const chain = nodes.slice(0, 10);
  const longEdges = chain.slice(1).map((node, i) => ({ id: `chain-${i}`, source: chain[i].id, target: node.id, kind: 'prerequisite' as const }));
  const tall = layoutSkillHierarchy(chain, longEdges);
  assert.ok(tall.every((node) => Math.abs(node.y) <= 280));
  assert.ok(tall.slice(1).every((node, i) => node.y > tall[i].y));
});

test('acceptance creates blank ability; structural rollback preserves subsequent learning and checks', () => {
  const state = setLearningState(createInitialState(), 'ai-prompt', 'learned');
  const candidate = proposeManualAddition(state, 'ai-prompt', '约束冲突');
  const child = candidate.pendingChange!.addedNodes[0];
  let accepted = acceptChange(candidate);
  assert.equal(getNodeLearning(accepted, child.id), 'not-started');
  assert.deepEqual(accepted.abilities[child.abilityId], { learning: 'not-started', events: [], assessments: [] });
  assert.deepEqual(accepted.nodes['ai-prompt'], state.nodes['ai-prompt'], 'parent kind and structure remain intact');
  accepted = setLearningState(accepted, child.id, 'learning');
  accepted = recordAssessment(accepted, child.id, {
    answer: '用两个互相矛盾的约束举例', feedback: '演示记录，没有正式评分', scope: '一个约束冲突例子', passed: false,
  });
  const evidence = structuredClone(accepted.abilities[child.abilityId]);
  const restored = undoGraphChange(accepted);
  assert.deepEqual(restored.abilities[child.abilityId], evidence);
  assert.equal(restored.nodes[child.id].id, child.id);
  assert.ok(!restored.trees.find((tree) => tree.id === restored.activeTreeId)!.nodeIds.includes(child.id));
  assert.equal(isValidState(restored), true);
  assert.ok(createMarkdownReport(restored).includes('一个约束冲突例子'), 'current-goal historical evidence remains in export');
});

test('manual addition guards drafts and title limits but allows adding to already expanded topics', () => {
  const state = createInitialState();
  for (const title of ['', '  ', '长'.repeat(121)]) assert.equal(proposeManualAddition(state, 'ai-prompt', title), state);
  assert.equal(proposeManualAddition(state, 'missing', '新技能'), state);
  assert.equal(proposeManualAddition(state, 'web-html', '其他领域'), state);
  const draft = proposeExpansion(state, 'ai-prompt');
  assert.equal(proposeManualAddition(draft, 'ai-prompt', '不要覆盖旧候选'), draft);
  const expanded = acceptChange(draft);
  const extra = proposeManualAddition(expanded, 'ai-prompt', '额外练习');
  assert.equal(extra.pendingChange?.addedNodes.length, 1);
  assert.equal(isValidState(acceptChange(extra)), true);
  const another = proposeManualAddition(expanded, 'ai-prompt', '额外练习');
  assert.notEqual(extra.pendingChange!.addedNodes[0].id, another.pendingChange!.addedNodes[0].id);
  assert.equal(extra.pendingChange!.addedNodes[0].id, extra.pendingChange!.addedEdges[0].target, 'draft identity is allocated once');
});

test('timeline keeps actual evidence timestamps and honest undated structural version order', () => {
  let state = setLearningState(createInitialState(), 'ai-prompt', 'learned');
  state = recordAssessment(state, 'ai-prompt', { answer: '测试回答', feedback: '仅演示', scope: '局部范围', passed: false });
  state.abilities['ability-prompt'].events[0].timestamp = '2026-10-01T10:00:00.000Z';
  state.abilities['ability-prompt'].assessments[0].timestamp = '2026-10-02T10:00:00.000Z';
  state = acceptChange(proposeManualAddition(state, 'ai-prompt', '第一项'));
  state = acceptChange(proposeManualAddition(state, 'ai-prompt', '第二项'));
  const before = structuredClone(state);
  const entries = getTimeline(state);
  assert.equal(entries[0].kind, 'assessment');
  assert.equal(entries[0].timestamp, '2026-10-02T10:00:00.000Z');
  assert.equal(entries[1].kind, 'learning');
  const graph = entries.filter((entry) => entry.kind === 'graph');
  assert.deepEqual(graph.map((entry) => entry.order), [2, 1]);
  assert.ok(graph.every((entry) => entry.timestamp === null));
  assert.ok(graph.every((entry) => entry.description.includes('未记录发生时间')));
  assert.equal(new Set(entries.map((entry) => entry.id)).size, entries.length);
  assert.deepEqual(state, before);
});

test('Markdown report includes current goal, three relations, independent evidence scopes and demo limits', () => {
  let state = setLearningState(createInitialState(), 'ai-prompt', 'learned');
  state = recordAssessment(state, 'ai-prompt', { answer: '一个输出格式例子', feedback: '演示反馈', scope: '仅输出格式', passed: false });
  const report = createMarkdownReport(state);
  const goal = state.goals.find((item) => item.id === state.activeGoalId)!;
  assert.ok(report.includes(goal.title));
  assert.ok(report.includes(goal.boundary));
  for (const text of ['演示学习路线', '先修基础', '内部组成', '发展与应用', '已自行标记', '仅输出格式', '未接入真实 AI 规划', '不代表整个主题掌握']) assert.ok(report.includes(text), text);
  assert.ok(!report.includes('真实算法已实现'));
  state.goals.find((item) => item.id === state.activeGoalId)!.title = '目标 [测试] <script>';
  assert.ok(createMarkdownReport(state).includes('目标 \\[测试\\] \\<script\\>'));
});
