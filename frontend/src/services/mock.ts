import { httpClient } from "./http";

// Vite forwards these requests to the single Python fixture service.
export const mockApi = httpClient("/mock-api", "MOCK");
