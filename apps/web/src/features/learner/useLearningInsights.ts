import {useEffect,useRef,useState} from "react";
import type {BlindSpotMap,KnowledgeBridgeMap} from "../../../../../packages/contracts/api/contracts";
import {BusinessClient} from "../../shared/api/business-client";
export type InsightMode="blind"|"bridges";

export default function useLearningInsights(p:{mode:InsightMode|null;owner:string;goalId:string;revision:string;
  goalVersion:number;graphVersion:number;patchId:string|null}){
  const [api]=useState(()=>new BusinessClient()),[source,setSource]=useState("");
  const [saved,setSaved]=useState<{key:string;value:BlindSpotMap|KnowledgeBridgeMap}|null>(null);
  const [busy,setBusy]=useState(false),[error,setError]=useState(""),[tick,setTick]=useState(0);
  const seq=useRef(0),controller=useRef<AbortController|null>(null);
  const key=JSON.stringify([p.mode,p.owner,p.goalId,p.revision,p.goalVersion,p.graphVersion,p.patchId,source,tick]);
  const current=useRef(key);current.current=key;
  useEffect(()=>{setSource("");},[p.owner,p.goalId]);
  const path=`/goals/${encodeURIComponent(p.goalId)}/${p.mode==="blind"?"blind-spots":"knowledge-bridges"}`+
    (p.mode==="bridges"&&source?`?source_goal_id=${encodeURIComponent(source)}`:"");
  const valid=(v:BlindSpotMap|KnowledgeBridgeMap)=>v.goal_id===p.goalId&&v.goal_version===p.goalVersion&&v.graph_version===p.graphVersion&&v.working_patch_id===p.patchId;
  useEffect(()=>{
    const ticket=++seq.current,r=new AbortController();controller.current=r;setSaved(null);setError("");
    if(!p.mode||!p.owner||!p.goalId){setBusy(false);return;}
    setBusy(true);
    void api.read<BlindSpotMap|KnowledgeBridgeMap>(path,AbortSignal.any([r.signal,AbortSignal.timeout(20000)]))
      .then(value=>{if(ticket===seq.current&&key===current.current){if(!valid(value))throw new Error();setSaved({key,value});}})
      .catch(()=>{if(ticket===seq.current&&!r.signal.aborted)setError("暂时无法读取，请重试");})
      .finally(()=>{if(ticket===seq.current)setBusy(false);});
    return()=>{seq.current++;r.abort();};
  },[key,api]);
  const value=saved?.key===key?saved.value:null;
  const more=async()=>{
    if(!value||!("bridges" in value)||!value.next_cursor||busy)return;
    const ticket=++seq.current,r=new AbortController();controller.current=r;setBusy(true);setError("");
    try{
      const next=await api.read<KnowledgeBridgeMap>(path+(path.includes("?")?"&":"?")+`cursor=${encodeURIComponent(value.next_cursor)}`,AbortSignal.any([r.signal,AbortSignal.timeout(20000)]));
      if(ticket!==seq.current||current.current!==key)return;
      if(!valid(next)||next.snapshot_id!==value.snapshot_id)throw new Error();
      setSaved({key,value:{...next,bridges:[...value.bridges,...next.bridges.filter(b=>!value.bridges.some(old=>old.bridge_id===b.bridge_id))]}});
    }catch{if(ticket===seq.current&&!r.signal.aborted)setError("知识桥已变化，请重新读取");}
    finally{if(ticket===seq.current)setBusy(false);}
  };
  return {blind:value&&"nodes" in value?value:null,bridges:value&&"bridges" in value?value:null,busy,error,
    setSource,more,refresh:()=>setTick(x=>x+1)};
}
