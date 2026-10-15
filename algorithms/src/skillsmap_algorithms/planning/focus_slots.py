"""Deterministic focus-slot simulation over real dependencies, never mastery.

One slot is a user-chosen study allocation, not a completion-time prediction.
Only authenticated current independent evidence can remove a prerequisite.
"""
from collections import defaultdict


DEFAULT_CONSTRAINTS = dict(daily_minutes=60, days=7, focus_minutes=20)


def route(graph, verified, constraints, preferred=()):
    nodes = {n['node_id']: n for n in (graph or {}).get('nodes', [])}
    edges = (graph or {}).get('edges', [])
    verified = set(verified) & nodes.keys()
    dependencies = defaultdict(set)
    choices = defaultdict(list)
    children = defaultdict(set)
    dangling = set()
    for edge in edges:
        if edge['requirement'] != 'required' or edge['relation'] == 'application':
            continue
        source, target = edge['source_id'], edge['target_id']
        dependent, prior = (source, target) if edge['relation'] == 'composition' else (target, source)
        if dependent not in nodes or prior not in nodes:
            dangling.add(dependent)
            continue
        if edge['relation'] == 'composition':
            children[source].add(target)
        group = edge.get('prerequisite_group')
        if group and group['rule'] == 'any':
            choices[(dependent, group['group_id'])].append(prior)
        else:
            dependencies[dependent].add(prior)
    # Pick the least structurally costly alternative, with proven alternatives
    # first. Other alternatives remain optional rather than all becoming required.
    any_by_node = defaultdict(list)
    for (dependent,_),candidates in choices.items():any_by_node[dependent].append(candidates)
    costs = {id: 0 if id in verified else float('inf') for id in nodes}
    for _ in range(len(nodes)):
        updated = {id: 0 if id in verified else float('inf') if id in dangling else
            1 + sum(costs[x] for x in dependencies[id]) + sum(min(costs[x] for x in group) for group in any_by_node[id])
            for id in nodes}
        if updated == costs:break
        costs = updated
    for (dependent, _), candidates in sorted(choices.items()):
        selected = min(candidates, key=lambda id: (id not in verified, costs[id], id))
        dependencies[dependent].add(selected)
    roots = [id for id, node in nodes.items() if node['kind'] == 'goal']
    # The owned graph can contain several goal branches after a structural merge.
    # Only top-level goal containers are destinations, not every imported goal.
    contained = {e['target_id'] for e in edges if e['relation'] == 'composition'}
    destinations = [id for id in roots if id not in contained] or roots[:1]
    required = set()
    pending = list(destinations)
    while pending:
        id = pending.pop()
        if id in required:continue
        required.add(id)
        if id not in verified:pending.extend(dependencies[id])
    # A seed-only map still gives one real starting node, never invented lessons.
    containers = {id for id in nodes if children[id]}
    candidates = set(nodes) - verified
    completed = set(verified)
    ordered = []
    priority = {id: i for i, id in enumerate(preferred)}
    while candidates:
        ready = [id for id in candidates if id not in dangling and dependencies[id] <= completed]
        if not ready:break
        ready.sort(key=lambda id: (id not in required, priority.get(id, 10000),
            nodes[id]['kind'] == 'application', nodes[id]['kind'] != 'foundation', id))
        id = ready[0]
        candidates.remove(id);completed.add(id)
        if id not in containers or id in verified:ordered.append(id)
    # Verified nodes are allowed as readiness roots even with historical graph
    # prerequisites; their evidence was already checked against the current scope.
    ordered = list(dict.fromkeys([*sorted(verified), *ordered]))
    capacity_per_day = max(1, constraints['daily_minutes'] // min(constraints['daily_minutes'], constraints['focus_minutes']))
    capacity = capacity_per_day * constraints['days']
    slot = 0
    steps = []
    for id in ordered + sorted(candidates):
        if id in containers and id not in candidates and id not in verified:continue
        blocked = id in candidates and id not in verified
        role = 'reuse' if id in verified else 'blocked' if blocked else 'scheduled' if slot < capacity else 'deferred'
        day = slot // capacity_per_day + 1 if role == 'scheduled' else None
        if role == 'scheduled':slot += 1
        prerequisites = sorted(dependencies[id])
        reason = ('已有当前有效的独立依据' if role == 'reuse' else
            '先修关系需要整理' if blocked else
            '先完成：' + '、'.join(nodes[p]['title'] for p in prerequisites[:3]) if prerequisites else
            '目标所需内容' if id in required else '可选拓展')
        steps.append(dict(node_id=id, title=nodes[id]['title'], required=id in required,
            role=role, day=day, prerequisites=prerequisites, reason=reason))
    return dict(steps=steps, capacity=capacity, scheduled_count=sum(x['role']=='scheduled' for x in steps),
        deferred_required_count=sum(x['required'] and x['role'] in ('deferred','blocked') for x in steps),
        reused_count=len(verified), blocked_count=sum(x['role']=='blocked' for x in steps),
        allocated_minutes=sum(x['role']=='scheduled' for x in steps)*min(constraints['daily_minutes'],constraints['focus_minutes']),
        method='dependency-focus-slots-v1')
