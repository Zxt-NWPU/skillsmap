import { useEffect, useRef, useState } from "react";
import type { AgentConversation } from "../../../../../packages/contracts/api/contracts";

/** Job projections can change without changing the stored conversation version. */
export default function useAgentWorkspaceSync(p: {enabled:boolean;owner:string;goalId:string;
  conversation:AgentConversation|null;busy:boolean;reload:(goalId:string)=>Promise<boolean>}) {
  const c=p.conversation;
  const target=c?.goal_id ?? "";
  const signal=c && target ? JSON.stringify([target,
    c.messages.flatMap(m=>m.actions).filter(a=>a.patch_id).map(a=>[a.action_id,a.patch_id,a.status]),
    c.runs.map(r=>[r.run_id,r.status])]) : "";
  const scope=`${p.enabled}:${p.owner}:${c?.conversation_id ?? ""}`;
  const latest=useRef(p);latest.current=p;
  const done=useRef(new Set<string>()),inflight=useRef("");
  const attempts=useRef(new Map<string,number>());
  const [retry,setRetry]=useState(0);
  useEffect(()=>{done.current.clear();attempts.current.clear();},[scope]);
  useEffect(()=>{
    if(!p.enabled || !p.owner || !signal || p.busy || (p.goalId && p.goalId!==target))return;
    const key=scope+signal;
    if(done.current.has(key) || inflight.current || (attempts.current.get(key) ?? 0)>=3)return;
    inflight.current=key;attempts.current.set(key,(attempts.current.get(key) ?? 0)+1);
    // Read-only retries never repeat Agent or model requests. A new owner/thread
    // cannot acknowledge the previous result; account loading guards navigation.
    void latest.current.reload(target).then(ok=>{
      if(ok)done.current.add(key);
    }).catch(()=>{}).finally(()=>{
      inflight.current="";setRetry(v=>v+1);
    });
  },[scope,signal,target,p.goalId,p.busy,retry]);
}
