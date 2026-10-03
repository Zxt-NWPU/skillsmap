import type { ThemeDefinition } from "../theme-types";
import "./tokens.css";
export default {
  id: "game",
  label: "游戏天赋图",
  order: 0,
  base: "game",
  colorScheme: "dark",
  relations: {
    prerequisite: "#bd9d61",
    composition: "#7b947e",
    application: "#839c8d",
  },
  edgeLabel: { text: "#d9c9a6", background: "#1c2822" },
  minimapMask: "rgba(18,27,23,.8)",
} satisfies ThemeDefinition;
