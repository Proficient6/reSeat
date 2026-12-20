import { useEffect, useState, type ReactNode } from "react";
import { session, signIn, signOut } from "./services/auth";
import { api } from "./services/client";
import { verified } from "./services/workflow";
import type { components } from "./types/api";
import "./portal.css";

type Seating = components["schemas"]["SeatingResponse"];
type Plan = components["schemas"]["Plan"];

function initialEvent() {
  return new URLSearchParams(location.search).get("event") ?? import.meta.env.VITE_DEFAULT_EVENT_ID ?? "";
}

function ReceptionTables({plan}:{plan:Plan}) {
  const [selected, select] = useState("");
  const guestsByTable = new Map<string, string[]>();
  for (const {guestId, tableId} of plan.result.assignments) {
    const guests = guestsByTable.get(tableId);
    if (guests) guests.push(guestId);
    else guestsByTable.set(tableId, [guestId]);
  }
  const tables = [...guestsByTable.keys()].sort();
  const focus = guestsByTable.has(selected) ? selected : tables[0];
  return <>
    <div className="bar title">
      <div><small>ORGANIZER</small><h1>Reception seating</h1></div>
      <div className="stats">
        <div><strong>{plan.result.assignments.length}</strong>Seated guests</div>
        <div><strong>{tables.length}</strong>Occupied tables</div>
      </div>
    </div>
    <div className="layout">
      <section>
        <div className="bar"><h2>Reception tables</h2><span className="pill">Published · Revision {plan.eventVersion}</span></div>
        {tables.length > 0 ? <div className="venue live-tables">{tables.map(id =>
          <button type="button" className="desk" key={id} aria-label={"Table "+id} aria-pressed={focus === id} onClick={() => select(id)}>
            <strong>{id}</strong><span>{guestsByTable.get(id)!.length} seated</span>
          </button>
        )}</div> : <p>No guests are seated in this plan.</p>}
        <p>{plan.result.source} · {plan.result.status} · {plan.result.verification}</p>
      </section>
      {focus && <section aria-live="polite"><h2>Table {focus}</h2>
        <ul>{guestsByTable.get(focus)!.map(id => <li className="row" key={id}>Guest {id}</li>)}</ul>
      </section>}
    </div>
  </>;
}

export function Live({children}:{children:ReactNode}) {
  const [subject,setSubject] = useState("");
  const [eventId,setEventId] = useState<string>(initialEvent);
  const [seating,setSeating] = useState<Seating>();
  const [error,setError] = useState("");
  const [busy,setBusy] = useState(true);
  const [editing,setEditing] = useState(false);

  async function action(task:()=>Promise<void>) {
    setBusy(true);
    setError("");
    try { await task(); }
    catch (err) { setError(err instanceof Error ? err.message : String(err)); }
    finally { setBusy(false); }
  }

  async function read(id:string) {
    setSeating(undefined);
    const value = await api.getSeating(id);
    if (value.role === "ORGANIZER" ? value.plan.eventId !== id || !verified(value.plan)
      : value.role !== "ATTENDEE" || value.eventId !== id) throw new Error("Unexpected seating response.");
    setSeating(value);
  }

  useEffect(() => {
    void action(async () => {
      const result = await session();
      const id = result.eventId ?? initialEvent();
      setSubject(result.subject);
      setEventId(id);
      if (result.subject && id) await read(id);
    });
  }, []);

  return <>
    <div className="portal reception">
      <header><div className="bar"><strong><i/>ReSeat</strong>
        <nav aria-label="Session"><span className="badge">Real API</span>
          {subject && <button disabled={busy} onClick={() => action(signOut)}>Sign out</button>}
        </nav>
      </div></header>
      <main>
        {seating?.role === "ORGANIZER" ? <ReceptionTables key={seating.plan.planId} plan={seating.plan}/> :
          <div className="bar title"><div><small>WEDDING RECEPTION</small><h1>{seating ? "Your reception seat" : "Reception seating"}</h1></div>
            {seating?.role === "ATTENDEE" && <div className="ticket"><small>YOUR ASSIGNMENT</small>
              <h2>Table {seating.tableId}</h2><span>Guest {seating.guestId}</span></div>}
          </div>}
        <section><h2>{subject ? "Find published seating" : "Open your reception"}</h2>
          <form className="bar" onSubmit={e => {
            e.preventDefault();
            void action(() => subject ? read(eventId) : signIn(eventId));
          }}>
            <label>Event ID<input required={!!subject} pattern="[A-Za-z0-9_\-]+" value={eventId} disabled={busy}
              onChange={e => {setEventId(e.target.value); setSeating(undefined); setError("");}}/></label>
            <button className="primary" disabled={busy}>{subject ? "View published seating" : "Sign in"}</button>
          </form>
          {busy && <p role="status">Connecting…</p>}
          {error && <p role="alert">{error}</p>}
        </section>
        {subject && <footer><details><summary>Attendee linking ID</summary><code>{subject}</code></details>
          <button type="button" onClick={() => setEditing(!editing)}>{editing ? "Hide workspace" : "Organize a new event"}</button></footer>}
      </main>
    </div>
    {subject && <div hidden={!editing}>{children}</div>}
  </>;
}
