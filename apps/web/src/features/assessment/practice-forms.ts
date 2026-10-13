import type { AgentPracticeItem, AgentPracticeResponse } from "../../../../../packages/contracts/api/contracts";

/** Structural validation only. The Agent evaluates the learner's answer. */
export function completeResponses(items: AgentPracticeItem[], responses: AgentPracticeResponse[]): AgentPracticeResponse[] | undefined {
  if (responses.length!==items.length || new Set(responses.map(r=>r.item_id)).size!==responses.length) return;
  const ordered: AgentPracticeResponse[]=[];
  for (const item of items) {
    const response=responses.find(r=>r.item_id===item.item_id);
    if (!response) return;
    let value=response.answer;
    const ids=item.options?.map(o=>o.option_id) ?? [];
    if (item.kind==="text") {if (typeof value!=="string" || !value.trim()) return;}
    else if (item.kind==="boolean") {if (typeof value!=="boolean") return;}
    else if (item.kind==="single_choice") {if (typeof value!=="string" || !ids.includes(value)) return;}
    else {
      if (!Array.isArray(value) || !value.length || new Set(value).size!==value.length || value.some(v=>!ids.includes(v))) return;
      const choices=value;value=ids.filter(id=>choices.includes(id));
    }
    ordered.push({item_id:item.item_id,answer:value});
  }
  return ordered;
}

export function responseMessage(responses: AgentPracticeResponse[]) {return JSON.stringify(responses);}

export function responseLabel(item: AgentPracticeItem, value: AgentPracticeResponse["answer"]) {
  if (typeof value==="boolean") return value ? "正确" : "错误";
  if (Array.isArray(value)) return value.map(id=>item.options?.find(o=>o.option_id===id)?.text ?? id).join("；");
  return item.kind==="single_choice" ? item.options?.find(o=>o.option_id===value)?.text ?? value : value;
}
