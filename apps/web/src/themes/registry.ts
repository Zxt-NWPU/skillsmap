import type { ThemeDefinition } from "./theme-types";
export type Theme = string;
const modules = import.meta.glob<{ default: ThemeDefinition }>("./*/theme.ts", {
  eager: true,
});
const ids = new Set<string>();
export const themes = Object.entries(modules)
  .map(([path, { default: definition }]) => {
    const folder = path.split("/")[1];
    if (
      !definition ||
      !/^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$/.test(definition.id) ||
      folder !== definition.id ||
      ids.has(definition.id) ||
      !definition.label ||
      !Number.isFinite(definition.order) ||
      !["game", "water", "galaxy"].includes(definition.base) ||
      !["light", "dark"].includes(definition.colorScheme) ||
      (definition.layout !== undefined &&
        !["atlas", "workbench"].includes(definition.layout)) ||
      (definition.backdrop !== undefined &&
        !["stars", "water", "particle-galaxy", "knowledge-field"].includes(definition.backdrop)) ||
      (definition.nodeIcons !== undefined &&
        !["game", "glyph"].includes(definition.nodeIcons)) ||
      !definition.relations?.prerequisite ||
      !definition.relations?.composition ||
      !definition.relations?.application ||
      !definition.edgeLabel?.text ||
      !definition.edgeLabel?.background ||
      !definition.minimapMask
    )
      throw new Error(`Invalid theme manifest: ${path}`);
    ids.add(definition.id);
    return definition;
  })
  .sort((a, b) => a.order - b.order || a.id.localeCompare(b.id));
export const DEFAULT_THEME = "lumen";
if (!ids.has(DEFAULT_THEME))
  throw new Error(`The default theme is required: ${DEFAULT_THEME}`);
export const isTheme = (value: unknown): value is Theme =>
  typeof value === "string" && ids.has(value);
export const getTheme = (id: Theme): ThemeDefinition =>
  themes.find((theme) => theme.id === id) ??
  themes.find((theme) => theme.id === DEFAULT_THEME)!;
