import type { AgentConversation, AgentPracticeRecord } from "../../../../../packages/contracts/api/contracts";

/** Recover the complete original task, including datasets omitted from old summaries. */
export function practiceInstructions(question: AgentPracticeRecord, conversation: AgentConversation | null, nodeId: string) {
  if (question.instructions?.trim()) return question.instructions;
  if (conversation?.goal_id !== question.goal_id) return question.question;
  const source = conversation?.messages.find(message => message.role === "assistant" && message.node_id === nodeId &&
    message.actions.some(action => action.kind === "practice" && action.status === "completed" &&
      (action.data.practice as AgentPracticeRecord | undefined)?.record_id === question.record_id &&
      (action.data.practice as AgentPracticeRecord).question_id === question.question_id &&
      (action.data.practice as AgentPracticeRecord).goal_id === question.goal_id));
  return source?.content.trim() ? source.content : question.question;
}
