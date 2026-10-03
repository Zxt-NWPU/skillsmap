import type { ThemeDefinition } from "../theme-types";
import "./tokens.css";
export default {
  id: "galaxy",
  label: "知识星空",
  order: 20,
  base: "galaxy",
  layout: "atlas",
  colorScheme: "dark",
  relations: {
    prerequisite: "#b4a1e0",
    composition: "#829eca",
    application: "#7fc1b8",
  },
  edgeLabel: { text: "#dcd0f5", background: "#19213c" },
  minimapMask: "rgba(16,22,43,.8)",
} satisfies ThemeDefinition;
