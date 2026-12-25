import "@fontsource-variable/newsreader/opsz.css";
import "@fontsource-variable/figtree";
import "@fontsource/tiro-devanagari-hindi/devanagari-400.css";
import "@fontsource-variable/anek-devanagari";
import "./styles.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { Crash } from "./Crash";

createRoot(document.getElementById("root")!).render(<StrictMode><Crash><App /></Crash></StrictMode>);
