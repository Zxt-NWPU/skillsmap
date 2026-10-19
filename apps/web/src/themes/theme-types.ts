export type ThemeBase = "game" | "water" | "galaxy";
export type ThemeDefinition = {
  /** Stable kebab-case identity. Never rename a published theme. */
  id: string;
  label: string;
  order: number;
  base: ThemeBase;
  colorScheme: "light" | "dark";
  /** Page geometry is independent from the visual skin. */
  layout?: "atlas" | "workbench";
  backdrop?: "stars" | "water" | "particle-galaxy" | "knowledge-field";
  nodeIcons?: "game" | "glyph";
  relations: {
    prerequisite: string;
    composition: string;
    application: string;
  };
  edgeLabel: { text: string; background: string };
  minimapMask: string;
};

export const resolveThemeLayout = (theme: ThemeDefinition) =>
  theme.layout ?? (theme.base === "game" ? "atlas" : "workbench");
