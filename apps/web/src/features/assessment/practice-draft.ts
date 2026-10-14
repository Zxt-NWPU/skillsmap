import type { AgentPracticeResponse } from "../../../../../packages/contracts/api/contracts";
export type PracticeDraft = {question_id: string; answer: string; help_used: boolean; responses?:AgentPracticeResponse[];activity?:"exercise"|"project"};

export function draftKey(owner: string, goal: string, node: string, conversation: string, activity:"exercise"|"project"="exercise") {
  return owner && goal && node && conversation
    ? `zhituvia:practice:v1:${JSON.stringify([owner, goal, node, conversation])}${activity==="project"?":project":""}` : "";
}

/** Private to this browser tab; blocked storage never prevents answering. */
export function readDraft(key: string): PracticeDraft | undefined {
  if (!key) return;
  try {
    const value = JSON.parse(sessionStorage.getItem(key) ?? "null");
    if (value && typeof value.question_id === "string" && value.question_id.length <= 160
      && typeof value.answer === "string" && typeof value.help_used === "boolean") {
      if(value.responses!==undefined && (!Array.isArray(value.responses) || value.responses.length>2
        || value.responses.some((r:unknown)=>!r || typeof r!=="object" || !("item_id" in r) || typeof r.item_id!=="string"
          || !("answer" in r) || !(typeof r.answer==="string" || typeof r.answer==="boolean" || Array.isArray(r.answer)&&r.answer.every(v=>typeof v==="string"))))) return;
      return value;
    }
  } catch { /* Storage may be disabled or cleared. */ }
}

export function writeDraft(key: string, draft?: PracticeDraft) {
  if (!key) return;
  try {
    if (draft) sessionStorage.setItem(key, JSON.stringify(draft));
    else sessionStorage.removeItem(key);
  } catch { /* Keep the in-memory answer even if storage is unavailable. */ }
}
