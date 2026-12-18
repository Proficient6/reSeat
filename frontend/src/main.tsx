import { useState } from "react";
import { createRoot } from "react-dom/client";
import { api, mode } from "./services/client";
import { scenario as example } from "./mocks/scenario";
import { Assignments } from "./components/Assignments";
import type { components } from "./types/api";
import "./style.css";
import { Portal } from "./Portal";

function Workspace() {
  const [plan, setPlan] = useState<components["schemas"]["Plan"]>();
  const [status, setStatus] = useState("Ready");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [scenario, setScenario] = useState(example);
  const [tab, setTab] = useState("Guests");
  const { guests, tables } = scenario;
  const confirmed = guests.filter(g => g.rsvpStatus === "CONFIRMED").length;
  const seats = tables.reduce((sum,t) => sum + (t.active ? t.capacity : 0), 0);

  function edit(next: typeof scenario) {
    setScenario(next);
    setPlan(undefined);
    setError("");
    setStatus("Ready");
  }

  function add() {
    if (tab === "Guests") {
      const id = "G" + (guests.length + 1);
      edit({ ...scenario, guests: [...guests, { id, name: "Guest " + id,
        rsvpStatus: "PENDING", requiresAccessibleSeat: false, preferences: [] }] });
    } else {
      edit({ ...scenario, tables: [...tables, { id: "T" + (tables.length + 1),
        capacity: 6, active: true, accessibleSlots: 0, tags: [], x: 100 * (tables.length + 1), y: 60 }] });
    }
  }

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
    <header><div className="bar"><strong><i/>ReSeat</strong>{mode === "mock" && <a href="./">Demo dashboard</a>}<span className="badge">{mode === "mock" ? "Mock mode" : "Real API"}</span></div></header>
    <main>
      <form onSubmit={e => { e.preventDefault(); run(); }}>
        <div className="bar title">
          <div><small>EVENT PLANNING</small><h1>Seating workspace</h1></div>
          <button className="primary" disabled={busy}>{busy ? "Running…" : "Run seating workflow"} →</button>
        </div>
        <div className="layout">
          <section>
            <div className="bar">
              <nav>{["Guests","Tables"].map(label => <button type="button" key={label}
                aria-pressed={tab === label} onClick={() => setTab(label)}>{label} {label === "Guests" ? guests.length : tables.length}</button>)}</nav>
              <button type="button" disabled={busy} onClick={add}>＋ Add {tab === "Guests" ? "guest" : "table"}</button>
            </div>
            <fieldset disabled={busy} hidden={tab !== "Guests"}>
              {guests.map((g) => {
                const update = (patch: Partial<typeof g>) => edit({...scenario,
                  guests: guests.map(item => item === g ? {...g,...patch} : item)});
                return <div className="row" key={g.id}>
                  <b>{g.id}</b>
                  <label>Name<input required pattern=".*\S.*" value={g.name} onChange={e => update({name:e.target.value})}/></label>
                  <label>RSVP<select value={g.rsvpStatus} onChange={e => update({rsvpStatus:e.target.value as typeof g.rsvpStatus})}>
                    <option value="CONFIRMED">Confirmed</option><option value="PENDING">Pending</option><option value="CANCELLED">Cancelled</option>
                  </select></label>
                  <label><input type="checkbox" checked={g.requiresAccessibleSeat} onChange={e => update({requiresAccessibleSeat:e.target.checked})}/> Accessible seat</label>
                </div>
              })}
            </fieldset>
            <fieldset disabled={busy} hidden={tab !== "Tables"}>
              {tables.map(t => {
                const update = (patch: Partial<typeof t>) => edit({...scenario,
                  tables: tables.map(item => item === t ? {...t,...patch} : item)});
                return <div className="row" key={t.id}>
                  <b>{t.id}</b>
                  <label>Seats<input type="number" required min="1" value={t.capacity || ""} onChange={e => update({capacity:Number(e.target.value)})}/></label>
                  <label>Accessible<input type="number" required min="0" max={t.capacity} value={Number.isNaN(t.accessibleSlots) ? "" : t.accessibleSlots} onChange={e => update({accessibleSlots:e.target.valueAsNumber})}/></label>
                  <label><input type="checkbox" checked={t.active} onChange={e => update({active:e.target.checked})}/> Active</label>
                </div>
              })}
            </fieldset>
            <p className="rule"><strong>Hard rule</strong> · Seat A and B apart when both are confirmed.</p>
          </section>
          <section>
            <h2>Table overview</h2>
            <p>{confirmed} confirmed · {seats} active seats</p>
            <div className="floor">{tables.map(t => {
              const count = plan?.result.assignments.filter(a => a.tableId === t.id).length;
              return <div key={t.id} className={t.active ? "desk" : "desk closed"}>
                <strong>{t.id}</strong>{!t.active ? "Closed" : count === undefined ? t.capacity + (t.capacity === 1 ? " seat" : " seats") : count + " / " + t.capacity}
              </div>
            })}</div>
            <p role="status">{status}</p>
            {error && <p role="alert">{error}</p>}
          </section>
        </div>
        <footer>{mode === "mock" && "Mock results are available only for recorded examples. "}
          <button type="button" disabled={busy} onClick={() => edit(example)}>Restore example</button>
        </footer>
      </form>
      {plan && <Assignments plan={plan} />}
    </main>
  </>;
}

createRoot(document.getElementById("root")!).render(mode === "mock" && !new URLSearchParams(location.search).has("workspace") ? <Portal /> : <Workspace />);
