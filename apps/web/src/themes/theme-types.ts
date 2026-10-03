export type ThemeBase = "game" | "water" | "galaxy";
export type ThemeDefinition = {
  /** Stable kebab-case identity. Never rename a published theme. */
  id: string;
  label: string;
  order: number;
  base: ThemeBase;
  colorScheme: "light" | "dark";
  backdrop?: "stars" | "water" | "particle-galaxy";
  nodeIcons?: "game" | "glyph";
  relations: {
    prerequisite: string;
    composition: string;
    application: string;
  };
  edgeLabel: { text: string; background: string };
  minimapMask: string;
};
