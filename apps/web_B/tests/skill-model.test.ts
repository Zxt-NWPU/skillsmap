import assert from 'node:assert/strict';
import test from 'node:test';
import {
  STORAGE_KEY, acceptChange, createGoal, createInitialState, createPracticeGoal,
  getNodeLearning, getVisibleNodes, isValidState, mergeDomainTrees, proposeExpansion,
  readStoredState, recordAssessment, rejectChange, setLearningState, undoGraphChange, writeStoredState,
} from '../src/features/skill-map/skill-model.ts';

function memoryStorage(initial?: string) {
  const values = new Map<string, string>(initial ? [[STORAGE_KEY, initial]] : []);
  return { getItem: (key: string) => values.get(key) ?? null, setItem: (key: string, value: string) => { values.set(key, value); } };
}

test('REQ-004/006: synthetic demo has three relation kinds and a smaller overview', () => {
  const state = createInitialState();
  assert.equal(isValidState(state), true);
  assert.equal(Object.keys(state.nodes).length, 32);
  assert.equal(getVisibleNodes(state).length, 8);
  assert.equal(getVisibleNodes(state, state.activeTreeId, 'detail').length, 17);
  assert.deepEqual(new Set(state.edges.map((edge) => edge.kind)), new Set(['prerequisite', 'composition', 'application']));
});

test('REQ-012: self-check evidence and manual learning remain independent', () => {
  let state = createInitialState();
  state = setLearningState(state, 'ai-prompt', 'learned');
  state = recordAssessment(state, 'ai-prompt', { answer: '只检查如何约束输出格式', feedback: '演示记录，未自动评分', scope: '输出格式', passed: false });
  assert.equal(getNodeLearning(state, 'ai-prompt'), 'learned');
  assert.equal(state.abilities['ability-prompt'].assessments.at(-1)?.passed, false);
  state = setLearningState(state, 'ai-prompt', 'learning');
  assert.equal(state.abilities['ability-prompt'].assessments.length, 1);
  assert.equal(state.abilities['ability-prompt'].events.length, 2);
  assert.equal(getNodeLearning(state, 'ai-llm'), 'learning');
});

test('REQ-016/017: expansion previews, rejection, acceptance and undo preserve evidence', () => {
  let state = setLearningState(createInitialState(), 'ai-prompt', 'learned');
  const originalTree = [...state.trees.find((tree) => tree.id === state.activeTreeId)!.nodeIds];
  const before = structuredClone(state);
  const proposed = proposeExpansion(state, 'ai-prompt');
  assert.equal(proposed.pendingChange?.addedNodes.length, 3);
  assert.deepEqual(proposed.trees, before.trees);
  assert.deepEqual(rejectChange(proposed), before);
  state = acceptChange(proposed);
  const childId = 'ai-prompt-detail-1';
  assert.equal(getNodeLearning(state, childId), 'not-started', 'children do not inherit parent mastery');
  state = setLearningState(state, childId, 'learning');
  state = recordAssessment(state, childId, { answer: '一个限制范围的示例', feedback: '保留局部检查记录', scope: '任务约束的一个例子', passed: true });
  const evidence = structuredClone(state.abilities[state.nodes[childId].abilityId]);
  const restored = undoGraphChange(state);
  assert.deepEqual(restored.trees.find((tree) => tree.id === restored.activeTreeId)!.nodeIds, originalTree);
  assert.deepEqual(restored.abilities[restored.nodes[childId].abilityId], evidence);
  assert.equal(getNodeLearning(restored, 'ai-prompt'), 'learned');
  assert.equal(restored.abilities['ability-prompt'].events.length, 1);
  assert.equal(isValidState(restored), true);
  const reaccepted = acceptChange(proposeExpansion(restored, 'ai-prompt'));
  assert.deepEqual(reaccepted.abilities[reaccepted.nodes[childId].abilityId], evidence, 'expanding again reuses historical identity');
});

test('REQ-008/009: merge retains separate goal routes and capability records; undo restores both trees', () => {
  let state = createInitialState();
  state = setLearningState(state, 'ai-data', 'learned');
  state = recordAssessment(state, 'ai-data', { answer: 'HTTP 请求返回 JSON', feedback: '局部示例', scope: '读取 API JSON', passed: true });
  const initialRoutes = Object.fromEntries(state.goals.map((goal) => [goal.id, [...goal.routeNodeIds]]));
  const evidence = structuredClone(state.abilities);
  const merged = mergeDomainTrees(state, 'tree-rag', 'tree-ai');
  assert.equal(merged.trees.length, state.trees.length - 1);
  assert.equal(merged.goals.find((goal) => goal.id === 'goal-rag')!.treeId, 'tree-ai');
  assert.deepEqual(Object.fromEntries(merged.goals.map((goal) => [goal.id, goal.routeNodeIds])), initialRoutes);
  assert.deepEqual(merged.abilities, evidence);
  assert.equal(getNodeLearning(merged, 'web-api'), 'learned', 'shared HTTP capability is visible across domains');
  assert.equal(isValidState(merged), true);
  const restored = undoGraphChange(merged);
  assert.deepEqual(restored.trees.find((tree) => tree.id === 'tree-rag'), state.trees.find((tree) => tree.id === 'tree-rag'));
  assert.equal(restored.goals.find((goal) => goal.id === 'goal-rag')!.treeId, 'tree-rag');
  assert.deepEqual(restored.abilities, evidence);
  assert.equal(isValidState(restored), true);
  assert.equal(mergeDomainTrees(state, 'tree-web', 'tree-ai'), state, 'cross-domain trees must stay separate');
});

test('REQ-019: practice goals preserve shared learning without making applications compulsory', () => {
  const state = createInitialState();
  const practice = createPracticeGoal(state, 'ai-assistant');
  const goal = practice.goals.find((item) => item.id === practice.activeGoalId)!;
  assert.equal(goal.mode, 'practice');
  assert.ok(goal.routeNodeIds.includes('ai-assistant'));
  assert.deepEqual(practice.abilities, state.abilities);
  assert.deepEqual(practice.goals.find((item) => item.id === 'goal-ai')!.routeNodeIds, state.goals[0].routeNodeIds);
  assert.equal(isValidState(practice), true);
  assert.equal(createPracticeGoal(state, 'ai-python'), state);
});

test('REQ-002/003: open goals accept arbitrary domains and mark the scaffold honestly', () => {
  const state = createGoal(createInitialState(), { title: '  学习植物分类  ', domainId: 'biology', boundary: '只学习常见树木，排除分子生物学。' });
  const goal = state.goals.find((item) => item.id === state.activeGoalId)!;
  assert.equal(goal.title, '学习植物分类');
  assert.equal(goal.domainId, 'biology');
  assert.equal(goal.demo, true);
  assert.equal(goal.boundary, '只学习常见树木，排除分子生物学。');
  assert.ok(getVisibleNodes(state).every((node) => node.description.includes('尚未进行 AI 规划')));
  assert.equal(isValidState(state), true);
  assert.equal(createGoal(state, { title: '   ' }), state);
});

test('REQ-021: graph undo does not delete goals created after a change', () => {
  let state = acceptChange(proposeExpansion(createInitialState(), 'ai-prompt'));
  state = createGoal(state, { title: '学习摄影', domainId: 'photography' });
  const goalId = state.activeGoalId;
  const treeId = state.activeTreeId;
  state = undoGraphChange(state);
  assert.ok(state.goals.some((goal) => goal.id === goalId));
  assert.ok(state.trees.some((tree) => tree.id === treeId));
  assert.equal(isValidState(state), true);
});

test('REQ-017/021: undoing a merge preserves routes of practice goals created later', () => {
  let state = mergeDomainTrees(createInitialState(), 'tree-rag', 'tree-ai');
  state = createPracticeGoal(state, 'rag-search-app');
  const goalId = state.activeGoalId;
  const goal = state.goals.find((item) => item.id === goalId)!;
  const route = [...goal.routeNodeIds];
  state = setLearningState(state, 'rag-search-app', 'learning');
  const evidence = structuredClone(state.abilities['ability-search-assistant']);
  state = undoGraphChange(state);
  assert.equal(state.goals.find((item) => item.id === 'goal-rag')!.treeId, 'tree-rag');
  assert.deepEqual(state.goals.find((item) => item.id === goalId)!.routeNodeIds, route);
  assert.ok(route.every((id) => state.trees.find((tree) => tree.id === goal.treeId)!.nodeIds.includes(id)));
  assert.deepEqual(state.abilities['ability-search-assistant'], evidence);
  assert.equal(isValidState(state), true);
  const storage = memoryStorage();
  assert.equal(writeStoredState(state, storage), true);
  assert.deepEqual(readStoredState(storage), state);
});

test('local persistence round-trips evidence and rejects malformed or inaccessible storage', () => {
  const storage = memoryStorage();
  const state = recordAssessment(setLearningState(createInitialState(), 'ai-rag', 'learning'), 'ai-rag', {
    answer: '先检索相关资料，再结合资料回答', feedback: '仅记录这个问题', scope: 'RAG 的基本流程', passed: true,
  });
  assert.equal(writeStoredState(state, storage), true);
  assert.deepEqual(readStoredState(storage), state);
  for (const bad of ['{', '{}', JSON.stringify({ ...state, nodes: [] }), JSON.stringify({ ...state, activeGoalId: 'missing' }), JSON.stringify({ ...state, trees: [{ ...state.trees[0], nodeIds: ['missing'] }] })]) {
    assert.deepEqual(readStoredState(memoryStorage(bad)), createInitialState());
  }
  const corrupt = structuredClone(state);
  corrupt.abilities['ability-rag'].assessments[0].passed = 'yes' as unknown as boolean;
  assert.equal(writeStoredState(corrupt, storage), false);
  const blocked = { getItem: () => { throw new Error('blocked'); }, setItem: () => { throw new Error('quota'); } };
  assert.deepEqual(readStoredState(blocked), createInitialState());
  assert.equal(writeStoredState(state, blocked), false);
});

test('pending changes survive reload only when their references and identities are intact', () => {
  const state = proposeExpansion(createInitialState(), 'ai-prompt');
  const storage = memoryStorage();
  assert.equal(writeStoredState(state, storage), true);
  assert.deepEqual(readStoredState(storage), state);
  const corruptEdge = structuredClone(state);
  corruptEdge.pendingChange!.addedEdges[0].target = 'missing-node';
  const corruptIdentity = structuredClone(state);
  corruptIdentity.pendingChange!.addedNodes[1].id = corruptIdentity.pendingChange!.addedNodes[0].id;
  const corruptDomain = structuredClone(state);
  corruptDomain.pendingChange!.addedNodes[0].domainId = 'unrelated-domain';
  for (const corrupt of [corruptEdge, corruptIdentity, corruptDomain]) {
    assert.equal(isValidState(corrupt), false);
    assert.equal(writeStoredState(corrupt, storage), false);
    assert.deepEqual(readStoredState(memoryStorage(JSON.stringify(corrupt))), createInitialState());
  }
});
