import type { ThemeDefinition } from "../theme-types";
import "./tokens.css";
export default {
  id: "water",
  label: "浅绿水面",
  order: 10,
  base: "water",
  layout: "atlas",
  colorScheme: "light",
  relations: {
    prerequisite: "#6b9574",
    composition: "#ad9765",
    application: "#9b89af",
  },
  edgeLabel: { text: "#476b50", background: "#f2faed" },
  minimapMask: "rgba(224,244,232,.65)",
} satisfies ThemeDefinition;
