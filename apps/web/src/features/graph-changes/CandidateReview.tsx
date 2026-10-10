import { useEffect, useId, useMemo, useState } from "react";
import type {
  GraphPatch,
  SkillNode,
} from "../../../../../packages/contracts/api/contracts";
import { organicLayout } from "../skill-map/organic-layout";
import {
  changeLabel,
  edgeDescription,
  nodeTitle,
  safeSourceUrl,
  type CandidateReview as Review,
} from "./candidate-review";
import "./candidate-review.css";
import RuleReviewPanel from "./RuleReviewPanel";
import HumanReviewPanel from "./HumanReviewPanel";
import type { CandidateReviewSummary } from "../../../../../packages/contracts/api/contracts";

const depthLabels = {
  basic: "理解基础",
  application: "能够应用",
  deep: "深入原理",
  unspecified: "未指定",
};
const statusLabels = { passed: "通过", pending: "待复核", failed: "未通过" };
const tabs = ["变更清单", "地图对比", "学习记录", "来源与复核"] as const;
function NodeDetails({ node }: { node?: SkillNode }) {
  if (!node) return <p className="candidate-empty">无此节点</p>;
  return (
    <>
      <strong>{node.title}</strong>
      <small>
        类型：
        {
          {
            foundation: "基础",
            topic: "主题",
            goal: "目标",
            application: "应用",
            detail: "知识点",
          }[node.kind]
        }
      </small>
      <p>{node.description || "暂无说明"}</p>
      <small>
        范围：{node.scope.coverage.join("、") || "未指定"} ·{" "}
        {depthLabels[node.scope.depth]}
      </small>
      <small>情境：{node.scope.context || "未指定"}</small>
      <small>能力标识：{node.scope.capability_id || "未对齐"}</small>
      <small>引用：{node.evidence_refs.join("、") || "无来源引用"}</small>
    </>
  );
}
function MapComparison({ review: r }: { review: Review }) {
  const marker = useId().replaceAll(":", "");
  const data = useMemo(() => {
    const changed = new Set(r.nodeChanges.map((c) => c.id));
    for (const c of r.edgeChanges)
      for (const e of [c.before, c.after])
        if (e) {
          changed.add(e.source_id);
          changed.add(e.target_id);
        }
    const allNodes = new Map([...r.beforeNodes, ...r.afterNodes]);
    const allEdges = new Map([...r.beforeEdges, ...r.afterEdges]);
    const context = new Set(changed);
    for (const e of allEdges.values())
      if (changed.has(e.source_id) || changed.has(e.target_id)) {
        context.add(e.source_id);
        context.add(e.target_id);
      }
    const ids = [...context].slice(0, 60);
    const shown = new Set(ids);
    const nodes = ids.flatMap((id) =>
      allNodes.has(id) ? [allNodes.get(id)!] : [],
    );
    const edges = [...allEdges.values()].filter(
      (e) => shown.has(e.source_id) && shown.has(e.target_id),
    );
    const positions = organicLayout(
      nodes.map((n) => ({ id: n.node_id, kind: n.kind })),
      edges.map((e) => ({
        source: e.source_id,
        target: e.target_id,
        relation: e.relation,
      })),
    );
    const points = nodes.map(
      (n, i) => positions[n.node_id] ?? { x: i * 210, y: 0 },
    );
    const minX = Math.min(...points.map((p) => p.x - 100)),
      minY = Math.min(...points.map((p) => p.y - 50));
    const width = Math.max(
        300,
        Math.max(...points.map((p) => p.x + 100)) - minX,
      ),
      height = Math.max(160, Math.max(...points.map((p) => p.y + 50)) - minY);
    return {
      nodes,
      shown,
      edges,
      positions: new Map(nodes.map((n, i) => [n.node_id, points[i]])),
      viewBox: `${minX} ${minY} ${width} ${height}`,
      truncated: context.size > ids.length,
    };
  }, [r]);
  if (!r.comparable)
    return (
      <p className="candidate-empty">
        当前版本无法生成可靠对比，请重新提出候选。
      </p>
    );
  if (!data.nodes.length)
    return <p className="candidate-empty">没有节点或关系变化。</p>;
  return (
    <>
      <p className="candidate-caption">
        变更节点与相邻关系 · 两侧坐标一致 · {data.nodes.length} 个节点
        {data.truncated ? "（局部预览上限60，完整变化见清单）" : ""}
      </p>
      <div className="candidate-map-pair">
        {[false, true].map((after) => {
          const nodes = after ? r.afterNodes : r.beforeNodes,
            edges = after ? r.afterEdges : r.beforeEdges;
          return (
            <figure key={String(after)}>
              <figcaption>
                {after ? "候选地图 · 尚未生效" : "当前地图"}
              </figcaption>
              <svg
                viewBox={data.viewBox}
                role="img"
                aria-label={after ? "候选地图局部预览" : "当前地图局部预览"}
              >
                <defs>
                  <marker
                    id={`${marker}-${after}`}
                    markerWidth="8"
                    markerHeight="8"
                    refX="12"
                    refY="4"
                    orient="auto"
                  >
                    <path d="M0 0 L8 4 L0 8 Z" fill="currentColor" />
                  </marker>
                </defs>
                {[...edges.values()]
                  .filter(
                    (e) =>
                      data.shown.has(e.source_id) &&
                      data.shown.has(e.target_id) &&
                      nodes.has(e.source_id) &&
                      nodes.has(e.target_id),
                  )
                  .map((e) => {
                    const source = data.positions.get(e.source_id),
                      target = data.positions.get(e.target_id);
                    if (!source || !target) return null;
                    const change = r.edgeChanges.some(
                      (c) => c.id === e.edge_id,
                    );
                    return (
                      <g
                        key={e.edge_id}
                        className={
                          change
                            ? "candidate-map-changed"
                            : "candidate-map-context"
                        }
                      >
                        <title>{edgeDescription(e, nodes)}</title>
                        <line
                          x1={source.x}
                          y1={source.y}
                          x2={target.x}
                          y2={target.y}
                          markerEnd={`url(#${marker}-${after})`}
                          strokeDasharray={
                            e.requirement === "optional" ? "8 6" : undefined
                          }
                        />
                      </g>
                    );
                  })}
                {data.nodes
                  .filter((n) => nodes.has(n.node_id))
                  .map((n) => {
                    const node = nodes.get(n.node_id)!,
                      point = data.positions.get(n.node_id)!;
                    const change = r.nodeChanges.find(
                      (c) => c.id === node.node_id,
                    );
                    return (
                      <g
                        key={n.node_id}
                        transform={`translate(${point.x},${point.y})`}
                        className={
                          change
                            ? "candidate-map-changed"
                            : "candidate-map-context"
                        }
                      >
                        <title>
                          {node.title}
                          {change ? ` · ${changeLabel(change)}` : ""}
                        </title>
                        <rect x="-82" y="-28" width="164" height="56" rx="12" />
                        <text textAnchor="middle" y="-2">
                          {node.title.length > 12
                            ? node.title.slice(0, 11) + "…"
                            : node.title}
                        </text>
                        <text
                          className="candidate-map-label"
                          textAnchor="middle"
                          y="18"
                        >
                          {change ? changeLabel(change) : "上下文"}
                        </text>
                      </g>
                    );
                  })}
              </svg>
            </figure>
          );
        })}
      </div>
      <p className="candidate-caption">
        高亮为变化，虚线为可选关系。完整先修分组见变更清单。
      </p>
    </>
  );
}
export default function CandidateReview({
  patch,
  review: r,
  onReviewUpdated,
}: {
  patch: GraphPatch;
  review: Review;
  onReviewUpdated?: (summary: CandidateReviewSummary) => void;
}) {
  const [tab, setTab] = useState(0),
    id = useId();
  useEffect(() => setTab(0), [patch.patch_id]);
  return (
    <section className="candidate-review" aria-label="候选变更审阅">
      <div className="candidate-version">
        <span>
          目标 v{patch.base_goal_version} · 地图 v{patch.base_graph_version}
        </span>
        <span>
          {patch.operations.length} 项操作 ·{" "}
          {patch.status === "proposed" ? "尚未生效" : "已处理"}
        </span>
      </div>
      <div className="candidate-status">
        <span>
          {patch.content_status === "mock"
            ? "模拟候选"
            : patch.content_status === "source_missing"
              ? "来源不足"
              : "附带来源"}
        </span>
        <span>结构{statusLabels[patch.validation.structural]}</span>
        <span>
          内容
          {patch.content_status === "mock"
            ? "模拟"
            : statusLabels[
                patch.review_summary?.status ?? patch.validation.semantic
              ]}
        </span>
      </div>
      {r.blockers.length > 0 && (
        <div className="candidate-blockers" role="status">
          {r.blockers.map((reason, i) => (
            <p key={i}>{reason}</p>
          ))}
          <small>这里只显示候选；接受仍需服务端校验。</small>
        </div>
      )}
      {r.comparable && (
        <div className="candidate-counts" aria-label="变更数量">
          {[
            ["新增节点", r.counts.added],
            ["修改节点", r.counts.updated],
            ["移除节点", r.counts.removed],
            ["新增关系", r.counts.edgesAdded],
            ["修改关系", r.counts.edgesUpdated],
            ["移除关系", r.counts.edgesRemoved],
          ].map(([label, value]) => (
            <div key={label}>
              <strong>{value}</strong>
              <span>{label}</span>
            </div>
          ))}
        </div>
      )}
      <RuleReviewPanel key={patch.patch_id} patchId={patch.patch_id} />
      <div
        className="candidate-tabs"
        role="tablist"
        aria-label="候选审阅内容"
        onKeyDown={(e) => {
          if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key))
            return;
          e.preventDefault();
          const next =
            e.key === "Home"
              ? 0
              : e.key === "End"
                ? tabs.length - 1
                : (tab + (e.key === "ArrowRight" ? 1 : -1) + tabs.length) %
                  tabs.length;
          setTab(next);
          e.currentTarget
            .querySelectorAll<HTMLButtonElement>("button")
            [next]?.focus();
        }}
      >
        {tabs.map((label, i) => (
          <button
            key={label}
            role="tab"
            id={`${id}-tab-${i}`}
            aria-controls={`${id}-panel`}
            aria-selected={tab === i}
            tabIndex={tab === i ? 0 : -1}
            onClick={() => setTab(i)}
          >
            {label}
          </button>
        ))}
      </div>
      <div
        className="candidate-review-body"
        role="tabpanel"
        id={`${id}-panel`}
        aria-labelledby={`${id}-tab-${tab}`}
        tabIndex={0}
      >
        {tab === 0 && (
          <>
            {!r.comparable ? (
              <p>无法按当前版本计算变化。原始操作保留在下方。</p>
            ) : (
              <>
                {r.nodeChanges.map((c) => (
                  <article className="candidate-change" key={c.id}>
                    <header>
                      <strong>{changeLabel(c)}节点</strong>
                      <code>{c.id}</code>
                    </header>
                    <div className="candidate-before-after">
                      <div>
                        <span>当前</span>
                        <NodeDetails node={c.before} />
                      </div>
                      <div>
                        <span>候选</span>
                        <NodeDetails node={c.after} />
                      </div>
                    </div>
                  </article>
                ))}
                {r.edgeChanges.map((c) => (
                  <article className="candidate-change" key={c.id}>
                    <header>
                      <strong>{changeLabel(c)}关系</strong>
                      <code>{c.id}</code>
                    </header>
                    {c.before && (
                      <p>当前：{edgeDescription(c.before, r.beforeNodes)}</p>
                    )}
                    {c.after && (
                      <p>候选：{edgeDescription(c.after, r.afterNodes)}</p>
                    )}
                    <small>
                      引用：
                      {(c.after ?? c.before)?.evidence_refs.join("、") ||
                        "无来源引用"}
                    </small>
                  </article>
                ))}
                {!r.nodeChanges.length && !r.edgeChanges.length && (
                  <p>操作执行前后的节点与关系没有净变化。</p>
                )}
              </>
            )}
            <details className="candidate-raw">
              <summary>原始操作顺序（{patch.operations.length}）</summary>
              <ol>
                {patch.operations.map((op, i) => (
                  <li key={i}>
                    {
                      {
                        add_node: "添加节点",
                        update_node: "修改节点",
                        remove_node: "移除节点",
                        add_edge: "添加关系",
                        remove_edge: "移除关系",
                      }[op.op]
                    }{" "}
                    ·{" "}
                    {"value" in op
                      ? "title" in op.value
                        ? op.value.title
                        : edgeDescription(op.value, r.afterNodes)
                      : "node_id" in op
                        ? op.node_id
                        : op.edge_id}
                  </li>
                ))}
              </ol>
            </details>
          </>
        )}
        {tab === 1 && <MapComparison review={r} />}
        {tab === 2 && (
          <>
            <div className="candidate-record-summary">
              <strong>本目标 {r.records.length} 条历史学习记录</strong>
              <p>图变更不删除这些记录；新增或细分节点不自动继承掌握状态。</p>
            </div>
            {!r.comparable ? (
              <p>版本不一致，无法判断具体影响。</p>
            ) : (
              <>
                {r.impacted.map((c) => (
                  <article className="candidate-change" key={c.id}>
                    <strong>
                      {c.before?.title} · {c.records.length} 条历史记录
                    </strong>
                    <p>{c.reason}</p>
                    <small>记录条数包含旧更正记录，不是掌握数量。</small>
                  </article>
                ))}
                {!r.impacted.length && <p>没有已有节点被移除或改变范围。</p>}
              </>
            )}
            <p>未对齐节点的记录：{r.unaligned.length} 条，继续保留原归属。</p>
            {patch.orphaned_node_ids.length > 0 && (
              <p>
                候选标记待处理节点：
                {patch.orphaned_node_ids
                  .map((node) => nodeTitle(r.beforeNodes, node))
                  .join("、")}
              </p>
            )}
            {patch.node_mappings.map((m, i) => (
              <article className="candidate-change" key={i}>
                <strong>节点映射提案</strong>
                <p>
                  {m.old_goal_id} / {m.old_node_id} → {m.new_node_id} ·{" "}
                  {
                    { equivalent: "等价", refines: "细分", related: "相关" }[
                      m.relation
                    ]
                  }
                </p>
                <small>不自动迁移证据或学习记录。</small>
              </article>
            ))}
          </>
        )}
        {tab === 3 && (
          <>
            {patch.review_summary && (
              <section className="candidate-change" aria-label="独立复核摘要">
                <strong>
                  独立复核：{statusLabels[patch.review_summary.status]}
                </strong>
                <p>
                  {patch.review_summary.binding_valid
                    ? "当前候选绑定有效"
                    : "当前候选绑定无效"}
                  {patch.review_summary.authorized_for_publication === true
                    ? " · 允许发布"
                    : " · 仍需复核通过"}
                </p>
                <small>
                  {
                    {
                      human: "独立人工",
                      independent_model: "独立模型",
                      rule: "规则检查",
                      simulated: "模拟检查",
                      unconfigured: "未配置复核者",
                    }[patch.review_summary.reviewer_kind]
                  }
                </small>
                <p>
                  通过 {patch.review_summary.checks.passed} · 未通过{" "}
                  {patch.review_summary.checks.failed} · 待复核{" "}
                  {patch.review_summary.checks.pending}
                </p>
                {patch.review_summary.checked_at && (
                  <small>
                    检查时间：
                    {new Date(patch.review_summary.checked_at).toLocaleString()}
                  </small>
                )}
              </section>
            )}
            {patch.review_summary?.can_review &&
              patch.status === "proposed" && (
                <HumanReviewPanel
                  patchId={patch.patch_id}
                  onUpdated={onReviewUpdated}
                />
              )}
            <p className="candidate-caption">
              链接可访问性与内容复核分别记录；有链接不代表关系已经核验。
            </p>
            {[...patch.warnings, ...patch.validation.issues].map((w, i) => (
              <p className="candidate-warning" key={i}>
                {w}
              </p>
            ))}
            {r.sources.map((source) => (
              <article className="candidate-change" key={source.source_id}>
                <header>
                  <strong>{source.title}</strong>
                  <span>
                    {
                      {
                        unverified: "未检查访问性",
                        reachable: "可访问",
                        unreachable: "不可访问",
                      }[source.verification_status]
                    }
                  </span>
                </header>
                <small>
                  来源标识：{source.source_id} ·{" "}
                  {patch.sources.some((s) => s.source_id === source.source_id)
                    ? "本次候选"
                    : "当前地图"}
                </small>
                {safeSourceUrl(source.url) ? (
                  <a
                    href={safeSourceUrl(source.url)!}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    {source.url}
                  </a>
                ) : (
                  <p>链接格式不可打开：{source.url}</p>
                )}
                <small>检查时间：{source.checked_at || "未记录"}</small>
              </article>
            ))}
            {!r.sources.length && <p>没有来源条目。</p>}
            {r.unresolvedRefs.length > 0 && (
              <p>
                未匹配到来源条目的引用：{r.unresolvedRefs.join("、")}
                。其他证据仍需独立复核。
              </p>
            )}
            {patch.source_versions.map((v, i) => (
              <p key={i}>
                引用目标 {v.goal_id} · 目标 v{v.goal_version} / 地图 v
                {v.graph_version}
              </p>
            ))}
          </>
        )}
      </div>
    </section>
  );
}
