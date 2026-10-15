import {useState} from "react";
import {ArrowRight,GitCompareArrows,Radar,X} from "lucide-react";
import type {BlindSpotMap,BlindSpotNode,KnowledgeBridge,KnowledgeBridgeMap} from "../../../../../packages/contracts/api/contracts";
import Modal from "../../shared/components/Modal";
import type {InsightMode} from "./useLearningInsights";
import "./learning-insights.css";

import {blindLabels,type BlindFilter} from "./insight-model";
export {blindLabels,type BlindFilter} from "./insight-model";
const bridgeLabels={candidate:"待探索",connected:"已建立映射",revoked:"映射已撤销",needs_recheck:"待重新核对"};

function BlindDetail(p:{node:BlindSpotNode;busy:boolean;onPractice:()=>void;onHistory:()=>void}){
  const n=p.node;
  return <section className="blind-detail"><header><span className={`insight-dot ${n.status}`}/><h3>{n.title}</h3><small>{blindLabels[n.status]}</small></header>
    <p>{n.reason}</p>
    {n.dimensions.map((d,i)=><details key={i}><summary>{d.label}</summary><p>{d.summary}</p>{d.quotes.map((q,i)=><blockquote key={i}>{q}</blockquote>)}</details>)}
    {n.weak_points.map(w=><div className="blind-weak" key={`${w.record_id}:${w.item_id}`}><p>{w.feedback}</p>{w.misconception&&<p><strong>容易混淆</strong> {w.misconception}</p>}{w.next_step&&<p><strong>下一步</strong> {w.next_step}</p>}</div>)}
    <footer><button className="primary" disabled={p.busy} onClick={p.onPractice}>{n.status==="needs_work"?"巩固这一处":n.status==="needs_recheck"?"重新练一题":"做个短诊断"}<ArrowRight size={14}/></button>
      {!!n.record_ids.length&&<button className="text-button" onClick={p.onHistory}>查看原始记录</button>}</footer></section>;
}

export default function LearningInsights(p:{mode:InsightMode;title:string;blind:BlindSpotMap|null;bridges:KnowledgeBridgeMap|null;
  busy:boolean;error:string;agentBusy:boolean;selectedId:string|null;onSelect:(id:string)=>void;onClose:()=>void;onRefresh:()=>void;
  onSource:(id:string)=>void;onMore:()=>void;onMap:()=>void;onPractice:(id:string)=>void;onHistory:(id:string)=>void;
  onExplore:(bridge:KnowledgeBridge)=>void;onNavigate:(goal:string,node:string)=>void}){
  const [filter,setFilter]=useState<BlindFilter>("all");
  const blind=p.blind,bridges=p.bridges;
  const filtered=blind?.nodes.filter(n=>filter==="all"||n.status===filter)??[];
  const selected=filtered.find(n=>n.node_id===p.selectedId)??filtered.find(n=>n.node_id===blind?.next_node_id)??filtered[0];
  return <Modal title={p.mode==="blind"?"能力盲区地图":"多目标知识桥"} wide onClose={p.onClose} className="learning-insights">
    {p.busy&&<p role="status">正在整理…</p>}{p.error&&<p role="alert">{p.error} <button className="text-button" onClick={p.onRefresh}>重新读取</button></p>}
    <div className="insight-heading"><span>{p.mode==="blind"?"找到值得练习的下一步":"把已有学习连接到新目标"}</span><h2>{p.title}</h2></div>
    {blind&&<><div className="blind-summary">{(["unknown","needs_work","needs_recheck","practiced"] as const).map(status=><button key={status} aria-pressed={filter===status} onClick={()=>setFilter(filter===status?"all":status)}><strong>{blind.counts[status]}</strong><span>{blindLabels[status]}</span></button>)}<button className="text-button" onClick={p.onMap}><Radar size={16}/>在地图中查看</button></div>
      <div className="blind-columns"><section className="blind-list" aria-label="待探索知识点">{blind.nodes.filter(n=>filter==="all"||n.status===filter).map(n=><button key={n.node_id} aria-pressed={selected?.node_id===n.node_id} onClick={()=>p.onSelect(n.node_id)}><span className={`insight-dot ${n.status}`}/><span><strong>{n.title}</strong><small>{blindLabels[n.status]}{n.required?" · 目标所需":""}</small></span><ArrowRight size={14}/></button>)}</section>
      {selected?<BlindDetail node={selected} busy={p.agentBusy||p.busy||!blind.graph_ready} onPractice={()=>p.onPractice(selected.node_id)} onHistory={()=>p.onHistory(selected.node_id)}/>:<p>地图准备好后，即可探索。</p>}</div></>}
    {bridges&&<><label className="bridge-source">从哪个目标寻找衔接<select aria-label="知识桥来源目标" value={bridges.source_goal_id??""} onChange={e=>p.onSource(e.target.value)} disabled={p.busy}>{!bridges.goals.length&&<option value="">还没有其他目标</option>}{bridges.goals.map(g=><option key={g.goal_id} value={g.goal_id}>{g.title}</option>)}</select></label>
      <div className="bridge-intro"><span>{bridges.total_count} 处可能的衔接</span><small>点击节点可查看对应目标</small></div>
      {!bridges.bridges.length&&<div className="insight-empty"><GitCompareArrows size={32}/><p>{bridges.goals.length?"暂未找到范围相近的知识点，可以切换目标看看。":"建立另一个目标后，可以在这里寻找共同知识。"}</p></div>}
      <div className="bridge-list">{bridges.bridges.map(b=><article key={b.bridge_id} className="knowledge-bridge" data-status={b.status}>
        <div className="bridge-pair"><button onClick={()=>p.onNavigate(b.source.goal_id,b.source.node_id)}><small>{b.source.goal_title}</small><strong>{b.source.title}</strong><span>{b.source_record_count} 条学习记录</span></button>
          <div className="bridge-link" aria-label={bridgeLabels[b.status]}><svg viewBox="0 0 120 70" aria-hidden="true"><path d="M0 35 C30 0 90 70 120 35"/><circle r="3"><animateMotion dur="3s" repeatCount="indefinite" path="M0 35 C30 0 90 70 120 35"/></circle></svg><span>{bridgeLabels[b.status]}</span></div>
          <button onClick={()=>p.onNavigate(b.target.goal_id,b.target.node_id)}><small>{b.target.goal_title}</small><strong>{b.target.title}</strong><span>{b.relation==="same_scope"?"范围相近":"部分内容相交"}</span></button></div>
        <div className="bridge-topics">{b.shared_topics.map(t=><span key={t}>{t}</span>)}{b.match_basis==="capability_id"&&<span>同一能力标识，范围待比较</span>}</div>
        <footer>{!b.available?<span>地图范围待更新</span>:b.differences.length?<span>{b.differences.join(" · ")}</span>:<span>可进一步比较学习范围</span>}<button className="text-button" disabled={p.agentBusy||p.busy||!b.available} onClick={()=>p.onExplore(b)}>看看怎么衔接 <ArrowRight size={14}/></button></footer>
      </article>)}</div>{bridges.next_cursor&&<button className="text-button" disabled={p.busy} onClick={p.onMore}>查看更多知识桥</button>}
    </>}
  </Modal>;
}

export function BlindSpotLayer(p:{value:BlindSpotMap;filter:BlindFilter;onFilter:(v:BlindFilter)=>void;onOpen:()=>void;onClose:()=>void}){
  return <aside className="blind-map-layer" aria-label="能力盲区图层"><header><Radar size={17}/><strong>能力盲区</strong><button aria-label="关闭能力盲区" onClick={p.onClose}><X size={16}/></button></header>
    <div className="blind-map-filters">{(["all","unknown","needs_work","needs_recheck","reported","practiced","verified"] as const).map(status=><button key={status} aria-pressed={p.filter===status} onClick={()=>p.onFilter(status)}>{status==="all"?"全部":blindLabels[status]}{status!=="all"?` ${p.value.counts[status]}`:""}</button>)}</div>
    <button className="text-button" onClick={p.onOpen}>查看诊断与练习 <ArrowRight size={14}/></button></aside>;
}
