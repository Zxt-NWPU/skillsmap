import type { ThemeDefinition } from "../theme-types";
import "./tokens.css";
export default {
  id: "galaxy",
  label: "知识星空",
  order: 20,
  base: "galaxy",
  colorScheme: "dark",
  relations: {
    prerequisite: "#b4a1e0",
    composition: "#829eca",
    application: "#7fc1b8",
  },
  edgeLabel: { text: "#d9c9a6", background: "#1c2822" },
  minimapMask: "rgba(18,27,23,.8)",
} satisfies ThemeDefinition;
