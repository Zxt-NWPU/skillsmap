import { useEffect, useMemo, useState } from "react";
import { GitBranch, Play, Pause, ChevronLeft, ChevronRight, X } from "lucide-react";
import type { AgentConversation, GraphPatch } from "../../../../../packages/contracts/api/contracts";
import "./map-change-replay.css";

/** Replay actual committed operations; never modifies the graph or invents reasons. */
export default function MapChangeReplay(p:{goalId:string;patches:GraphPatch[];conversation:AgentConversation|null;
  motion:boolean;busy:boolean;onFocus:(ids:string[])=>void;onUndo:()=>void;onClose:()=>void}) {
  const steps=useMemo(()=>{
    const actions=p.conversation?.goal_id===p.goalId ? p.conversation.messages.flatMap(m=>m.actions)
      .filter(a=>a.status==='completed' && a.patch_id) : [];
    return [...p.patches].sort((a,b)=>a.created_at.localeCompare(b.created_at)).flatMap(patch=>{
      const matching=actions.filter(a=>a.patch_id===patch.patch_id);
      return (matching.length ? matching : [null]).map(action=>({id:action?.action_id ?? patch.patch_id,
        at:patch.created_at, reason:(action?.data.local_replan as {reason?:string}|undefined)?.reason ?? patch.reason,
        operations:(action?.data.round_operations ?? patch.operations) as GraphPatch['operations']}));
    });
  },[p.patches,p.conversation,p.goalId]);
  const [index,setIndex]=useState(Math.max(0,steps.length-1)),[playing,setPlaying]=useState(false);
  const actualIndex=Math.min(index,Math.max(0,steps.length-1)), step=steps[actualIndex];
  const titles=new Map(p.patches.flatMap(patch=>patch.operations.flatMap(op=>op.op==='add_node'||op.op==='update_node' ? [[op.value.node_id,op.value.title] as const] : [])));
  useEffect(()=>{p.onFocus(step?.operations.flatMap(op=>op.op==='add_node'||op.op==='update_node' ? [op.value.node_id] :
    op.op==='remove_node' ? [op.node_id] : op.op==='add_edge' ? [op.value.source_id,op.value.target_id] : []) ?? []);
    return()=>p.onFocus([]);},[step,p.onFocus]);
  useEffect(()=>{if(!playing || !p.motion)return;
    const timer=setTimeout(()=>{if(actualIndex>=steps.length-1)setPlaying(false);else setIndex(actualIndex+1);},1400);
    return()=>clearTimeout(timer);},[playing,p.motion,actualIndex,steps.length]);
  return <aside className="map-replay" aria-label="路径变更回放">
    <header><GitBranch size={16}/><strong>路径变更</strong><button aria-label="关闭路径回放" onClick={p.onClose}><X size={16}/></button></header>
    {!step ? <p>地图更新后，这里会留下变化。</p> : <>
      <p className="map-replay-reason">{step.reason}</p>
      <ol>{step.operations.map((op,i)=><li key={i}>
        <span>{({add_node:'新增',update_node:'调整',remove_node:'移除',add_edge:'关联',remove_edge:'移除关联'})[op.op]}</span>
        {op.op==='add_node'||op.op==='update_node' ? op.value.title : op.op==='remove_node' ? titles.get(op.node_id) ?? '历史知识点' :
          op.op==='add_edge' ? `${titles.get(op.value.source_id) ?? '历史知识点'} → ${titles.get(op.value.target_id) ?? '历史知识点'}` : '历史关系'}
      </li>)}</ol>
      <footer><button aria-label="上一项变化" disabled={!actualIndex} onClick={()=>{setPlaying(false);setIndex(actualIndex-1);}}><ChevronLeft size={17}/></button>
        <span>{actualIndex+1} / {steps.length}</span>
        {p.motion && <button aria-label={playing?'暂停回放':'播放变化'} onClick={()=>{if(!playing && actualIndex===steps.length-1)setIndex(0);setPlaying(!playing);}}>{playing?<Pause size={16}/>:<Play size={16}/>}</button>}
        <button aria-label="下一项变化" disabled={actualIndex>=steps.length-1} onClick={()=>{setPlaying(false);setIndex(actualIndex+1);}}><ChevronRight size={17}/></button>
        <button className="text-button" disabled={p.busy} onClick={p.onUndo}>撤销最近修改</button>
      </footer>
    </>}
  </aside>;
}
