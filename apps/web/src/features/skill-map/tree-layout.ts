import type { Skill, Link } from "./skill-graph";
/** Actual relation levels and parent order; no fixed slots. */
export function treeLayout(skills: Skill[], links: Link[] = []) {
  const ids = new Set(skills.map(n => n.id));
  const incoming = new Map<string,string[]>(), outgoing = new Map<string,string[]>();
  // Composition defines the outline. Mixing prerequisite/application directions
  // into this ranking can create display cycles even when each relation is valid.
  for (const edge of links.filter(edge => edge.relation === "composition")) {
    if (!ids.has(edge.source) || !ids.has(edge.target)) continue;
    incoming.set(edge.target,[...(incoming.get(edge.target) ?? []),edge.source]);
    outgoing.set(edge.source,[...(outgoing.get(edge.source) ?? []),edge.target]);
  }
  const remaining = new Map(skills.map(n => [n.id,incoming.get(n.id)?.length ?? 0]));
  const queue = skills.filter(n => !remaining.get(n.id)).map(n => n.id);
  const levels = new Map(skills.map(n => [n.id,0]));
  for (let i=0;i<queue.length;i++) for (const target of outgoing.get(queue[i]) ?? []) {
    levels.set(target,Math.max(levels.get(target) ?? 0,(levels.get(queue[i]) ?? 0)+1));
    remaining.set(target,(remaining.get(target) ?? 1)-1);
    if (!remaining.get(target)) queue.push(target);
  }
  const last=Math.max(0,...levels.values());
  for (const n of skills) {
    if (remaining.get(n.id)) levels.set(n.id,n.kind === "detail" ? 1 : 0);
    if (!incoming.has(n.id) && n.kind !== "goal") levels.set(n.id,n.kind === "application" ? last+1 : n.kind === "foundation" ? -1 : 1);
  }
  const rows = new Map<number,string[]>();
  for (const n of skills) {const d=levels.get(n.id)!;rows.set(d,[...(rows.get(d) ?? []),n.id]);}
  const result: Record<string,{x:number;y:number}> = {};
  for (const [depth,row] of [...rows].sort(([a],[b])=>a-b)) {
    const center=(id:string)=>{const parents=(incoming.get(id) ?? []).map(p=>result[p]?.x).filter((x):x is number=>x !== undefined);return parents.length ? parents.reduce((a,b)=>a+b,0)/parents.length : 0;};
    row.sort((a,b)=>center(a)-center(b) || a.localeCompare(b));
    row.forEach((id,i)=>{result[id]={x:600+(i-(row.length-1)/2)*280,y:depth*230};});
  }
  return result;
}
