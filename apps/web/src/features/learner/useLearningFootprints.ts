import { useEffect, useRef, useState } from "react";
import type { LearningFootprintMap } from "../../../../../packages/contracts/api/contracts";
import { BusinessClient } from "../../shared/api/business-client";

export default function useLearningFootprints(p:{enabled:boolean;owner:string;goalId:string;nodeId:string|null;
  revision:string;goalVersion:number;graphVersion:number;patchId:string|null}) {
  const [api]=useState(()=>new BusinessClient());
  const [saved,setSaved]=useState<{key:string;value:LearningFootprintMap}|null>(null);
  const [error,setError]=useState<{key:string;text:string}|null>(null);
  const [loading,setLoading]=useState("");
  const [tick,setTick]=useState(0);
  const sequence=useRef(0),controller=useRef<AbortController|null>(null);
  const scope=JSON.stringify([p.enabled,p.owner,p.goalId,p.revision,p.goalVersion,p.graphVersion,p.patchId,tick]);
  const key=JSON.stringify([scope,p.nodeId]);
  const current=useRef(key);current.current=key;
  const path=`/goals/${encodeURIComponent(p.goalId)}/learning-footprints`+(p.nodeId?`?node_id=${encodeURIComponent(p.nodeId)}`:"");
  const valid=(value:LearningFootprintMap)=>value.goal_id===p.goalId && value.goal_version===p.goalVersion &&
    value.graph_version===p.graphVersion && value.working_patch_id===p.patchId && value.node_id===p.nodeId;
  useEffect(()=>{
    const ticket=++sequence.current;
    controller.current?.abort();
    if(!p.enabled || !p.owner || !p.goalId){setSaved(null);setError(null);setLoading("");return;}
    const request=new AbortController();controller.current=request;
    setLoading(key);setError(null);
    void api.read<LearningFootprintMap>(path,AbortSignal.any([request.signal,AbortSignal.timeout(15000)])).then(value=>{
      if(ticket!==sequence.current || current.current!==key)return;
      if(!valid(value))throw new Error("stale snapshot");
      setSaved({key,value});
    }).catch(()=>{if(ticket===sequence.current && !request.signal.aborted)setError({key,text:"足迹暂时无法读取"});})
      .finally(()=>{if(ticket===sequence.current)setLoading("");});
    return ()=>{sequence.current++;request.abort();};
  },[key,api]);
  const value=saved?.key===key ? saved.value : null;
  const more=async()=>{
    if(!value?.next_cursor || loading===key)return;
    const ticket=++sequence.current;setLoading(key);setError(null);
    const request=new AbortController();controller.current=request;
    try{
      const next=await api.read<LearningFootprintMap>(path+`&cursor=${encodeURIComponent(value.next_cursor)}`,
        AbortSignal.any([request.signal,AbortSignal.timeout(15000)]));
      if(ticket!==sequence.current || current.current!==key)return;
      if(!valid(next) || next.snapshot_id!==value.snapshot_id)throw new Error("stale page");
      setSaved({key,value:{...next,records:[...value.records,...next.records.filter(r=>!value.records.some(old=>old.record_id===r.record_id))]}});
    }catch{if(ticket===sequence.current && !request.signal.aborted)setError({key,text:"足迹已变化或暂时不可用，请重新读取"});}
    finally{if(ticket===sequence.current)setLoading("");}
  };
  return {value,loading:loading===key,error:error?.key===key?error.text:"",more,refresh:()=>setTick(n=>n+1)};
}
