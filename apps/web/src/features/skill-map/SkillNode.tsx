import { getTheme } from "../../themes/registry";
import { Handle, Position, useUpdateNodeInternals, type NodeProps, type Node } from "@xyflow/react";
import { Check, CircleDot, LocateFixed, Footprints, Radar } from "lucide-react";
import type { LearningFootprintNode } from "../../../../../packages/contracts/api/contracts";
import { footprintLabels } from "../learner/footprint-model";
import type {BlindSpotNode} from "../../../../../packages/contracts/api/contracts";
import {blindLabels} from "../learner/insight-model";
import SkillGlyph from "../../shared/components/SkillGlyph";
import type { Skill } from "./skill-graph";
import { useTheme } from "../../app/ThemeProvider";
import GameIcon from "../../shared/components/GameIcon";
import * as Tooltip from "@radix-ui/react-tooltip";
import { memo, useEffect, useRef, useState, type CSSProperties } from "react";
export type SkillNodeData = {
  skill: Skill;
  state: "new" | "reported" | "checked";
  active: boolean;
  currentPosition?: boolean;
  positionKnown?: boolean;
  vertical: boolean;
  density: "overview" | "topics" | "detail";
  arrival?: number;
  motion?: boolean;
  editing?: boolean;
  footprint?: LearningFootprintNode;
  footprintMatch?: boolean;
  onFootprint?: (id:string)=>void;
  blindSpot?:BlindSpotNode;
  blindMatch?:boolean;
  onBlindSpot?:(id:string)=>void;
  onSelect: (id: string) => void;
};
export type FlowSkillNode = Node<SkillNodeData, "skill">;
function SkillNode({ id, data }: NodeProps<FlowSkillNode>) {
  const { theme } = useTheme();
  const skin = getTheme(theme).base;
  const { skill, state, active, vertical, density, arrival, onSelect } = data;
  const previousState = useRef(state);
  const [pulse, setPulse] = useState(false);
  const updateInternals = useUpdateNodeInternals();
  useEffect(() => {
    const frame = requestAnimationFrame(() => updateInternals(id));
    return () => cancelAnimationFrame(frame);
  }, [id, vertical, density, skin, updateInternals]);
  useEffect(() => {
    if (state === previousState.current) return;
    previousState.current = state;
    if (data.motion === false) return;
    setPulse(true);
    const timer = setTimeout(() => setPulse(false), 1400);
    return () => clearTimeout(timer);
  }, [state, data.motion]);
  return (
    <div
      className={`skill-node ${skill.kind} ${state} ${active ? "active" : ""} ${data.currentPosition ? "current-position" : ""} ${vertical ? "vertical" : ""} ${arrival !== undefined ? "node-arriving" : ""}`}
      data-density={density}
      data-footprint={data.footprint?.status}
      data-footprint-match={data.footprint ? data.footprintMatch : undefined}
      data-blind={data.blindSpot?.status}
      data-blind-match={data.blindSpot?data.blindMatch:undefined}
      style={
        {
          "--float-delay": `${-(skill.title.length % 7) * 0.65}s`,
          "--float-duration": `${5 + (skill.title.length % 4)}s`,
          "--arrival-delay": `${Math.min(arrival ?? 0, 6) * 65}ms`,
        } as CSSProperties
      }
    >
      <Handle
        type="target"
        position={vertical ? Position.Top : Position.Left}
        isConnectable={false}
      />
      {[Position.Top, Position.Right, Position.Bottom, Position.Left].flatMap(side =>
        (["source", "target"] as const).map(type => (
          <Handle key={`${type}-${side}`} id={`${type}-${side}`} type={type}
            position={side} isConnectable={false} />
        ))
      )}
      <Tooltip.Root>
        <Tooltip.Trigger asChild>
          <button
            className={`skill-button ${data.editing ? "" : "nodrag"}`}
            onClick={event => { if (!data.editing) { if(data.blindSpot){event.stopPropagation();data.onBlindSpot?.(skill.id);}else if(data.footprint){event.stopPropagation();data.onFootprint?.(skill.id);}else onSelect(skill.id); } }}
            aria-label={data.blindSpot?`查看${skill.title}的能力探索`:data.footprint ? `查看${skill.title}的学习足迹` : `查看节点 ${skill.title}`}
            aria-pressed={active}
          >
            <span className="node-orb">
              {data.currentPosition && <span className="position-ring" aria-hidden="true"/>}
              {pulse && <span className="state-ripple" aria-hidden="true" />}
              <span className="orb-halo" />
              <span className="orb-shine" />
              {(getTheme(theme).nodeIcons ??
                (skin === "game" ? "game" : "glyph")) === "game" ? (
                <GameIcon skill={skill} />
              ) : (
                <SkillGlyph skill={skill} />
              )}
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
            {data.currentPosition && <span className="position-label"><LocateFixed size={11}/>{data.positionKnown ? "当前位置" : "起点待了解"}</span>}
            {data.blindSpot ? <span className="blind-badge"><Radar size={11}/>{blindLabels[data.blindSpot.status]}</span> : data.footprint ? <span className="footprint-badge"><Footprints size={11}/>{data.footprint.status==='unknown' && data.footprint.total_count ? '历史足迹' : footprintLabels[data.footprint.status]}{data.footprint.total_count ? ` · ${data.footprint.total_count}` : ""}</span> : <small>
              {state === "checked"
                ? "局部检查通过"
                : state === "reported"
                  ? "自述已学 · 未验证"
                  : skill.subtitle}
            </small>}
            {density === "detail" && (
              <span className="node-context">
                {skill.kind === "detail"
                  ? "知识点"
                  : skill.kind === "application"
                    ? "应用方向"
                    : skill.kind === "goal"
                      ? "学习目标"
                      : "学习主题"}
                <span aria-hidden="true">↗</span>
              </span>
            )}
          </button>
        </Tooltip.Trigger>
        <Tooltip.Portal>
          <Tooltip.Content className="node-tooltip" side="top" sideOffset={12}>
            <strong>{skill.title}</strong>
            <p>{skill.description}</p>
            <Tooltip.Arrow />
          </Tooltip.Content>
        </Tooltip.Portal>
      </Tooltip.Root>
      <Handle
        type="source"
        position={vertical ? Position.Bottom : Position.Right}
        isConnectable={false}
      />
    </div>
  );
}

export default memo(SkillNode, (previous, next) => {
  const a = previous.data,
    b = next.data;
  return (
    a.skill === b.skill &&
    a.state === b.state &&
    a.active === b.active &&
    a.currentPosition === b.currentPosition &&
    a.positionKnown === b.positionKnown &&
    a.vertical === b.vertical &&
    a.density === b.density &&
    a.arrival === b.arrival &&
    a.motion === b.motion &&
    a.editing === b.editing &&
    a.footprint === b.footprint &&
    a.footprintMatch === b.footprintMatch &&
    a.onFootprint === b.onFootprint &&
    a.blindSpot===b.blindSpot && a.blindMatch===b.blindMatch && a.onBlindSpot===b.onBlindSpot &&
    a.onSelect === b.onSelect
  );
});
