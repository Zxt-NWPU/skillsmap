import type { ThemeDefinition } from "../theme-types";
import "./tokens.css";
import "./styles.css";
import "./planets.css";
export default {
  id: "cosmos",
  label: "粒子星系",
  order: 30,
  base: "game",
  colorScheme: "dark",
  backdrop: "particle-galaxy",
  nodeIcons: "glyph",
  relations: {
    prerequisite: "#66dfff",
    composition: "#9bb0ea",
    application: "#a28fff",
  },
  edgeLabel: { text: "#d6deed", background: "#0b101b" },
  minimapMask: "rgba(5,6,9,.8)",
} satisfies ThemeDefinition;
