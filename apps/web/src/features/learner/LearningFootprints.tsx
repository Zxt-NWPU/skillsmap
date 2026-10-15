import { lazy, Suspense } from "react";
import { Footprints, X } from "lucide-react";
import type { LearningFootprintMap, LearningFootprintNode, LearningFootprintRecord } from "../../../../../packages/contracts/api/contracts";
import { footprintKinds, type FootprintFilter } from "./footprint-model";
import Modal from "../../shared/components/Modal";
import "./learning-footprints.css";
const MarkdownAnswer=lazy(()=>import("../tutor/MarkdownAnswer"));
export function FootprintLayer(p:{nodes:LearningFootprintNode[];loading:boolean;error:string;filter:FootprintFilter;
  onFilter:(filter:FootprintFilter)=>void;onRefresh:()=>void;onClose:()=>void}){
  const touched=p.nodes.filter(n=>n.total_count>0).length;
  return <aside className="footprint-layer" aria-label="学习足迹图层">
    <header><Footprints size={17}/><strong>学习足迹</strong><button aria-label="关闭学习足迹" onClick={p.onClose}><X size={16}/></button></header>
    {p.loading?<p role="status">正在读取…</p>:p.error?<p role="alert">{p.error} <button onClick={p.onRefresh}>重试</button></p>:
      <p className="footprint-total">{touched} 个知识点 · {p.nodes.reduce((n,item)=>n+item.total_count,0)} 条记录</p>}
    <div className="footprint-filters" aria-label="筛选学习足迹">{([['all','全部'],['self_report','自述'],['exercise','练习'],['project','作品'],['needs_recheck','待更新']] as const).map(([id,title])=>
      <button key={id} aria-pressed={p.filter===id} onClick={()=>p.onFilter(id)}>{title}</button>)}</div>
  </aside>;
}
const when=(value:string)=>new Date(value).toLocaleString('zh-CN');
function Answers({record}:{record:LearningFootprintRecord}){
  const q=record.practice;
  if(!q)return null;
  if(!q.items?.length || !q.responses)return <pre className="footprint-answer">{q.answer}</pre>;
  return <>{q.items.map(item=>{
    const response=q.responses?.find(r=>r.item_id===item.item_id);
    const text=(value:unknown)=>item.options?.find(o=>o.option_id===value)?.text ??
      (typeof value==='boolean'?(value?'是':'否'):typeof value==='string'?value:'未作答');
    const answer=Array.isArray(response?.answer)?response.answer.map(text).join('、'):text(response?.answer);
    return <section key={item.item_id}><strong>{item.prompt}</strong><pre className="footprint-answer">{answer}</pre></section>;
  })}</>;
}
export function FootprintRecord(p:{record:LearningFootprintRecord}){
  const r=p.record,q=r.practice;
  return <article className="footprint-record" data-kind={r.kind} data-state={r.status}>
    <header><strong>{footprintKinds[r.kind]}</strong><time dateTime={r.created_at}>{when(r.created_at)}</time>
      {r.status!=="current" && <span>{r.status==='replaced'?'历史版本':r.status==='partial'?'部分范围':'待更新'}</span>}</header>
    {r.event && <blockquote>{r.event.note}</blockquote>}
    {q && <><details><summary>题目与作答</summary><Suspense fallback={<p>{q.question}</p>}><MarkdownAnswer text={q.question}/></Suspense>
      <Answers record={r}/></details>
      <Suspense fallback={<p>{q.feedback}</p>}><MarkdownAnswer text={q.feedback??""}/></Suspense>
      {q.independence==="assisted" && <small>用过提示</small>}
      {q.item_feedback?.map(item=><section key={item.item_id} className="footprint-part"><Suspense fallback={<p>{item.feedback}</p>}><MarkdownAnswer text={item.feedback}/></Suspense></section>)}
      </>}
  </article>;
}
export function FootprintHistory(p:{title:string;value:LearningFootprintMap|null;loading:boolean;error:string;
  onMore:()=>void;onRefresh:()=>void;onClose:()=>void}){
  return <Modal title={`学习足迹 · ${p.title}`} onClose={p.onClose} wide className="footprint-history">
    {p.loading && <p role="status">正在读取…</p>}
    {p.error && <p role="alert">{p.error} <button className="text-button" onClick={p.onRefresh}>重新读取</button></p>}
    {!p.loading && !p.error && p.value?.records.length===0 && <p>这里还没有学习记录</p>}
    {p.value?.records.map(r=><FootprintRecord key={r.record_id} record={r}/>)}
    {p.value?.next_cursor && <button className="text-button" disabled={p.loading} onClick={p.onMore}>查看更多</button>}
  </Modal>;
}
