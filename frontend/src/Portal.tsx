import { useEffect, useState } from "react";
import { active, attendee, decide, initial, submit, tables, zones, type Demo } from "./mocks/requests";
import "./portal.css";

const key = "reseat.mock.reception.v1";
function read():Demo {
  const saved = localStorage.getItem(key);
  return saved ? JSON.parse(saved) : initial;
}

export function Portal() {
  const [data,setData] = useState(read);
  const [guest,setGuest] = useState(location.hash === "#attendee");
  const [selected,select] = useState(0);
  const [notice,setNotice] = useState("");
  useEffect(() => {
    function sync() { setData(read()); setNotice(""); }
    function route() { setGuest(location.hash === "#attendee"); sync(); }
    window.addEventListener("storage",sync);
    window.addEventListener("hashchange",route);
    return () => {
      window.removeEventListener("storage",sync);
      window.removeEventListener("hashchange",route);
    };
  },[]);
  function save(next:Demo) {
    if (JSON.stringify(data) !== JSON.stringify(read())) {
      setData(read());
      setNotice("The demo changed in another tab. Review the latest seating.");
      return;
    }
    localStorage.setItem(key,JSON.stringify(next));
    setData(next);
    setNotice("");
  }
  const {counts,requests,seat} = data;
  const visible = requests.filter(r => !guest || r.guest === attendee);
  const open = visible.filter(active);
  const total = counts.reduce((a,b) => a+b,0);
  const focus = guest ? seat : selected;
  const choices = tables.map((_,i) => i).filter(i => i !== seat && counts[i] < 8);
  const history = <section>
    <h2>{guest ? "My requests" : "Seat requests"} <span className="pill">{open.length} open</span></h2>
    {!visible.length && <p>No requests yet.</p>}
    {[...open,...visible.filter(r => !active(r))].map((r,i) =>
      <article key={i}>
        <div className="bar"><strong>{guest ? zones[tables[r.to].zone] : r.guest}</strong><span className={"pill "+r.status}>{r.status}</span></div>
        <div className="change">{tables[r.from].name} → {tables[r.to].name}</div>
        <p>{r.note}</p>
        {r.status === "Approved" && <p>Approved · Waiting for organizer confirmation.</p>}
        {!guest && active(r) && <>
          <p>{zones[tables[r.to].zone]} · {8-counts[r.to]} seats free</p>
          <div className="actions">
            <button className="primary" disabled={counts[r.to] >= 8}
              onClick={() => save(decide(data,r,r.status === "Pending" ? "Approved" : "Moved"))}>
              {r.status === "Pending" ? "Approve" : "Confirm mock move"}</button>
            <button onClick={() => save(decide(data,r,"Declined"))}>Decline</button>
          </div>
        </>}
      </article>)}
  </section>;

  return <div className="portal">
    <header><div className="bar">
      <strong><i/>ReSeat</strong>
      <nav><a href="#organizer" aria-current={!guest}>Organizer</a><a href="#attendee" aria-current={guest}>Attendee</a></nav>
      <span className="badge">Mock mode</span>
    </div></header>
    <main>
      <div className="bar title">
        <div><small>THE GLASSHOUSE · RECEPTION</small>
          <h1>{guest ? "Welcome, Mira" : "Anika & Rohan"}</h1>
          <p>{guest ? "Anika & Rohan’s wedding" : "Wedding reception"} · 19 December 2026 · 7 PM</p>
        </div>
        {guest ? <div className="ticket"><small>YOUR ASSIGNMENT</small><h2>{tables[seat].name}</h2>{zones[tables[seat].zone]}</div> :
          <div className="stats">{[[total,"Guests"],[tables.length,"Tables"],[48-total,"Free seats"]].map(([n,label]) =>
            <div key={label}><strong>{n}</strong>{label}</div>)}</div>}
      </div>
      {notice && <p role="alert">{notice}</p>}
      <div className="layout">
        <section>
          <div className="bar"><h2>Venue map</h2><p>{guest ? "Your table is highlighted" : total + " of 48 seats filled"}</p></div>
          <div className="venue">
            <div className="stage">STAGE</div>
            <div className="zones">{zones.map((z,j) => <div key={z}>
              <strong>{z.split(" · ")[0]}</strong>
              {tables.map((t,k) => t.zone === j && <button key={k} type="button" disabled={guest}
                aria-label={t.name + ", " + counts[k] + " of 8 occupied"} aria-pressed={focus === k} onClick={() => select(k)}>
                <svg viewBox="-54 -54 108 108" aria-hidden="true">
                  {Array.from({length:8},(_,n) => <circle key={n} transform={"rotate("+45*n+")"} cy="-44" r="6" fill={n < counts[k] ? "currentColor" : "white"} stroke="currentColor"/>)}
                  <circle r="34" fill={focus === k ? "#174c40" : "white"} stroke="currentColor"/>
                  <text y="6" textAnchor="middle" fill={focus === k ? "white" : "#183c34"} fontSize="18">0{k+1}</text>
                </svg>
                {guest ? (focus === k ? "You" : t.name) : counts[k]+" / 8"}
              </button>)}
            </div>)}</div>
            <small>ENTRANCE</small>
          </div>
          <div className="bar"><strong>{tables[focus].name} · {zones[tables[focus].zone]}</strong>
            {!guest && <p>{8-counts[focus]} seats free</p>}</div>
        </section>
        <div className="stack">
          {guest && !open.length && <section>
            <h2>Request a seat change</h2>
            <form onSubmit={e => {
              e.preventDefault();
              const fields = new FormData(e.currentTarget);
              save(submit(data,Number(fields.get("to")),String(fields.get("note")).trim()));
            }}>
              <label>Preferred table<select name="to" defaultValue={choices.includes(2) ? 2 : choices[0]}>
                {choices.map(i => <option key={i} value={i}>{tables[i].name} · {zones[tables[i].zone]}</option>)}
              </select></label>
              <label>Message for the organizer<textarea name="note" maxLength={240} required placeholder="I’m feeling cold by the window. Could I move somewhere warmer?"/></label>
              <button className="primary" disabled={!choices.length}>Send request →</button>
            </form>
          </section>}
          {history}
        </div>
      </div>
      <footer>Demo only · Synthetic data stored in this browser. No solver or publishing.
        <div><a href="?workspace">API workspace ↗</a><button onClick={() => {if (confirm("Reset all local demo requests and seating?")) save(initial)}}>Reset demo</button></div>
      </footer>
    </main>
  </div>;
}
