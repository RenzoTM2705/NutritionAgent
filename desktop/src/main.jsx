import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import { ConfirmarProvider } from "./ui.jsx";
import "./styles.css";
import { instalarPuenteDev } from "./devBridge.js";

instalarPuenteDev();

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <ConfirmarProvider>
      <App />
    </ConfirmarProvider>
  </React.StrictMode>,
);
