import { token } from "./auth";
import { mockApi } from "./mock";
import { realApi } from "./real";

export const mode = import.meta.env.VITE_API_MODE ?? "mock";
if (!["mock", "real"].includes(mode)) throw new Error("VITE_API_MODE must be mock or real.");
export const api = mode === "mock" ? mockApi : realApi(import.meta.env.VITE_API_BASE_URL ?? "/api", token);
