import demoFixture from '../../../../../data/fixtures/skillsmap-demo.json';

/** Frontend demo state only; this is not an API or algorithm contract. */
export type RelationKind = 'prerequisite' | 'composition' | 'application';
export type LearningState = 'not-started' | 'learning' | 'learned';
export type NodeKind = 'topic' | 'module' | 'knowledge' | 'application';

export interface LearningResource {
  id: string;
  title: string;
  url: string;
  platform: string;
  type: 'documentation' | 'code' | 'video';
  difficulty: '入门' | '进阶';
  qualityBasis: string;
  prerequisites: string;
  reviewed: false;
  search?: boolean;
}

export interface SkillNode {
  id: string;
  title: string;
  subtitle: string;
  description: string;
  domainId: string;
  kind: NodeKind;
  abilityId: string;
  parentId?: string;
  x: number;
  y: number;
  estimatedTime: string;
  resources: LearningResource[];
}

export interface SkillEdge {
  id: string;
  source: string;
  target: string;
  kind: RelationKind;
}

export interface Goal {
  id: string;
  title: string;
  domainId: string;
  treeId: string;
  boundary: string;
  routeNodeIds: string[];
  mode: 'learning' | 'practice';
  demo: true;
}

export interface DomainTree {
  id: string;
  title: string;
  domainId: string;
  nodeIds: string[];
  goalIds: string[];
}

export interface Assessment {
  id: string;
  nodeId: string;
  goalId: string;
  answer: string;
  feedback: string;
  scope: string;
  passed: boolean;
  source: 'demo-self-check';
  timestamp: string;
}

export interface LearningEvent {
  id: string;
  nodeId: string;
  goalId: string;
  learning: LearningState;
  scope: string;
  timestamp: string;
}

export interface AbilityRecord {
  learning: LearningState;
  assessments: Assessment[];
  events: LearningEvent[];
}

export interface GraphChange {
  id: string;
  title: string;
  reason: string;
  treeId: string;
  parentId: string;
  addedNodes: SkillNode[];
  addedEdges: SkillEdge[];
}

export interface GraphHistory {
  id: string;
  title: string;
  kind: 'expansion' | 'merge';
  beforeTrees: DomainTree[];
  addedNodeIds: string[];
  beforeGoalTreeIds: Record<string, string>;
  activeTreeId: string;
  activeGoalId: string;
}

export interface SkillState {
  version: 1;
  nodes: Record<string, SkillNode>;
  edges: SkillEdge[];
  trees: DomainTree[];
  goals: Goal[];
  abilities: Record<string, AbilityRecord>;
  activeTreeId: string;
  activeGoalId: string;
  pendingChange: GraphChange | null;
  history: GraphHistory[];
}

type DemoFixture = {
  resources: LearningResource[];
  nodes: (Omit<SkillNode, 'resources'> & { resourceIds: string[] })[];
  edges: [string, string, RelationKind][];
  trees: DomainTree[];
  goals: Goal[];
  learning: Record<string, LearningState>;
  activeTreeId: string;
  activeGoalId: string;
};

const fixture = demoFixture as unknown as DemoFixture;
export const STORAGE_KEY = 'skillsmap.galaxy.demo.v1';
const blankAbility = (): AbilityRecord => ({ learning: 'not-started', assessments: [], events: [] });
const unique = <T,>(items: T[]): T[] => [...new Set(items)];
const createId = (kind: string): string => `${kind}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 9)}`;
const cloneTree = (tree: DomainTree): DomainTree => ({ ...tree, nodeIds: [...tree.nodeIds], goalIds: [...tree.goalIds] });

export function createInitialState(): SkillState {
  const resources = Object.fromEntries(fixture.resources.map((resource) => [resource.id, resource]));
  const nodes = Object.fromEntries(fixture.nodes.map(({ resourceIds, ...node }) => [
    node.id,
    { ...node, resources: resourceIds.map((id) => ({ ...resources[id] })) },
  ]));
  const abilities = Object.fromEntries(Object.values(nodes).map((node) => [
    node.abilityId,
    { ...blankAbility(), learning: fixture.learning[node.abilityId] ?? 'not-started' },
  ]));
  return {
    version: 1,
    nodes,
    edges: fixture.edges.map(([source, target, kind]) => ({ id: `${source}-${kind}-${target}`, source, target, kind })),
    trees: fixture.trees.map(cloneTree),
    goals: fixture.goals.map((goal) => ({ ...goal, routeNodeIds: [...goal.routeNodeIds] })),
    abilities,
    activeTreeId: fixture.activeTreeId,
    activeGoalId: fixture.activeGoalId,
    pendingChange: null,
    history: [],
  };
}

export function getNodeLearning(state: SkillState, nodeId: string): LearningState {
  const node = state.nodes[nodeId];
  return node ? state.abilities[node.abilityId]?.learning ?? 'not-started' : 'not-started';
}

export function getNodeAssessment(state: SkillState, nodeId: string): Assessment | undefined {
  const node = state.nodes[nodeId];
  return node ? state.abilities[node.abilityId]?.assessments.at(-1) : undefined;
}

export function getVisibleNodes(
  state: SkillState,
  treeId = state.activeTreeId,
  scale: 'overview' | 'detail' = 'overview',
): SkillNode[] {
  const tree = state.trees.find((item) => item.id === treeId);
  return (tree?.nodeIds ?? []).map((id) => state.nodes[id])
    .filter((node): node is SkillNode => Boolean(node) && (scale === 'detail' || node.kind !== 'knowledge'));
}

/** Arbitrary goals are editable demo scaffolds, never fabricated generated plans. */
export function createGoal(
  state: SkillState,
  input: { title: string; domainId?: string; boundary?: string },
): SkillState {
  const title = input.title.trim();
  if (!title) return state;
  const domainId = input.domainId?.trim() || 'open';
  const goalId = createId('goal');
  const treeId = createId('tree');
  const rootId = createId('node');
  const labels = [
    ['已有基础', '待澄清你已经会什么', 'topic', -260, 120],
    [title, '开放目标 · 待完善', 'topic', 0, 0],
    ['内部组成', '待补充模块与知识点', 'module', 220, -140],
    ['发展与应用', '待澄清希望完成的作品', 'application', 140, 220],
  ] as const;
  const addedNodes: SkillNode[] = labels.map(([nodeTitle, subtitle, kind, x, y], index) => ({
    id: index === 1 ? rootId : `${rootId}-${index}`,
    title: nodeTitle,
    subtitle,
    description: '这是根据输入创建的演示骨架，尚未进行 AI 规划或资料检索。可继续澄清基础、范围与用途。',
    domainId,
    kind,
    abilityId: `ability-${rootId}-${index}`,
    ...(index === 2 ? { parentId: rootId } : {}),
    x, y,
    estimatedTime: '待确定',
    resources: [],
  }));
  const relations: [number, number, RelationKind][] = [[0, 1, 'prerequisite'], [1, 2, 'composition'], [1, 3, 'application']];
  const addedEdges = relations.map(([from, to, kind]) => ({
    id: `${addedNodes[from].id}-${kind}-${addedNodes[to].id}`,
    source: addedNodes[from].id,
    target: addedNodes[to].id,
    kind,
  }));
  const goal: Goal = {
    id: goalId, title, domainId, treeId,
    boundary: input.boundary?.trim() || '目标边界待澄清：用途、已有基础、目标深度与排除项。',
    routeNodeIds: [addedNodes[0].id, rootId], mode: 'learning', demo: true,
  };
  return {
    ...state,
    nodes: { ...state.nodes, ...Object.fromEntries(addedNodes.map((node) => [node.id, node])) },
    edges: [...state.edges, ...addedEdges],
    trees: [...state.trees, { id: treeId, title, domainId, nodeIds: addedNodes.map((node) => node.id), goalIds: [goalId] }],
    goals: [...state.goals, goal],
    abilities: { ...state.abilities, ...Object.fromEntries(addedNodes.map((node) => [node.abilityId, blankAbility()])) },
    activeTreeId: treeId,
    activeGoalId: goalId,
    pendingChange: null,
  };
}

export function setLearningState(state: SkillState, nodeId: string, learning: LearningState): SkillState {
  const node = state.nodes[nodeId];
  if (!node || !['not-started', 'learning', 'learned'].includes(learning)) return state;
  const record = state.abilities[node.abilityId] ?? blankAbility();
  const event: LearningEvent = {
    id: createId('learning'), nodeId, goalId: state.activeGoalId, learning,
    scope: node.title, timestamp: new Date().toISOString(),
  };
  return {
    ...state,
    abilities: { ...state.abilities, [node.abilityId]: { ...record, learning, events: [...record.events, event] } },
  };
}

export function recordAssessment(
  state: SkillState,
  nodeId: string,
  input: Pick<Assessment, 'answer' | 'feedback' | 'scope' | 'passed'>,
): SkillState {
  const node = state.nodes[nodeId];
  if (!node || !input.answer.trim() || !input.scope.trim()) return state;
  const record = state.abilities[node.abilityId] ?? blankAbility();
  const assessment: Assessment = {
    ...input, id: createId('assessment'), nodeId, goalId: state.activeGoalId,
    source: 'demo-self-check', timestamp: new Date().toISOString(),
  };
  return {
    ...state,
    abilities: { ...state.abilities, [node.abilityId]: { ...record, assessments: [...record.assessments, assessment] } },
  };
}

const expansionTitles: Record<string, [string, string, string]> = {
  'ai-prompt': ['任务与约束', '上下文组织', '示例与输出格式'],
  'ai-rag': ['切分边界', '检索结果检查', '引用覆盖范围'],
  'ai-llm': ['模型输入输出', '上下文实验', '能力边界检查'],
  'ai-agent': ['工具输入规范', '失败与重试', '行动结果验证'],
};

/** Proposed child nodes remain outside the current graph until acceptance. */
export function proposeExpansion(state: SkillState, nodeId: string): SkillState {
  const node = state.nodes[nodeId];
  const tree = state.trees.find((item) => item.id === state.activeTreeId);
  if (!node || !tree?.nodeIds.includes(nodeId)) return state;
  const titles = expansionTitles[nodeId] ?? [`${node.title} · 基础概念`, `${node.title} · 动手练习`, `${node.title} · 边界与自查`];
  const addedNodes = titles.map<SkillNode>((title, index) => ({
    id: `${nodeId}-detail-${index + 1}`, title,
    subtitle: '演示细分 · 可调整',
    description: `围绕「${node.title}」的演示细分项。需结合具体目标补充资料与学习范围；不会继承父节点的学会状态。`,
    domainId: node.domainId, kind: 'knowledge', abilityId: `${node.abilityId}-detail-${index + 1}`,
    parentId: nodeId, x: node.x + [-90, 5, 90][index], y: node.y + [-70, -115, -60][index],
    estimatedTime: '待确定', resources: [],
  })).filter((child) => !tree.nodeIds.includes(child.id));
  if (addedNodes.length === 0) return state;
  const change: GraphChange = {
    id: createId('change'), title: `细分「${node.title}」`,
    reason: '演示建议：补充更小的学习单元；原目标路线与已有学习证据保持独立。新增项尚未检索资料。',
    treeId: tree.id, parentId: nodeId, addedNodes,
    addedEdges: addedNodes.map((child) => ({ id: `${nodeId}-composition-${child.id}`, source: nodeId, target: child.id, kind: 'composition' })),
  };
  return { ...state, pendingChange: change };
}

export function acceptChange(state: SkillState): SkillState {
  const change = state.pendingChange;
  const tree = state.trees.find((item) => item.id === change?.treeId);
  if (!change || !tree) return state;
  const history: GraphHistory = {
    id: change.id, title: change.title, kind: 'expansion', beforeTrees: [cloneTree(tree)],
    addedNodeIds: change.addedNodes.map((node) => node.id), beforeGoalTreeIds: {},
    activeTreeId: state.activeTreeId, activeGoalId: state.activeGoalId,
  };
  return {
    ...state,
    nodes: { ...state.nodes, ...Object.fromEntries(change.addedNodes.map((node) => [node.id, state.nodes[node.id] ?? node])) },
    edges: [...state.edges, ...change.addedEdges.filter((edge) => !state.edges.some((existing) => existing.id === edge.id))],
    trees: state.trees.map((item) => item.id === tree.id ? { ...item, nodeIds: unique([...item.nodeIds, ...history.addedNodeIds]) } : item),
    abilities: {
      ...state.abilities,
      ...Object.fromEntries(change.addedNodes.map((node) => [node.abilityId, state.abilities[node.abilityId] ?? blankAbility()])),
    },
    history: [...state.history, history], pendingChange: null,
  };
}

export function rejectChange(state: SkillState): SkillState {
  return state.pendingChange ? { ...state, pendingChange: null } : state;
}

export function mergeDomainTrees(state: SkillState, sourceTreeId: string, targetTreeId: string): SkillState {
  const source = state.trees.find((tree) => tree.id === sourceTreeId);
  const target = state.trees.find((tree) => tree.id === targetTreeId);
  if (!source || !target || source.id === target.id || source.domainId !== target.domainId) return state;
  const history: GraphHistory = {
    id: createId('merge'), title: `合并「${source.title}」与「${target.title}」`, kind: 'merge',
    beforeTrees: [cloneTree(source), cloneTree(target)],
    addedNodeIds: source.nodeIds.filter((id) => !target.nodeIds.includes(id)),
    beforeGoalTreeIds: Object.fromEntries(state.goals.filter((goal) => goal.treeId === source.id).map((goal) => [goal.id, goal.treeId])),
    activeTreeId: state.activeTreeId, activeGoalId: state.activeGoalId,
  };
  return {
    ...state,
    trees: state.trees.filter((tree) => tree.id !== source.id).map((tree) => tree.id === target.id ? {
      ...tree, nodeIds: unique([...tree.nodeIds, ...source.nodeIds]), goalIds: unique([...tree.goalIds, ...source.goalIds]),
    } : tree),
    goals: state.goals.map((goal) => goal.treeId === source.id ? { ...goal, treeId: target.id } : goal),
    activeTreeId: target.id,
    activeGoalId: target.goalIds.includes(state.activeGoalId) || source.goalIds.includes(state.activeGoalId) ? state.activeGoalId : target.goalIds[0],
    pendingChange: null,
    history: [...state.history, history],
  };
}

/** Restore memberships, not learner records. Historical node identities remain addressable. */
export function undoGraphChange(state: SkillState): SkillState {
  const last = state.history.at(-1);
  if (!last) return state;
  const goals = state.goals.map((goal) => last.beforeGoalTreeIds[goal.id]
    ? { ...goal, treeId: last.beforeGoalTreeIds[goal.id] }
    : goal);
  let trees = state.trees.map(cloneTree);
  for (const before of last.beforeTrees) {
    const current = trees.find((tree) => tree.id === before.id);
    const restored = current ? {
      ...before,
      nodeIds: unique([...before.nodeIds, ...current.nodeIds.filter((id) => !last.addedNodeIds.includes(id))]),
      goalIds: unique([...before.goalIds, ...current.goalIds.filter((id) => !Object.hasOwn(last.beforeGoalTreeIds, id))]),
    } : cloneTree(before);
    trees = current ? trees.map((tree) => tree.id === before.id ? restored : tree) : [...trees, restored];
  }
  // A goal created after a merge is a separate user decision. Keep the nodes
  // its route needs in that tree rather than silently invalidating its plan.
  trees = trees.map((tree) => ({
    ...tree,
    nodeIds: unique([...tree.nodeIds, ...goals.filter((goal) => goal.treeId === tree.id).flatMap((goal) => goal.routeNodeIds)]),
  }));
  return {
    ...state,
    trees,
    goals,
    activeTreeId: last.activeTreeId,
    activeGoalId: state.goals.some((goal) => goal.id === last.activeGoalId) ? last.activeGoalId : state.activeGoalId,
    pendingChange: null,
    history: state.history.slice(0, -1),
  };
}

/** Copy an existing demo route; no claim of automatic optimal planning. */
export function createPracticeGoal(state: SkillState, nodeId: string): SkillState {
  const node = state.nodes[nodeId];
  const tree = state.trees.find((item) => item.id === state.activeTreeId && item.nodeIds.includes(nodeId))
    ?? state.trees.find((item) => item.nodeIds.includes(nodeId));
  if (!node || node.kind !== 'application' || !tree) return state;
  const baseGoal = state.goals.find((goal) => goal.id === state.activeGoalId && goal.treeId === tree.id)
    ?? state.goals.find((goal) => goal.treeId === tree.id);
  const goal: Goal = {
    id: createId('practice'), title: `实践：${node.title}`, domainId: tree.domainId, treeId: tree.id,
    boundary: `完成「${node.title}」的可运行作品。演示路线复用已有目标连接；具体范围、待补技能与资料尚需确认。`,
    routeNodeIds: unique([...(baseGoal?.routeNodeIds ?? []).filter((id) => state.nodes[id]?.kind !== 'application'), nodeId]),
    mode: 'practice', demo: true,
  };
  return {
    ...state, goals: [...state.goals, goal],
    trees: state.trees.map((item) => item.id === tree.id ? { ...item, goalIds: [...item.goalIds, goal.id] } : item),
    activeTreeId: tree.id, activeGoalId: goal.id, pendingChange: null,
  };
}

type StoragePort = Pick<Storage, 'getItem' | 'setItem'>;
const isObject = (value: unknown): value is Record<string, unknown> => typeof value === 'object' && value !== null && !Array.isArray(value);
const isString = (value: unknown): value is string => typeof value === 'string';
const isStrings = (value: unknown): value is string[] => Array.isArray(value) && value.every(isString);
const isLearning = (value: unknown): value is LearningState => ['not-started', 'learning', 'learned'].includes(value as string);
const isResource = (value: unknown): boolean => isObject(value)
  && ['id', 'title', 'url', 'platform', 'qualityBasis', 'prerequisites'].every((key) => isString(value[key]))
  && /^https:\/\//.test(value.url as string)
  && ['documentation', 'code', 'video'].includes(value.type as string)
  && ['入门', '进阶'].includes(value.difficulty as string) && value.reviewed === false;
const isNode = (value: unknown): value is SkillNode => isObject(value)
  && ['id', 'title', 'subtitle', 'description', 'domainId', 'abilityId', 'estimatedTime'].every((key) => isString(value[key]))
  && ['topic', 'module', 'knowledge', 'application'].includes(value.kind as string)
  && typeof value.x === 'number' && Number.isFinite(value.x) && typeof value.y === 'number' && Number.isFinite(value.y)
  && (value.parentId === undefined || isString(value.parentId)) && Array.isArray(value.resources) && value.resources.every(isResource);
const isEdge = (value: unknown): value is SkillEdge => isObject(value)
  && ['id', 'source', 'target'].every((key) => isString(value[key]))
  && ['prerequisite', 'composition', 'application'].includes(value.kind as string);
const isTree = (value: unknown): value is DomainTree => isObject(value)
  && ['id', 'title', 'domainId'].every((key) => isString(value[key])) && isStrings(value.nodeIds) && isStrings(value.goalIds);

/** Validate persisted frontend records before trusting them; storage errors never break the UI. */
export function isValidState(value: unknown): value is SkillState {
  if (!isObject(value) || value.version !== 1 || !isObject(value.nodes) || !isObject(value.abilities)
    || !Array.isArray(value.edges) || !value.edges.every(isEdge) || !Array.isArray(value.trees) || !value.trees.every(isTree)
    || !Array.isArray(value.goals) || !Array.isArray(value.history) || !isString(value.activeTreeId) || !isString(value.activeGoalId)) return false;
  const nodes = value.nodes;
  if (!Object.entries(nodes).every(([id, node]) => isNode(node) && node.id === id)) return false;
  if (!value.edges.every((edge) => Boolean(nodes[edge.source] && nodes[edge.target]))) return false;
  const trees = value.trees as DomainTree[];
  if (new Set(trees.map((tree) => tree.id)).size !== trees.length || !trees.some((tree) => tree.id === value.activeTreeId)) return false;
  if (!value.goals.every((goal) => isObject(goal) && ['id', 'title', 'domainId', 'treeId', 'boundary'].every((key) => isString(goal[key]))
    && goal.demo === true && ['learning', 'practice'].includes(goal.mode as string) && isStrings(goal.routeNodeIds)
    && goal.routeNodeIds.every((id) => Boolean(nodes[id]))
    && trees.some((tree) => tree.id === goal.treeId && tree.domainId === goal.domainId && tree.goalIds.includes(goal.id as string)
      && (goal.routeNodeIds as string[]).every((id) => tree.nodeIds.includes(id))))) return false;
  const goals = value.goals as unknown as Goal[];
  if (new Set(goals.map((goal) => goal.id)).size !== goals.length
    || !goals.some((goal) => goal.id === value.activeGoalId && goal.treeId === value.activeTreeId)
    || !trees.every((tree) => tree.nodeIds.every((id) => Boolean(nodes[id])) && tree.goalIds.every((id) => goals.some((goal) => goal.id === id && goal.treeId === tree.id)))) return false;
  const abilities = value.abilities;
  if (!Object.values(nodes).every((node) => isNode(node) && isObject(abilities[node.abilityId]))) return false;
  if (!Object.values(abilities).every((ability) => isObject(ability) && isLearning(ability.learning)
    && Array.isArray(ability.events) && ability.events.every((event) => isObject(event)
      && ['id', 'nodeId', 'goalId', 'scope', 'timestamp'].every((key) => isString(event[key])) && isLearning(event.learning))
    && Array.isArray(ability.assessments) && ability.assessments.every((assessment) => isObject(assessment)
      && ['id', 'nodeId', 'goalId', 'answer', 'feedback', 'scope', 'timestamp'].every((key) => isString(assessment[key]))
      && typeof assessment.passed === 'boolean' && assessment.source === 'demo-self-check'))) return false;
  if (!value.history.every((entry) => isObject(entry)
    && ['id', 'title', 'activeTreeId', 'activeGoalId'].every((key) => isString(entry[key]))
    && ['expansion', 'merge'].includes(entry.kind as string) && Array.isArray(entry.beforeTrees) && entry.beforeTrees.every(isTree)
    && isStrings(entry.addedNodeIds) && isObject(entry.beforeGoalTreeIds) && Object.values(entry.beforeGoalTreeIds).every(isString))) return false;
  const pending = value.pendingChange;
  if (pending === null) return true;
  if (!isObject(pending) || !['id', 'title', 'reason', 'treeId', 'parentId'].every((key) => isString(pending[key]))
    || !Array.isArray(pending.addedNodes) || !pending.addedNodes.every(isNode)
    || !Array.isArray(pending.addedEdges) || !pending.addedEdges.every(isEdge)) return false;
  const pendingTree = trees.find((tree) => tree.id === pending.treeId);
  if (!pendingTree?.nodeIds.includes(pending.parentId as string)) return false;
  const addedNodes = pending.addedNodes as SkillNode[];
  if (new Set(addedNodes.map((node) => node.id)).size !== addedNodes.length
    || !addedNodes.every((node) => node.domainId === pendingTree.domainId && !pendingTree.nodeIds.includes(node.id)
      && (!nodes[node.id] || (nodes[node.id] as SkillNode).abilityId === node.abilityId))) return false;
  const availableIds = new Set([...pendingTree.nodeIds, ...addedNodes.map((node) => node.id)]);
  return (pending.addedEdges as SkillEdge[]).every((edge) => availableIds.has(edge.source) && availableIds.has(edge.target));
}

function browserStorage(): StoragePort | undefined {
  try { return typeof globalThis.localStorage === 'undefined' ? undefined : globalThis.localStorage; }
  catch { return undefined; }
}

export function readStoredState(storage: StoragePort | undefined = browserStorage()): SkillState {
  try {
    const raw = storage?.getItem(STORAGE_KEY);
    if (raw) {
      const parsed: unknown = JSON.parse(raw);
      if (isValidState(parsed)) return parsed;
    }
  } catch { /* Private mode, corrupt data or blocked localStorage: use intact demo state. */ }
  return createInitialState();
}

export function writeStoredState(state: SkillState, storage: StoragePort | undefined = browserStorage()): boolean {
  try {
    if (!storage || !isValidState(state)) return false;
    storage.setItem(STORAGE_KEY, JSON.stringify(state));
    return true;
  } catch { return false; }
}
