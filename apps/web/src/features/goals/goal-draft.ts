import type { GoalDraft } from "../../../../../packages/contracts/api/contracts";

export const draftFields = [
  { path: "title", label: "学习目标" },
  { path: "domain", label: "目标领域" },
  { path: "purpose", label: "目标用途" },
  { path: "current_level", label: "已有基础" },
  { path: "boundary.included_topics", label: "包含的内容" },
  { path: "boundary.excluded_topics", label: "暂不学习的内容" },
  { path: "boundary.target_depth", label: "希望达到的深度" },
  { path: "boundary.notes", label: "完成标准与边界备注" },
  { path: "explanation_preference", label: "讲解偏好" },
] as const;
export type DraftPath = (typeof draftFields)[number]["path"];
export function fieldValue(
  draft: GoalDraft,
  path: DraftPath,
): string | string[] | undefined {
  return path.startsWith("boundary.")
    ? draft.boundary?.[
        path.slice(9) as keyof NonNullable<GoalDraft["boundary"]>
      ]
    : draft[path as keyof Omit<GoalDraft, "boundary">];
}
export const sameDraft = (a: GoalDraft, b: GoalDraft) =>
  draftFields.every(
    ({ path }) =>
      JSON.stringify(fieldValue(a, path)) ===
      JSON.stringify(fieldValue(b, path)),
  );
export function draftChanges(current: GoalDraft, proposed: GoalDraft) {
  return draftFields.filter(
    ({ path }) =>
      fieldValue(proposed, path) !== undefined &&
      JSON.stringify(fieldValue(current, path)) !==
        JSON.stringify(fieldValue(proposed, path)),
  );
}
export function adoptFields(
  current: GoalDraft,
  proposed: GoalDraft,
  paths: DraftPath[],
): GoalDraft {
  const next = structuredClone(current);
  for (const { path } of draftFields) {
    if (!paths.includes(path)) continue;
    const value = fieldValue(proposed, path);
    if (value === undefined) continue;
    if (path.startsWith("boundary.")) {
      next.boundary = {
        ...next.boundary,
        [path.slice(9)]: structuredClone(value),
      };
    } else Object.assign(next, { [path]: structuredClone(value) });
  }
  return next;
}
export function displayField(
  value: string | string[] | undefined,
  path: DraftPath,
) {
  if (value === undefined) return "尚未填写";
  if (Array.isArray(value)) return value.join("、") || "无";
  if (path !== "boundary.target_depth") return value || "已清空";
  return (
    (
      {
        basic: "理解基础",
        application: "能够应用",
        deep: "深入原理",
        unspecified: "暂不确定",
      } as Record<string, string>
    )[value] ??
    (value || "已清空")
  );
}
