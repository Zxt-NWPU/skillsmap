import { useEffect, useRef, useState } from "react";
import type { LearningStudio, StudyConstraints } from "../../../../../packages/contracts/api/contracts";
import { BusinessClient } from "../../shared/api/business-client";

/** Reads and simulations never call a model. Ignore late owner/goal/record reads. */
export default function useLearningStudio(p:{enabled:boolean;owner:string;goalId:string;revision:string;
  goalVersion:number;graphVersion:number;patchId:string|null}){
  const [api]=useState(()=>new BusinessClient());
  const [saved,setSaved]=useState<{key:string;value:LearningStudio}|null>(null);
  const [preview,setPreview]=useState<{key:string;value:LearningStudio}|null>(null);
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false),[tick,setTick]=useState(0);
  const sequence=useRef(0),writeLock=useRef(false);
  const key=JSON.stringify([p.enabled,p.owner,p.goalId,p.revision,p.goalVersion,p.graphVersion,p.patchId,tick]);
  const current=useRef(key);current.current=key;
  const path=`/goals/${encodeURIComponent(p.goalId)}`;
  const valid=(v:LearningStudio)=>v.goal_id===p.goalId && v.goal_version===p.goalVersion &&
    v.graph_version===p.graphVersion && v.working_patch_id===p.patchId;
  useEffect(()=>{
    const request=new AbortController(),ticket=++sequence.current;
    setSaved(null);setPreview(null);setError("");
    if(!p.enabled || !p.owner || !p.goalId){setBusy(false);return;}
    setBusy(true);
    void api.read<LearningStudio>(path+"/learning-studio",AbortSignal.any([request.signal,AbortSignal.timeout(20000)]))
      .then(value=>{if(ticket===sequence.current && current.current===key){if(!valid(value))throw new Error();setSaved({key,value});}})
      .catch(()=>{if(!request.signal.aborted && ticket===sequence.current)setError("暂时无法读取，请重试");})
      .finally(()=>{if(ticket===sequence.current)setBusy(false);});
    return()=>{sequence.current++;request.abort();};
  },[key,api]);
  const value=saved?.key===key?saved.value:null;
  const simulate=async(constraints:StudyConstraints)=>{
    if(!value || writeLock.current)return;
    const ticket=++sequence.current;setBusy(true);setError("");setPreview(null);
    try{
      const session=await api.session();
      if(session.user?.user_id!==p.owner || current.current!==key)return;
      api.beginOperation(crypto.randomUUID());
      const result=await api.write<LearningStudio>(path+"/route-sandbox",{snapshot_id:value.snapshot_id,constraints});
      if(ticket!==sequence.current || current.current!==key)return;
      if(!valid(result))throw new Error();
      setPreview({key,value:result});
    }catch{if(ticket===sequence.current && current.current===key)setError("学习情况可能已更新，请重新读取后再试");}
    finally{api.completeOperation();if(ticket===sequence.current)setBusy(false);}
  };
  const save=async(operation:"configure"|"pause"|"resume",constraints?:StudyConstraints)=>{
    if(!value || writeLock.current || busy)return null;
    writeLock.current=true;const ticket=++sequence.current;setBusy(true);setError("");
    try{
      const session=await api.session();
      if(session.user?.user_id!==p.owner || current.current!==key)return null;
      api.beginOperation(crypto.randomUUID());
      const result=await api.write<LearningStudio>(path+"/learning-sprint",{snapshot_id:value.snapshot_id,operation,...(constraints?{constraints}:{})});
      if(ticket!==sequence.current || current.current!==key)return null;
      if(!valid(result))throw new Error();
      setSaved({key,value:result});setPreview(null);return result;
    }catch{if(ticket===sequence.current && current.current===key)setError("没有保存成功，请重新读取后再试");return null;}
    finally{writeLock.current=false;api.completeOperation();if(ticket===sequence.current)setBusy(false);}
  };
  return {value,preview:preview?.key===key?preview.value:null,busy,error,simulate,save,
    clearPreview:()=>setPreview(null),refresh:()=>setTick(x=>x+1)};
}
