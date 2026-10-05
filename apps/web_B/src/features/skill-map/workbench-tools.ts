import type { SkillEdge, SkillNode, SkillState } from './skill-model';

/** A display-only hierarchy: optional application edges never make a node mandatory. */
export function layoutSkillHierarchy(nodes: SkillNode[], edges: SkillEdge[]): SkillNode[] {
  const ids = [...new Set(nodes.map((node) => node.id))];
  const visible = new Set(ids);
  const outgoing = new Map(ids.map((id) => [id, new Set<string>()]));
  const indegree = new Map(ids.map((id) => [id, 0]));
  const level = new Map(ids.map((id) => [id, 0]));
  for (const edge of edges) {
    if (edge.kind === 'application' || edge.source === edge.target
      || !visible.has(edge.source) || !visible.has(edge.target)) continue;
    const targets = outgoing.get(edge.source)!;
    if (targets.has(edge.target)) continue;
    targets.add(edge.target);
    indegree.set(edge.target, indegree.get(edge.target)! + 1);
  }
  const queue = ids.filter((id) => indegree.get(id) === 0);
  const visited = new Set<string>();
  let cursor = 0;
  while (visited.size < ids.length) {
    // Cycles cannot satisfy every ordering; break one deterministically for display only.
    if (cursor >= queue.length) queue.push(ids.find((id) => !visited.has(id))!);
    const id = queue[cursor++];
    if (visited.has(id)) continue;
    visited.add(id);
    for (const target of outgoing.get(id)!) {
      if (visited.has(target)) continue;
      level.set(target, Math.max(level.get(target)!, level.get(id)! + 1));
      indegree.set(target, indegree.get(target)! - 1);
      if (indegree.get(target) === 0) queue.push(target);
    }
  }
  const layers = new Map<number, string[]>();
  for (const id of ids) {
    const depth = level.get(id)!;
    layers.set(depth, [...(layers.get(depth) ?? []), id]);
  }
  const maxLevel = Math.max(0, ...level.values());
  const verticalSpacing = maxLevel ? Math.min(145, 560 / maxLevel) : 0;
  const coordinates = new Map<string, { x: number; y: number }>();
  for (const [depth, layer] of layers) {
    const horizontalSpacing = layer.length > 1 ? Math.min(200, 860 / (layer.length - 1)) : 0;
    layer.forEach((id, index) => coordinates.set(id, {
      x: (index - (layer.length - 1) / 2) * horizontalSpacing,
      y: (depth - maxLevel / 2) * verticalSpacing,
    }));
  }
  return nodes.map((node) => ({ ...node, ...coordinates.get(node.id)! }));
}

export interface TimelineEntry {
  id: string;
  title: string;
  description: string;
  timestamp: string | null;
  nodeId: string | null;
  kind: 'learning' | 'assessment' | 'graph';
  order: number;
}

const learningLabels = {
  'not-started': '尚未学习',
  learning: '学习中',
  learned: '已自行标记',
};

/** Dated evidence is newest first; undated graph changes use their stored version order. */
export function getTimeline(state: SkillState): TimelineEntry[] {
  const entries: TimelineEntry[] = [];
  for (const ability of Object.values(state.abilities)) {
    for (const event of ability.events) {
      entries.push({
        id: `learning:${event.id}`,
        title: state.nodes[event.nodeId]?.title ?? event.scope,
        description: `学习自述：${learningLabels[event.learning]}；范围：${event.scope}。自行标记不等同于检查通过。`,
        timestamp: event.timestamp,
        nodeId: event.nodeId,
        kind: 'learning',
        order: entries.length,
      });
    }
    for (const assessment of ability.assessments) {
      entries.push({
        id: `assessment:${assessment.id}`,
        title: state.nodes[assessment.nodeId]?.title ?? assessment.scope,
        description: `演示自查；范围：${assessment.scope}。回答：${assessment.answer}。反馈：${assessment.feedback}。仅保留本次范围的记录，不代表整个技能已经验证。`,
        timestamp: assessment.timestamp,
        nodeId: assessment.nodeId,
        kind: 'assessment',
        order: entries.length,
      });
    }
  }
  state.history.forEach((change, index) => {
    entries.push({
      id: `graph:${change.id}`,
      title: change.title,
      description: `${change.kind === 'merge' ? '同领域地图合并' : '局部技能细分'}；结构变更 ${index + 1}，涉及 ${change.addedNodeIds.length} 个节点。未记录发生时间，学习记录与图结构分别保留。`,
      timestamp: null,
      nodeId: change.kind === 'expansion'
        ? state.nodes[change.addedNodeIds[0]]?.parentId ?? null
        : null,
      kind: 'graph',
      order: index + 1,
    });
  });
  return entries.sort((a, b) => {
    if (a.kind === 'graph' && b.kind === 'graph') return b.order - a.order;
    if (a.kind === 'graph') return 1;
    if (b.kind === 'graph') return -1;
    const aTime = Date.parse(a.timestamp ?? '');
    const bTime = Date.parse(b.timestamp ?? '');
    if (Number.isFinite(aTime) && Number.isFinite(bTime) && aTime !== bTime) return bTime - aTime;
    return b.order - a.order;
  });
}

const markdownText = (value: string): string => value.replace(/\r?\n/g, ' ').replace(/[\\`*_{}\[\]<>|]/g, '\\$&');

/** Human-readable export of the current local goal, with evidence limits kept explicit. */
export function createMarkdownReport(state: SkillState): string {
  const goal = state.goals.find((item) => item.id === state.activeGoalId);
  if (!goal) return '# SkillsMap 学习报告\n\n当前没有可导出的目标。\n\n本地交互演示，不构成真实算法规划或正式能力评价。\n';
  const tree = state.trees.find((item) => item.id === goal.treeId);
  const nodeIds = new Set(tree?.nodeIds ?? goal.routeNodeIds);
  const nodeTitle = (id: string) => markdownText(state.nodes[id]?.title ?? id);
  const lines = [
    '# SkillsMap 学习报告',
    '',
    '> 本地交互演示：目标骨架、学习路线与自查反馈为演示内容，未接入真实 AI 规划与正式能力评价。自行标记与自查记录分别保存；局部证据不代表整个主题掌握。',
    '',
    '## 当前目标',
    '',
    `- 目标：${markdownText(goal.title)}`,
    `- 领域：${markdownText(goal.domainId)}`,
    `- 学习边界：${markdownText(goal.boundary)}`,
    `- 模式：${goal.mode === 'practice' ? '实践目标' : '学习目标'}`,
    '',
    '## 演示学习路线',
    '',
  ];
  if (!goal.routeNodeIds.length) lines.push('尚未定义路线。');
  goal.routeNodeIds.forEach((id, index) => {
    const node = state.nodes[id];
    const learning = node ? state.abilities[node.abilityId]?.learning ?? 'not-started' : 'not-started';
    lines.push(`${index + 1}. ${nodeTitle(id)} — ${learningLabels[learning]}${node?.kind === 'application' ? '（可选发展/应用，不自动作为必修）' : ''}`);
  });
  lines.push('', '## 三类知识关系', '');
  const relations = [
    ['prerequisite', '先修基础'],
    ['composition', '内部组成'],
    ['application', '发展与应用（可选方向）'],
  ] as const;
  for (const [kind, label] of relations) {
    lines.push(`### ${label}`, '');
    const edges = state.edges.filter((edge) => edge.kind === kind && nodeIds.has(edge.source) && nodeIds.has(edge.target));
    if (!edges.length) lines.push('当前未定义。');
    for (const edge of edges) lines.push(`- ${nodeTitle(edge.source)} → ${nodeTitle(edge.target)}`);
    lines.push('');
  }
  lines.push('## 自行标记与演示自查范围', '');
  const records = getTimeline(state).filter((entry) => entry.kind !== 'graph' && entry.nodeId !== null
    && (nodeIds.has(entry.nodeId)
      || Object.values(state.abilities).some((ability) => [...ability.events, ...ability.assessments]
        .some((event) => `${'learning' in event ? 'learning' : 'assessment'}:${event.id}` === entry.id && event.goalId === goal.id))));
  if (!records.length) lines.push('当前目标尚无新增自述或自查事件；示例初始状态不作为真实学习证据。');
  for (const record of records) {
    lines.push(`- ${markdownText(record.title)} · ${record.timestamp ? markdownText(record.timestamp) : '未记录时间'}`);
    lines.push(`  ${markdownText(record.description)}`);
  }
  lines.push('', '图结构修改与学习证据独立维护；撤回结构不会清空已经保存的自述与自查。', '');
  return lines.join('\n');
}

function uniqueSuffix(): string {
  try {
    if (typeof globalThis.crypto?.randomUUID === 'function') return globalThis.crypto.randomUUID();
  } catch { /* An unavailable browser crypto provider must not block a local draft. */ }
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}

/** Draft one user-authored composition node; acceptance remains an explicit separate action. */
export function proposeManualAddition(state: SkillState, parentId: string, title: string): SkillState {
  const cleanTitle = title.trim();
  const parent = state.nodes[parentId];
  const tree = state.trees.find((item) => item.id === state.activeTreeId);
  if (state.pendingChange || !parent || !tree?.nodeIds.includes(parentId)
    || !cleanTitle || cleanTitle.length > 120) return state;
  let suffix = uniqueSuffix();
  let attempt = 0;
  while (state.nodes[`manual-node-${suffix}`] || state.abilities[`manual-ability-${suffix}`]
    || state.history.some((change) => change.id === `manual-change-${suffix}`)) {
    suffix = `${uniqueSuffix()}-${++attempt}`;
  }
  const node: SkillNode = {
    id: `manual-node-${suffix}`,
    abilityId: `manual-ability-${suffix}`,
    title: cleanTitle,
    subtitle: '手动补充 · 待确认',
    description: `用户提出的「${parent.title}」局部组成项。内容与来源尚待核验；不自动继承父技能的学习状态。`,
    domainId: parent.domainId,
    kind: 'knowledge',
    parentId,
    x: parent.x + 140,
    y: parent.y - 100,
    estimatedTime: '待确定',
    resources: [],
  };
  return {
    ...state,
    pendingChange: {
      id: `manual-change-${suffix}`,
      title: `手动补充「${cleanTitle}」`,
      reason: '用户手动提出的局部补充，尚无外部来源核验。接受后才加入地图，已有能力记录与目标保持不变。',
      treeId: tree.id,
      parentId,
      addedNodes: [node],
      addedEdges: [{ id: `manual-edge-${suffix}`, source: parentId, target: node.id, kind: 'composition' }],
    },
  };
}
