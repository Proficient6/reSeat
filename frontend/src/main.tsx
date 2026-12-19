import { useState } from "react";
import { createRoot } from "react-dom/client";
import { api, mode } from "./services/client";
import { scenario as example } from "./mocks/scenario";
import { Assignments } from "./components/Assignments";
import type { components } from "./types/api";
import "./style.css";
import { Portal } from "./Portal";

import { Live } from "./Live";
import { ApiError } from "./services/http";
import { verified, publishable, optimize } from "./services/workflow";
type S = components["schemas"];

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

  const [event,setEvent] = useState<S["Event"]>();
  const [saved,setSaved] = useState<S["Scenario"]>();
  const [baseline,setBaseline] = useState<S["Plan"]>();
  const [previous,setPrevious] = useState<S["Plan"]>();
  const [explanation,setExplanation] = useState<S["MoveExplanation"]>();
  const [conflict,setConflict] = useState(false);
  const dirty = saved !== scenario;
  const blocked = busy || conflict;

  function edit(next: typeof scenario) {
    setScenario(next);
    if (mode === "mock") setPlan(undefined);
    if (!conflict) {
      setError("");
      setStatus("Ready");
    }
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

  async function perform(task:()=>Promise<void>) {
    setBusy(true);
    setError("");
    try { await task(); }
    catch (cause) {
      if (cause instanceof ApiError && cause.status === 409) setConflict(true);
      setStatus("Request interrupted");
      setError(cause instanceof Error ? cause.message : "Request failed.");
    } finally { setBusy(false); }
  }

  async function save() {
    let current = event;
    if (!current) {
      setStatus("Creating event");
      current = await api.createEvent();
      setEvent(current);
    }
    if (!dirty) return current;
    setStatus("Saving scenario");
    const next = await api.saveScenario(current.eventId, {eventVersion:current.version,scenario});
    setEvent(next);
    setSaved(scenario);
    setStatus("Scenario saved");
    return next;
  }

  async function run(repair=false) {
    const current = await save();
    setStatus("Submitting job");
    const prior = repair ? baseline : undefined;
    const next = await optimize(api,current,setStatus,prior);
    setPrevious(prior);
    setExplanation(undefined);
    setPlan(next);
    if (verified(next)) setBaseline(next);
    setStatus("Job succeeded · " + next.result.status);
  }

  return <>
    {mode === "mock" && <header><div className="bar"><strong><i/>ReSeat</strong><a href="./">Demo dashboard</a><span className="badge">Mock mode</span></div></header>}
    <main>
      <form onSubmit={e => { e.preventDefault(); perform(async () => {
        const action = (e.nativeEvent as SubmitEvent).submitter?.getAttribute("value");
        if (action === "save") await save();
        else await run(action === "repair");
      }); }}>
        <div className="bar title">
          <div><small>EVENT PLANNING</small><h1>Seating workspace</h1></div>
          <div className="actions">
            {mode === "real" && <button value="save" disabled={blocked || !dirty}>Save scenario</button>}
            <button className="primary" value="initial" disabled={blocked}>{busy ? "Working…" : "Run seating workflow"} →</button>
            {baseline && <button value="repair" disabled={blocked || (!dirty && event?.version === baseline.eventVersion)}>Repair seating</button>}
          </div>
          {mode === "real" && <p>Starts with sample guests. Keep this tab open while editing. Reloading or signing in again closes the editor.</p>}
          {event && <p>Event {event.eventId} · Version {event.version} {dirty && "· Unsaved changes"} {baseline && "· Repair baseline " + baseline.planId}</p>}
        </div>
        <div className="layout">
          <section>
            <div className="bar">
              <nav>{["Guests","Tables"].map(label => <button type="button" key={label}
                aria-pressed={tab === label} onClick={e => {if (e.currentTarget.form?.reportValidity()) setTab(label);}}>{label} {label === "Guests" ? guests.length : tables.length}</button>)}</nav>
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
              const count = dirty || !plan || plan.eventVersion !== event?.version || !plan.result.assignments.length ? undefined : plan.result.assignments.filter(a => a.tableId === t.id).length;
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
      {event && saved && mode === "real" && <section>
        <h2>Link attendee to saved guest</h2>
        <form className="bar" onSubmit={e => {
          e.preventDefault();
          const fields = new FormData(e.currentTarget);
          perform(async () => {
            const link = await api.linkAttendee(event.eventId,{
              attendeeSubject:String(fields.get("subject")).trim(), guestId:String(fields.get("guest"))
            });
            setStatus("Attendee linked to " + link.guestId);
          });
        }}>
          <label>Cognito sub<input name="subject" required maxLength={64}/></label>
          <label>Guest<select name="guest">{saved.guests.map(g => <option value={g.id} key={g.id}>{g.name} ({g.id})</option>)}</select></label>
          <button disabled={blocked || dirty}>Link attendee</button>
        </form>
        <p>Event link · {location.origin}/?event={event.eventId}</p>
      </section>}
      {plan && event && <>
        <Assignments plan={plan}/>
        {mode === "real" && <section>
          <div className="bar">
            <p>{plan.planId} · Version {plan.eventVersion} · {event.publishedPlanId === plan.planId ? "Published" :
              dirty || conflict || event.version !== plan.eventVersion ? "Previous draft" : "Draft"}</p>
            <button className="primary" disabled={busy || !publishable(plan,event,dirty || conflict)}
              onClick={() => perform(async () => {
                setEvent(await api.publishPlan(plan.planId,{eventVersion:event.version}));
                setStatus("Plan published");
              })}>Publish plan</button>
          </div>
          {previous && verified(plan) && <>
            <h2>Repair compared with {previous.planId}</h2>
            <table><thead><tr><th>Guest</th><th>Before</th><th>After</th><th>Reason</th></tr></thead>
              <tbody>{Array.from(new Set([...previous.result.assignments,...plan.result.assignments].map(a => a.guestId))).map(id =>
                <tr key={id}><td>{id}</td>{[previous,plan].map(p => <td key={p.planId}>{p.result.assignments.find(a => a.guestId === id)?.tableId ?? "—"}</td>)}
                  <td><button disabled={busy} onClick={() => perform(async () => {
                    setExplanation(undefined);
                    setStatus("Checking alternatives…");
                    const result = await api.explain(plan.planId,id);
                    if (result.planId !== plan.planId || result.guestId !== id) throw new Error("Explanation mismatch.");
                    setExplanation(result);
                    setStatus("Explanation received");
                  })}>Explain</button></td></tr>)}</tbody>
            </table>
            {explanation && <p role="status">{explanation.guestId} · {explanation.conclusion} · {explanation.message}
              {explanation.conclusion === "UNRESOLVED" && " Search inconclusive."}
              {explanation.conclusion === "CAN_STAY" && " Alternative only. The selected plan is unchanged."}</p>}
          </>}
        </section>}
      </>}
    </main>
  </>;
}

createRoot(document.getElementById("root")!).render(mode === "real" ? <Live><Workspace /></Live> : !new URLSearchParams(location.search).has("workspace") ? <Portal /> : <Workspace />);
