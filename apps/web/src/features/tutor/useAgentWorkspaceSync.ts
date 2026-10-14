import { useCallback, useEffect, useRef, useState } from "react";
import type { AgentConversation } from "../../../../../packages/contracts/api/contracts";

/** Only reads projections. Recovery must never repeat a model request. */
export default function useAgentWorkspaceSync(p: {enabled:boolean;owner:string;goalId:string;
  conversation:AgentConversation|null;busy:boolean;reload:(goalId:string)=>Promise<boolean>}) {
  const c=p.conversation, target=c?.goal_id ?? "";
  const signal=c && target ? JSON.stringify([target,
    c.messages.flatMap(m=>m.actions).filter(a=>a.patch_id).map(a=>[a.action_id,a.patch_id,a.status]),
    c.runs.map(r=>[r.run_id,r.status])]) : "";
  const scope=`${p.enabled}:${p.owner}:${c?.conversation_id ?? ""}`;
  const latest=useRef(p);latest.current=p;
  const done=useRef(new Set<string>()),inflight=useRef<symbol|null>(null);
  const [revision,setRevision]=useState(0),[pending,setPending]=useState(false);
  const refresh=useCallback(()=>setRevision(v=>v+1),[]);
  useEffect(()=>{done.current.clear();},[scope]);
  useEffect(()=>{
    let active=true, timer:ReturnType<typeof setTimeout>|undefined, failures=0;
    const key=scope+signal;
    const eligible=p.enabled && p.owner && signal && (!p.goalId || p.goalId===target);
    setPending(false);
    if(!eligible || done.current.has(key))return;
    const schedule=(delay:number)=>{clearTimeout(timer);timer=setTimeout(()=>void read(),delay);};
    const read=async()=>{
      if(!active)return;
      if(!navigator.onLine){setPending(true);return;}
      if(inflight.current || latest.current.busy){schedule(500);return;}
      const token=Symbol(key);inflight.current=token;
      try {
        const ok=await latest.current.reload(target);
        if(!active)return;
        if(ok){done.current.add(key);setPending(false);return;}
      } catch { /* Account loading owns authentication and navigation guards. */ }
      finally {if(inflight.current===token)inflight.current=null;}
      if(!active)return;
      setPending(true);
      const delays=[500,1000,2000,3000,5000,10000,20000];
      schedule(delays[Math.min(failures++,delays.length-1)]);
    };
    const wake=()=>{if(active && !done.current.has(key))schedule(0);};
    const visible=()=>{if(document.visibilityState==='visible')wake();};
    window.addEventListener('online',wake);
    document.addEventListener('visibilitychange',visible);
    schedule(0);
    return()=>{active=false;clearTimeout(timer);window.removeEventListener('online',wake);
      document.removeEventListener('visibilitychange',visible);};
  },[scope,signal,target,p.goalId,revision]);
  return {pending,refresh};
}
