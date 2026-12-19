import type { components } from "../types/api";

type Schema = components["schemas"];
export class ApiError extends Error {
  status: number;
  constructor(status:number, message:string) {
    super(message);
    this.status = status;
  }
}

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
      const hint: Record<number,string> = {
        401:"Sign in again.", 403:"Access denied.", 404:"Resource or published seating unavailable.",
        409:"Conflict. Keep this draft for comparison. Event reload is unavailable."
      };
      throw new ApiError(response.status, [
        "HTTP " + response.status, detail?.code, hint[response.status], detail?.message, detail?.path
      ].filter(Boolean).join(" · "));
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
    linkAttendee: (eventId:string, data:Schema["AttendeeLinkRequest"]) =>
      request<Schema["AttendeeLink"]>(`/events/${id(eventId)}/attendee-links`, "PUT", data),
    getSeating: (eventId:string) =>
      request<Schema["SeatingResponse"]>(`/events/${id(eventId)}/seating`),
    explain: (planId:string, guestId:string) =>
      request<Schema["MoveExplanation"]>(`/plans/${id(planId)}/move-explanation?guestId=${id(guestId)}`),
    publishPlan: (planId: string, data: Schema["PublishRequest"]) =>
      request<Schema["Event"]>(`/plans/${id(planId)}/publish`, "POST", data),
  };
}
