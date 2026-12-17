import type { components } from "../types/api";

type Schema = components["schemas"];
type HeadersProvider = () => Promise<Record<string, string>>;

export function httpClient(baseUrl: string, source: Schema["Job"]["source"], headers?: HeadersProvider) {
  async function request<T>(path: string, method = "GET", body?: unknown): Promise<T> {
    const response = await fetch(baseUrl.replace(/\/$/, "") + path, {
      method,
      headers: { ...(body === undefined ? {} : { "Content-Type": "application/json" }), ...await headers?.() },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (!response.ok) {
      const detail = await response.json().catch(() => null) as Schema["Error"] | null;
      throw new Error(detail?.message ?? `Request failed (HTTP ${response.status}).`);
    }
    return response.json() as Promise<T>;
  }

  function requireSource(actual: string) {
    if (actual !== source) throw new Error(`Expected ${source} response, received ${actual}.`);
  }
  const id = encodeURIComponent;
  return {
    createEvent: () => request<Schema["Event"]>("/events", "POST", {}),
    saveScenario: (eventId: string, data: Schema["SaveScenario"]) =>
      request<Schema["Event"]>(`/events/${id(eventId)}/scenario`, "PUT", data),
    parseConstraints: (eventId: string, data: Schema["ParseRequest"]) =>
      request<Schema["ParseResponse"]>(`/events/${id(eventId)}/constraints/parse`, "POST", data),
    async optimize(eventId: string, data: Schema["OptimizationRequest"]) {
      const job = await request<Schema["Job"]>(`/events/${id(eventId)}/optimize`, "POST", data);
      requireSource(job.source);
      return job;
    },
    async getJob(jobId: string) {
      const job = await request<Schema["Job"]>(`/jobs/${id(jobId)}`);
      requireSource(job.source);
      return job;
    },
    async getPlan(planId: string) {
      const plan = await request<Schema["Plan"]>(`/plans/${id(planId)}`);
      requireSource(plan.result.source);
      return plan;
    },
    publishPlan: (planId: string, data: Schema["PublishRequest"]) =>
      request<Schema["Event"]>(`/plans/${id(planId)}/publish`, "POST", data),
  };
}
