import { createGoal, makeExpansion, type Goal, type Skill } from "../../features/skill-map/skill-graph";
const delay = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));
export type MockScenario = "normal" | "timeout" | "no-source" | "conflict";
export async function generateGoal(
  input: {
    title: string;
    purpose: string;
    level: string;
    boundary: string;
    domain: string;
  },
  scenario: MockScenario,
) {
  await delay(1100);
  if (scenario === "timeout")
    throw new Error("模拟服务超时。你的现有地图没有变化，可以重试。");
  return createGoal(
    input.title,
    input.purpose,
    input.level,
    input.boundary,
    input.domain,
  );
}
export async function proposeExpansion(
  goal: Goal,
  node: Skill,
  scenario: MockScenario,
) {
  await delay(850);
  if (scenario === "timeout")
    throw new Error("模拟细分超时，已保留当前图和学习记录。");
  const proposal = makeExpansion(goal, node);
  if (scenario === "conflict") proposal.baseVersion -= 1;
  if (scenario === "no-source")
    proposal.reason =
      "来源不足：这些是未核验的模拟候选。可先拒绝，等待成员 B 提供来源与校验。";
  return proposal;
}
export async function explain(node: Skill, message: string, style: string) {
  await delay(600);
  return `【模拟讲解 · ${style}】${node.description}\n\n关于“${message}”，可以先从一个小例子开始，观察输入改变后的结果，再用自己的话解释。`;
}
