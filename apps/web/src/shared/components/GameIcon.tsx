import type { CSSProperties } from "react";
import type { Skill } from "../../features/skill-map/skill-graph";

// Presentation hints only: never use icon matching for capability identity or domain inference.
function iconFor(skill: Pick<Skill, "title" | "kind">) {
  const title = skill.title;
  if (/Transformer|注意力/i.test(title)) return "mesh-network";
  if (/代数|数学|统计/.test(title)) return "abacus";
  if (/Python|编程|JavaScript|TypeScript/i.test(title)) return "scroll-quill";
  if (/智能体|Agent/i.test(title)) return "vintage-robot";
  if (/数据|数据库/.test(title)) return "database";
  if (/微调|训练|调优/.test(title)) return "gears";
  if (/多模态|图像|视觉/.test(title)) return "crystal-eye";
  if (/位置编码/.test(title)) return "compass";
  if (/机器学习/.test(title)) return "brain";
  if (/深度学习|神经网络/.test(title)) return "processor";
  return skill.kind === "goal"
    ? "orbital"
    : skill.kind === "application"
      ? "spell-book"
      : skill.kind === "detail"
        ? "magnet"
        : "compass";
}
export default function GameIcon({
  skill,
}: {
  skill: Pick<Skill, "title" | "kind">;
}) {
  return (
    <span
      aria-hidden="true"
      className="game-icon"
      style={
        {
          "--game-icon": `url(/game-icons/display/${iconFor(skill)}.svg)`,
        } as CSSProperties
      }
    />
  );
}
