import type { components } from "../types/api";
type S = components["schemas"];

export function verified(plan:S["Plan"]) {
  const r = plan.result;
  return r.source === "SOLVER" && r.verification === "VERIFIED" &&
    r.metrics.hardViolations === 0 && (r.status === "OPTIMAL" || r.status === "FEASIBLE");
}

export function publishable(plan:S["Plan"], event:S["Event"], stale:boolean) {
  return !stale && verified(plan) && event.eventId === plan.eventId &&
    event.version === plan.eventVersion && event.publishedPlanId !== plan.planId;
}

export async function optimize(api:Pick<ReturnType<typeof import("./http").httpClient>,"optimize"|"getJob"|"getPlan">,
  event:S["Event"], report:(status:string)=>void, previous?:S["Plan"]) {
  const {eventId,version:eventVersion} = event;
  if (previous && (!verified(previous) || previous.eventId !== eventId || previous.eventVersion >= eventVersion))
    throw new Error("Repair requires a verified earlier plan of this event.");
  let job = await api.optimize(eventId, previous ?
    {eventVersion,mode:"REPAIR",previousPlanId:previous.planId} : {eventVersion,mode:"INITIAL"});
  const {jobId} = job;
  const deadline = Date.now() + 180_000;
  for (;;) {
    if (job.jobId !== jobId || job.eventId !== eventId || job.eventVersion !== eventVersion)
      throw new Error("Job does not match the submitted revision.");
    report(jobId + " · " + job.status);
    if (job.status === "FAILED") throw new Error("Service failure · " + (job.error?.message ?? jobId));
    if (job.status === "SUCCEEDED") break;
    if (Date.now() >= deadline) throw new Error("Polling stopped. Job " + jobId + " may still be running.");
    await new Promise(resolve => setTimeout(resolve, 750));
    job = await api.getJob(jobId);
  }
  if (!job.planId) throw new Error("Missing plan reference.");
  const plan = await api.getPlan(job.planId);
  if (plan.eventId !== eventId || plan.eventVersion !== eventVersion || plan.planId !== job.planId)
    throw new Error("Plan does not match the submitted revision.");
  return plan;
}
