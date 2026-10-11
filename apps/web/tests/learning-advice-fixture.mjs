// Synthetic API response only; backend ledger/identity behavior is tested over
// actual HTTP/SQLite separately. Never call an algorithm or a model here.
export function learningAdviceFixture(goal,graph,events=[]) {
 const superseded=new Set(events.map(e=>e.supersedes_event_id).filter(Boolean));
 const nodes=graph?.nodes??[];
 const exact=(a,b)=>a&&b&&a.capability_id===b.capability_id&&a.depth===b.depth&&a.context===b.context&&JSON.stringify([...a.coverage].sort())===JSON.stringify([...b.coverage].sort());
 return {goal_id:goal.goal_id,goal_version:goal.goal_version,graph_version:goal.graph_version,history_cutoff:'2026-10-09T00:00:00Z',summary:'合成服务器建议，非真实学习收益结论',
   states:nodes.map(n=>{const refs=events.filter(e=>e.goal_id===goal.goal_id&&e.node_id===n.node_id&&e.kind==='self_report'&&!superseded.has(e.event_id)&&exact(e.scope,n.scope)).map(e=>e.event_id);return {node_id:n.node_id,status:refs.length?'self_reported':'unknown',event_refs:refs};}),
   actions:nodes.length?[{action_id:'synthetic-next',kind:'learn',node_id:nodes[0].node_id,reason:'合成服务器规划结果'}]:[],resources:[],unmapped_event_ids:[],warnings:['synthetic HTTP response']};
}
