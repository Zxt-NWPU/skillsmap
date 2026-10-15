import { useEffect, useState } from "react";
import { ArrowRight, Check, Clock3, Compass, Flag, Layers, Pause, Play, X } from "lucide-react";
import type { LearningStudio as Studio, StudyConstraints, StudyRoute } from "../../../../../packages/contracts/api/contracts";
import Modal from "../../shared/components/Modal";
import { FootprintRecord } from "./LearningFootprints";
import "./learning-studio.css";

export type StudioMode="sandbox"|"sprint";
export const routeRole={scheduled:"本次安排",deferred:"后续继续",reuse:"已有依据",blocked:"待整理"};
const same=(a:StudyConstraints,b:StudyConstraints)=>JSON.stringify(a)===JSON.stringify(b);
function RouteList(p:{route:StudyRoute;title:string;onFocus:(id:string)=>void}){
  const [expanded,setExpanded]=useState(false);
  const steps=p.route.steps,visible=expanded?steps:steps.slice(0,12);
  return <section className="studio-route"><h3>{p.title}</h3><ol>{visible.map((s,i)=><li key={s.node_id} data-role={s.role}>
    <span className="route-dot">{s.role==="reuse"?<Check size={12}/>:i+1}</span>
    <button onClick={()=>p.onFocus(s.node_id)}><strong>{s.title}</strong><small>{s.role==="scheduled"?`第 ${s.day} 天 · ${s.required?"目标所需":"可选"}`:routeRole[s.role]}</small></button>
    <span className="route-reason">{s.reason}</span>
  </li>)}</ol>{steps.length>12 && <button className="text-button" onClick={()=>setExpanded(x=>!x)}>{expanded?"收起":`展开全部 ${steps.length} 项`}</button>}</section>;
}

export default function LearningStudio(p:{mode:StudioMode;value:Studio|null;preview:Studio|null;busy:boolean;error:string;
  agentBusy:boolean;title:string;onMode:(mode:StudioMode)=>void;onClose:()=>void;onRefresh:()=>void;
  onSimulate:(c:StudyConstraints)=>Promise<unknown>;onSave:(op:"configure"|"pause"|"resume",c?:StudyConstraints)=>Promise<Studio|null>;
  onContinue:(v:Studio,action:"diagnose"|"learn"|"exercise"|"project"|"configure")=>void;
  onFocus:(id:string)=>void;onMap:(v:Studio)=>void;onHistory:(id:string)=>void}){
  const [constraints,setConstraints]=useState<StudyConstraints>({daily_minutes:30,days:14,focus_minutes:20});
  const [portfolio,setPortfolio]=useState(false),[copied,setCopied]=useState(false);
  const [copyError,setCopyError]=useState("");
  const v=p.value;
  useEffect(()=>{if(v)setConstraints(v.constraints);},[v?.sprint?.version,v?.goal_id]);
  const projected=p.preview && same(p.preview.constraints,constraints)?p.preview:null;
  const valid=Number.isInteger(constraints.days)&&constraints.days>=1&&constraints.days<=365 &&
    Number.isInteger(constraints.daily_minutes)&&constraints.daily_minutes>=5&&constraints.daily_minutes<=480 &&
    Number.isInteger(constraints.focus_minutes)&&constraints.focus_minutes>=5&&constraints.focus_minutes<=120;
  const configure=async()=>{const saved=await p.onSave("configure",constraints);if(saved)p.onContinue(saved,"configure");};
  const copy=async()=>{
    if(!v)return;
    const content=[p.title,`冲刺开始：${v.sprint?new Date(v.sprint.started_at).toLocaleDateString('zh-CN'):"尚未开始"}`,
      `已提交作品 ${v.project_count} 份 · 小练习 ${v.exercise_count} 次`,
      ...v.portfolio.map(r=>{
        const q=r.practice;
        const answer=q?.items && q.responses ? q.items.map(item=>`${item.prompt}\n${q.responses?.find(x=>x.item_id===item.item_id)?.answer ?? ""}`).join("\n\n") : q?.answer;
        return `${r.status==="current"?"":"[历史记录] "}${q?.question}\n作品：\n${answer}\nAI反馈：\n${q?.feedback}`;
      })].join("\n\n");
    try{await navigator.clipboard.writeText(content);setCopied(true);setCopyError("");}catch{setCopyError("暂时无法复制，可直接查看作品");}
  };
  return <Modal title={p.mode==="sandbox"?"学习路线沙盘":"目标冲刺"} wide onClose={p.onClose} className="learning-studio">
    <nav className="studio-tabs" aria-label="学习工作台"><button aria-pressed={p.mode==="sandbox"} onClick={()=>p.onMode("sandbox")}><Compass size={16}/>路线沙盘</button>
      <button aria-pressed={p.mode==="sprint"} onClick={()=>p.onMode("sprint")}><Flag size={16}/>目标冲刺</button></nav>
    <div className="studio-heading"><span className="studio-eyebrow">{p.mode==="sandbox"?"给学习换一种节奏":"从目标走到作品"}</span><h2>{p.title}</h2></div>
    {p.error && <p role="alert">{p.error} <button className="text-button" onClick={p.onRefresh}>重新读取</button></p>}
    {p.busy && <p className="studio-loading" role="status">正在整理…</p>}
    {v && !v.graph_ready && <p role="status">地图准备好后，即可开始。</p>}
    {v && <>
      {(p.mode==="sandbox" || !v.sprint) && <fieldset className="studio-constraints" disabled={p.busy}>
        <label>每天投入<div><input aria-label="每天学习分钟" type="number" min="5" max="480" value={constraints.daily_minutes} onChange={e=>setConstraints({...constraints,daily_minutes:Number(e.target.value),focus_minutes:Math.min(constraints.focus_minutes,Math.max(5,Number(e.target.value)))})}/><span>分钟</span></div></label>
        <label>本轮安排<div><input aria-label="冲刺天数" type="number" min="1" max="365" value={constraints.days} onChange={e=>setConstraints({...constraints,days:Number(e.target.value)})}/><span>天</span></div></label>
        <label>每次专注<div><input aria-label="每次专注分钟" type="number" min="5" max="120" value={constraints.focus_minutes} onChange={e=>setConstraints({...constraints,focus_minutes:Number(e.target.value)})}/><span>分钟</span></div></label>
      </fieldset>}
      {p.mode==="sandbox" ? <>
        <div className="studio-commands"><p>按专注时段分配，学习进度随练习调整。</p><button className="primary" disabled={!valid||p.busy||!v.graph_ready} onClick={()=>void p.onSimulate(constraints)}>预览新节奏 <ArrowRight size={15}/></button></div>
        <div className="studio-comparison"><RouteList route={v.route} title={`当前安排 · ${v.constraints.daily_minutes} 分钟 / 天`} onFocus={p.onFocus}/>
          {projected?<RouteList route={projected.route} title={`新节奏 · ${constraints.daily_minutes} 分钟 / 天`} onFocus={p.onFocus}/>:<section className="studio-preview-empty"><Layers size={28}/><p>调整时间，看看路线如何变化</p></section>}</div>
        {projected && <div className="studio-preview-summary"><strong>{projected.changes.length} 项安排变化</strong><span>本轮 {projected.route.scheduled_count} 项 · {projected.route.deferred_required_count} 项必学内容留待后续</span>
          <button className="text-button" onClick={()=>p.onMap(projected)}>在地图中查看</button></div>}
        <footer className="studio-footer"><button className="primary" disabled={!projected || p.busy || p.agentBusy || !valid} onClick={()=>void configure()}>按这个节奏继续 <ArrowRight size={15}/></button></footer>
      </> : !v.sprint ? <div className="studio-start"><ol className="studio-stages">{v.stages.map(s=><li key={s.id}><span>{s.title}</span></li>)}</ol><p>从当前基础出发，完成一个能展示的小作品。</p><button className="primary" disabled={!valid||p.busy||p.agentBusy||!v.graph_ready} onClick={()=>void configure()}>开始目标冲刺 <Play size={15}/></button></div> : <>
        <div className="studio-sprint-meta"><Clock3 size={15}/><span>每天 {v.constraints.daily_minutes} 分钟 · {v.constraints.days} 天</span><button className="text-button" disabled={p.busy||p.agentBusy} onClick={()=>void p.onSave(v.sprint!.status==="active"?"pause":"resume")}>{v.sprint.status==="active"?<><Pause size={13}/>暂停冲刺</>:<><Play size={13}/>继续冲刺</>}</button></div>
        <ol className="studio-stages">{v.stages.map((s,i)=><li key={s.id} data-done={s.done}><span className="stage-dot">{s.done?<Check size={15}/>:i+1}</span><span>{s.title}</span></li>)}</ol>
        <div className="studio-next"><span className="studio-eyebrow">{v.sprint.status==="paused"?"已暂停":"现在开始"}</span><h3>{v.route.steps.find(s=>s.node_id===v.next_node_id)?.title ?? p.title}</h3>
          <div className="studio-action-row">{([["diagnose","了解我的起点"],["learn","开始学习"],["exercise","练一小步"],["project","动手做作品"]] as const).map(([action,label])=><button key={action} disabled={p.agentBusy||p.busy||!v.graph_ready||v.sprint?.status!=="active"} onClick={()=>p.onContinue(v,action)}>{label}<ArrowRight size={14}/></button>)}</div></div>
        <div className="studio-results"><div><strong>{v.exercise_count}</strong><span>次小练习</span></div><div><strong>{v.project_count}</strong><span>份作品反馈</span></div><button className="text-button" onClick={()=>setPortfolio(x=>!x)}>{portfolio?"收起作品集":"查看作品集"} <ArrowRight size={15}/></button></div>
        {portfolio && <section className="studio-portfolio" aria-label="冲刺作品集"><header><h3>我的作品</h3><button className="text-button" disabled={!v.portfolio.length} onClick={()=>void copy()}>{copied?"已复制":"复制成果卡"}</button></header>{copyError && <p role="status">{copyError}</p>}
          {!v.portfolio.length && <p>完成第一份作品后，它会出现在这里。</p>}
          {v.portfolio.map(r=><div key={r.record_id}><h4>{v.route.steps.find(s=>s.node_id===r.node_id)?.title ?? "作品记录"}</h4><FootprintRecord record={r}/><button className="text-button" onClick={()=>p.onHistory(r.node_id)}>查看相关足迹</button></div>)}
          {v.portfolio_total>20 && <p>显示最近 20 条作品反馈，其余记录可在学习足迹中查看。</p>}
        </section>}
        <details className="studio-sprint-route"><summary>查看本轮路线</summary><RouteList route={v.route} title="学习顺序" onFocus={p.onFocus}/></details>
        <details className="studio-sprint-route"><summary>本轮路线变化</summary>
          <p>起始 {v.sprint.original_nodes.length} 项 · 当前 {v.route.steps.length} 项</p>
          <ul>{v.route.steps.filter(n=>!v.sprint!.original_nodes.some(old=>old.node_id===n.node_id)).map(n=><li key={n.node_id}>新增 · {n.title}</li>)}
            {v.sprint.original_nodes.filter(n=>!v.route.steps.some(now=>now.node_id===n.node_id)).map(n=><li key={n.node_id}>移出安排 · {n.title}</li>)}
            {v.route.steps.filter(n=>v.sprint!.original_nodes.some(old=>old.node_id===n.node_id&&old.title!==n.title)).map(n=><li key={n.node_id}>调整 · {v.sprint!.original_nodes.find(old=>old.node_id===n.node_id)?.title} → {n.title}</li>)}</ul>
        </details>
      </>}
    </>}
  </Modal>;
}

export function StudioMapPreview(p:{value:Studio;onOpen:()=>void;onClose:()=>void}){
  return <aside className="studio-map-preview" aria-label="沙盘地图预览"><header><Compass size={16}/><strong>新节奏预览</strong><button aria-label="关闭沙盘地图预览" onClick={p.onClose}><X size={16}/></button></header>
    <p>{p.value.constraints.daily_minutes} 分钟 / 天 · {p.value.constraints.days} 天</p><div><span className="studio-legend-current">本次安排</span><span className="studio-legend-later">后续继续</span><span>已有依据</span></div><button className="text-button" onClick={p.onOpen}>返回路线沙盘 <ArrowRight size={14}/></button></aside>;
}
