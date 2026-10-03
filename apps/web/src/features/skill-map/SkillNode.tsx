import { Handle, Position, type NodeProps, type Node } from "@xyflow/react";
import {
  Braces,
  Sigma,
  Layers3,
  Network,
  Orbit,
  Sparkles,
  Wrench,
  Boxes,
  Check,
  CircleDot,
} from "lucide-react";
import type { Skill } from "./skill-graph";
import type { CSSProperties } from "react";
export type SkillNodeData = {
  skill: Skill;
  state: "new" | "reported" | "checked";
  active: boolean;
  vertical: boolean;
  onSelect: (id: string) => void;
};
export type FlowSkillNode = Node<SkillNodeData, "skill">;
export default function SkillNode({ data }: NodeProps<FlowSkillNode>) {
  const { skill, state, active, vertical, onSelect } = data;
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
  return (
    <div
      className={`skill-node ${skill.kind} ${state} ${active ? "active" : ""} ${vertical ? "vertical" : ""}`}
      style={
        {
          "--float-delay": `${-(skill.title.length % 7) * 0.65}s`,
          "--float-duration": `${5 + (skill.title.length % 4)}s`,
        } as CSSProperties
      }
    >
      <Handle
        type="target"
        position={vertical ? Position.Top : Position.Left}
        isConnectable={false}
      />
      <button
        className="skill-button nodrag"
        onClick={() => onSelect(skill.id)}
        aria-label={`查看节点 ${skill.title}`}
        aria-pressed={active}
      >
        <span className="node-orb">
          <span className="orb-halo" />
          <span className="orb-shine" />
          <Icon size={skill.kind === "goal" ? 33 : 27} />
          {state !== "new" && (
            <span className="node-state">
              {state === "checked" ? (
                <Check size={11} />
              ) : (
                <CircleDot size={11} />
              )}
            </span>
          )}
        </span>
        <strong>{skill.title}</strong>
        <small>
          {state === "checked"
            ? "局部检查通过"
            : state === "reported"
              ? "自述已学 · 未验证"
              : skill.subtitle}
        </small>
      </button>
      <Handle
        type="source"
        position={vertical ? Position.Bottom : Position.Right}
        isConnectable={false}
      />
    </div>
  );
}
