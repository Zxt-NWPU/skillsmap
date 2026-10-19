import type { ThemeDefinition } from "../theme-types";
import "./tokens.css";
import "./styles.css";

export default {
  id: "lumen",
  label: "光迹 · 知识剧场",
  order: 12,
  base: "game",
  layout: "atlas",
  colorScheme: "dark",
  backdrop: "knowledge-field",
  nodeIcons: "glyph",
  relations: {
    prerequisite: "#e0bc83",
    composition: "#91bfcb",
    application: "#b6b3da",
  },
  edgeLabel: { text: "#d6e2e7", background: "#162938" },
  minimapMask: "rgba(17,30,43,.85)",
} satisfies ThemeDefinition;
