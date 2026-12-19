import { useEffect, useState, type ReactNode } from "react";
import { session, signIn, signOut } from "./services/auth";
import { api } from "./services/client";
import { verified } from "./services/workflow";
import { Assignments } from "./components/Assignments";
import type { components } from "./types/api";

export function Live({children}:{children:ReactNode}) {
  const [subject,setSubject] = useState("");
  const [eventId,setEventId] = useState(new URLSearchParams(location.search).get("event") ?? "");
  const [seating,setSeating] = useState<components["schemas"]["SeatingResponse"]>();
  const [error,setError] = useState("");
  const [busy,setBusy] = useState(true);
  const [editing,setEditing] = useState(false);
  async function action(task:()=>Promise<void>) {
    setBusy(true);
    setError("");
    try { await task(); }
    catch (err) { setError(String(err)); }
    finally { setBusy(false); }
  }
  useEffect(() => {
    void action(async () => {
      const result = await session();
      setSubject(result.subject);
      if (result.eventId) setEventId(result.eventId);
    });
  },[]);
  async function read() {
    setSeating(undefined);
    const value = await api.getSeating(eventId);
    if (value.role === "ORGANIZER" ? value.plan.eventId !== eventId || !verified(value.plan)
      : value.role !== "ATTENDEE" || value.eventId !== eventId) throw new Error("Unexpected seating response.");
    setSeating(value);
  }
  return <>
    <header><div className="bar"><strong><i/>ReSeat</strong><span className="badge">Real API</span>
      <nav>
        <button disabled={busy} onClick={() => action(() => signIn(eventId))}>{subject ? "Sign in again" : "Sign in"}</button>
        {subject && <button disabled={busy} onClick={() => action(signOut)}>Sign out</button>}
      </nav>
    </div></header>
    <main className="live">
      {error && <p role="alert">{error}</p>}
      {busy && <p role="status">Connecting…</p>}
      {!subject ? <section><h1>Welcome to ReSeat</h1><p>Sign in with Cognito to find your seat or organize a new event.</p></section> :
        <>
          <section>
            <p>Your Cognito subject for attendee linking · {subject}</p>
            <form className="bar" onSubmit={e => { e.preventDefault(); action(read); }}>
              <label>Event ID<input required pattern="[A-Za-z0-9_\-]+" value={eventId} disabled={busy}
                onChange={e => {setEventId(e.target.value); setSeating(undefined);}}/></label>
              <button className="primary" disabled={busy}>View published seating</button>
              <button type="button" onClick={() => setEditing(!editing)}>{editing ? "Hide workspace" : "Organize a new event"}</button>
            </form>
          </section>
          {seating?.role === "ATTENDEE" && <section><small>PUBLISHED · ATTENDEE</small>
            <h2>Guest {seating.guestId} · Table {seating.tableId}</h2></section>}
          {seating?.role === "ORGANIZER" && <><small>PUBLISHED · ORGANIZER</small><Assignments plan={seating.plan}/></>}
        </>}
    </main>
    {subject && <div hidden={!editing}>{children}</div>}
  </>;
}
