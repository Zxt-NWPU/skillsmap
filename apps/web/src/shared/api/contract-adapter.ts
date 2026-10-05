import type {
  GoalSpec,
  SkillGraph,
  ViewState,
} from "../../../../../packages/contracts/api/contracts";
import type { Goal } from "../../features/skill-map/skill-graph";

/** Review/export bridge only. This is not an HTTP client or a trusted server response. */
export function toContractPreview(goal: Goal): {
  contract_version: "0.2.0";
  goal: GoalSpec;
  graph: SkillGraph;
  view: ViewState;
} {
  return {
    contract_version: "0.2.0",
    goal: {
      goal_id: goal.id,
      goal_version: 1,
      graph_version: goal.version,
      status: "draft",
      confirmed_at: null,
      spec: {
        title: goal.title,
        domain: goal.domain || "未说明",
        purpose: goal.purpose || "未说明",
        current_level: goal.level || "未说明",
        boundary: {
          included_topics: [],
          excluded_topics: [],
          target_depth: "unspecified",
          notes: goal.boundary,
        },
        explanation_preference: "未说明",
      },
    },
    graph: {
      goal_id: goal.id,
      goal_version: 1,
      graph_version: goal.version,
      nodes: goal.skills.map((node) => ({
        node_id: node.id,
        title: node.title,
        description: node.description,
        kind: node.kind,
        scope: {
          capability_id: null,
          coverage: [node.scope || node.title],
          depth: "unspecified",
          context: "旧原型标签，待算法成员解析范围",
        },
        evidence_refs: [],
      })),
      edges: goal.links.map((edge) => ({
        edge_id: edge.id,
        source_id: edge.source,
        target_id: edge.target,
        relation: edge.relation,
        requirement:
          edge.requirement ??
          (edge.relation === "application" ? "optional" : "required"),
        prerequisite_group: edge.prerequisite_group ?? null,
        evidence_refs: [],
      })),
      sources: [],
      content_status: "mock",
      warnings: ["模拟原型；没有真实来源、目标版本或跨目标能力对齐"],
    },
    view: {
      view_version: 0,
      layout: "map",
      positions: goal.skills.map((node) => ({
        node_id: node.id,
        ...node.position,
      })),
      viewport: goal.viewport ?? { x: 0, y: 0, zoom: 0.65 },
      focused_node_id: null,
    },
  };
}
