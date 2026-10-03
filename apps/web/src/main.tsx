import React from "react";
import { createRoot } from "react-dom/client";
import { ReactFlowProvider } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import "./styles/base.css";
import "./styles/water-theme.css";
import "./styles/refinements.css";
import App from "./app/App";
import ThemeProvider from "./app/ThemeProvider";
import "./styles/themes.css";
import "./styles/game-atlas.css";

createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <ThemeProvider>
      <ReactFlowProvider>
        <App />
      </ReactFlowProvider>
    </ThemeProvider>
  </React.StrictMode>,
);
