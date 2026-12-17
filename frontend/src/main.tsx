import { useState } from "react";
import { createRoot } from "react-dom/client";
import { api, mode } from "./services/client";
import { scenario } from "./mocks/scenario";
import { Assignments } from "./components/Assignments";
import type { components } from "./types/api";
import "./style.css";

function Workspace() {
  const [plan, setPlan] = useState<components["schemas"]["Plan"]>();
  const [status, setStatus] = useState("Ready");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function run() {
    setBusy(true);
    setPlan(undefined);
    setError("");
    try {
      setStatus("Creating event");
      const event = await api.createEvent();
      const saved = await api.saveScenario(event.eventId, { eventVersion: event.version, scenario });
      let job = await api.optimize(event.eventId, { eventVersion: saved.version, mode: "INITIAL" });
      const deadline = Date.now() + 180_000;
      while (job.status === "QUEUED" || job.status === "RUNNING") {
        setStatus(`${job.jobId} · ${job.status}`);
        if (Date.now() > deadline) throw new Error("Polling timed out. The job may still be running.");
        await new Promise(resolve => setTimeout(resolve, 500));
        job = await api.getJob(job.jobId);
      }
      if (job.status === "FAILED" || !job.planId) throw new Error(job.error?.message ?? "Job ended without a plan reference.");
      setPlan(await api.getPlan(job.planId));
      setStatus(`${job.jobId} · ${job.status}`);
    } catch (cause) {
      setStatus("Request interrupted");
      setError(cause instanceof Error ? cause.message : "Request failed.");
    } finally {
      setBusy(false);
    }
  }
  return <>
    <header><div className="bar"><span className="brand">ReSeat</span><span className="mode">{mode === "mock" ? "Mock mode" : "Real API"}</span></div></header>
    <main>
      <h1>Seating workspace</h1>
      <section className="scenario">
        <p className="eyebrow">Separation fixture</p>
        <h2>Two guests, two tables</h2>
        <p>Seat Guest A and Guest B at different tables. Each table has one place.</p>
        <button onClick={run} disabled={busy}>{busy ? "Running…" : "Run seating workflow"}</button>
        <p role="status" aria-live="polite" className="status">{status}</p>
        {error && <p role="alert">{error}</p>}
      </section>
      {plan && <Assignments plan={plan} />}
    </main>
  </>;
}

createRoot(document.getElementById("root")!).render(<Workspace />);
