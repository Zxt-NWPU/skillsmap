import {
  Braces,
  Sigma,
  Layers3,
  Network,
  Orbit,
  Sparkles,
  Wrench,
  Boxes,
} from "lucide-react";
import type { Skill } from "../../features/skill-map/skill-graph";
export default function SkillGlyph({ skill }: { skill: Skill }) {
  const Icon =
    skill.kind === "goal"
      ? Orbit
      : skill.kind === "application"
        ? Wrench
        : skill.kind === "detail"
          ? Boxes
          : /Python|JavaScript|TypeScript/.test(skill.title)
            ? Braces
            : /代数/.test(skill.title)
              ? Sigma
              : /Transformer/.test(skill.title)
                ? Network
                : skill.kind === "topic"
                  ? Layers3
                  : Sparkles;
  return <Icon size={skill.kind === "goal" ? 33 : 27} />;
}
