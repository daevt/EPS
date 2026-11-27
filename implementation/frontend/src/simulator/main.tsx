import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "../index.css";
import { SimulatorPage } from "./SimulatorPage";

// Separate bundle: must not import EPS auth or API modules (research.md R13).
const root = document.getElementById("root");
if (root) {
  createRoot(root).render(
    <StrictMode>
      <SimulatorPage />
    </StrictMode>,
  );
}
