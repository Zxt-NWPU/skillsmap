import { lazy, Suspense } from "react";
import type { AgentPracticeItem, AgentPracticeResponse } from "../../../../../packages/contracts/api/contracts";
const MarkdownAnswer=lazy(()=>import("../tutor/MarkdownAnswer"));

export default function PracticeFields(p: {items:AgentPracticeItem[];responses:AgentPracticeResponse[];
  disabled:boolean;onChange:(responses:AgentPracticeResponse[])=>void}) {
  const change=(id:string,answer:AgentPracticeResponse["answer"])=>p.onChange([
    ...p.responses.filter(r=>r.item_id!==id),{item_id:id,answer}]);
  return <div className="practice-fields">{p.items.map((item,index)=>{
    const value=p.responses.find(r=>r.item_id===item.item_id)?.answer;
    const options=item.kind==="boolean" ? [{option_id:"true",text:"正确"},{option_id:"false",text:"错误"}] : item.options ?? [];
    return <fieldset key={item.item_id} disabled={p.disabled}>
      <legend>第 {index+1} 题 · {({single_choice:"单选",multiple_choice:"多选",boolean:"判断",text:"简答"})[item.kind]}</legend>
      <Suspense fallback={<p>{item.prompt}</p>}><MarkdownAnswer text={item.prompt}/></Suspense>
      {item.kind==="text" ? <textarea aria-label={`第 ${index+1} 题答案`} rows={4} maxLength={3000}
        value={typeof value==="string" ? value : ""} onChange={e=>change(item.item_id,e.target.value)} placeholder="写下你的解法、代码或推导…"/>
        : <div className="practice-options">{options.map(option=>{
          const checked=item.kind==="boolean" ? value===(option.option_id==="true") : Array.isArray(value) ? value.includes(option.option_id) : value===option.option_id;
          return <label className={checked ? "selected" : ""} key={option.option_id}>
            <input type={item.kind==="multiple_choice" ? "checkbox" : "radio"} name={`practice-${item.item_id}`}
              checked={checked} onChange={()=>{
                if(item.kind==="boolean")change(item.item_id,option.option_id==="true");
                else if(item.kind==="multiple_choice") {
                  const previous=Array.isArray(value) ? value : [];
                  change(item.item_id,checked ? previous.filter(id=>id!==option.option_id) : [...previous,option.option_id]);
                }else change(item.item_id,option.option_id);
              }}/><span>{option.text}</span>
          </label>;
        })}</div>}
    </fieldset>;
  })}</div>;
}
