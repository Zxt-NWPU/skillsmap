"""Pure, no-model calculations; input probabilities are uncalibrated estimates."""
from collections import deque
from copy import deepcopy
import hashlib
import json
import math
import unicodedata

METHOD_VERSION = 'hypothesis-information-gain-v1'


def question_key(text):
    # Preserve operators and code punctuation: a-b, ab and a.b differ.
    normalized=unicodedata.normalize('NFKC',text).strip().rstrip('?!.。？！').casefold()
    return ''.join(c for c in normalized if not c.isspace())


def entropy(probabilities):
    return -sum(p*math.log2(p) for p in probabilities if p)


def information_gain(candidate):
    prior=[h['probability'] for h in candidate['hypotheses']]
    likelihoods=[outcome['likelihoods'] for outcome in candidate['outcomes']]
    if not 2<=len(prior)<=4 or not 2<=len(likelihoods)<=4:raise ValueError('Use 2..4 hypotheses and outcomes.')
    numbers=[*prior,*[p for row in likelihoods for p in row]]
    if any(isinstance(p,bool) or not isinstance(p,(int,float)) or not math.isfinite(p) or not 0<=p<=1 for p in numbers):
        raise ValueError('Probabilities must be finite values in [0,1].')
    if not math.isclose(sum(prior),1,abs_tol=1e-6):raise ValueError('Hypothesis probabilities must sum to 1.')
    if any(len(row)!=len(prior) for row in likelihoods):raise ValueError('Each outcome needs one likelihood per hypothesis.')
    if any(not math.isclose(sum(row[h] for row in likelihoods),1,abs_tol=1e-6) for h in range(len(prior))):
        raise ValueError('Outcome likelihoods for each hypothesis must sum to 1.')
    before=entropy(prior);after=0
    for row in likelihoods:
        mass=sum(p*l for p,l in zip(prior,row))
        if mass:after+=mass*entropy([p*l/mass for p,l in zip(prior,row)])
    return max(0,before-after)


def rank_questions(candidates,asked=()):
    seen={question_key(q) for q in asked};ids=set();ranked=[];excluded=[]
    for candidate in candidates:
        id=candidate['candidate_id'];key=question_key(candidate['question'])
        if id in ids:raise ValueError('Candidate IDs must be unique.')
        ids.add(id);gain=information_gain(candidate)
        weight=candidate['importance'];seconds=candidate['answer_seconds']
        if isinstance(weight,bool) or not isinstance(weight,(int,float)) or not math.isfinite(weight) or not 0<=weight<=1:
            raise ValueError('Importance must be finite in [0,1].')
        if isinstance(seconds,bool) or not isinstance(seconds,int) or not 10<=seconds<=600:
            raise ValueError('Answer seconds must be an integer in [10,600].')
        if key in seen:excluded.append(dict(candidate_id=id,reason='already_asked'));continue
        seen.add(key)
        if gain<=1e-9:excluded.append(dict(candidate_id=id,reason='no_expected_information'));continue
        score=gain*candidate['importance']/(1+candidate['answer_seconds']/60)
        ranked.append(dict(deepcopy(candidate),expected_information_gain=gain,selection_score=score))
    ranked.sort(key=lambda q:(-q['selection_score'],q['candidate_id']))
    return dict(method_version=METHOD_VERSION,estimate_status='uncalibrated',ranked=ranked,excluded=excluded)


def signature(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def inspect_impact(graph,seeds):
    """Structural candidates, not a claim of causal or mastery consequences.

    Composition descendants of the explicit anchors are included. Required
    prerequisite descendants are possible dependents (including alternative
    prerequisite groups); development/application branches are not auto-added.
    """
    nodes={n['node_id']:n for n in graph['nodes']};seeds=set(seeds)
    if not seeds or not seeds<=nodes.keys():raise ValueError('Use existing anchor node IDs.')
    composition={id:[] for id in nodes};required={id:[] for id in nodes}
    for edge in graph['edges']:
        if edge['relation']=='composition':composition[edge['source_id']].append(edge['target_id'])
        if edge['relation']=='prerequisite' and edge['requirement']=='required':required[edge['source_id']].append(edge['target_id'])
    def closure(start,adjacency):
        found=set(start);queue=deque(start)
        while queue:
            for target in adjacency[queue.popleft()]:
                if target not in found:found.add(target);queue.append(target)
        return found
    internal=closure(seeds,composition);allowed=closure(internal,required)
    protected=nodes.keys()-allowed
    preserved=dict(nodes=sorted([nodes[id] for id in protected],key=lambda n:n['node_id']),
        edges=sorted([e for e in graph['edges'] if e['source_id'] in protected and e['target_id'] in protected],key=lambda e:e['edge_id']))
    return dict(anchor_node_ids=sorted(seeds),allowed_node_ids=sorted(allowed),possible_dependents=sorted(allowed-internal),
        protected_node_count=len(protected),protected_signature=signature(preserved),before_signature=signature(graph),
        scope_kind='local' if protected else 'whole_graph',
        applications_not_selected=sorted({e['target_id'] for e in graph['edges'] if e['source_id'] in allowed and e['relation']=='application' and e['target_id'] not in allowed}))


def validate_local_change(before,after,scope):
    if scope['before_signature']!=signature(before):return ['stale_impact_scope']
    old={n['node_id']:n for n in before['nodes']};new={n['node_id']:n for n in after['nodes']}
    allowed=set(scope['allowed_node_ids']);protected=old.keys()-allowed
    problems=[]
    if any(new.get(id)!=old[id] for id in protected):problems.append('protected_node_changed')
    def outside(graph):
        return {e['edge_id']:e for e in graph['edges'] if e['source_id'] in protected and e['target_id'] in protected}
    if outside(before)!=outside(after):problems.append('protected_relation_changed')
    # New nodes must connect to the inspected area, not silently start another tree.
    adjacency={id:[] for id in new}
    for e in after['edges']:
        adjacency[e['source_id']].append(e['target_id']);adjacency[e['target_id']].append(e['source_id'])
    reachable=allowed & new.keys();queue=deque(reachable)
    added=new.keys()-old.keys()
    while queue:
        for id in adjacency[queue.popleft()]:
            if id in added and id not in reachable:reachable.add(id);queue.append(id)
    if not added<=reachable:problems.append('unattached_new_branch')
    return problems
