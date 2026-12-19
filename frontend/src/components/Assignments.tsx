import type { components } from "../types/api";

export function Assignments({ plan }: { plan: components["schemas"]["Plan"] }) {
  const result = plan.result;
  return <section className="result">
    <h2>Seating result</h2>
    <p>{result.source} · {result.status} · {result.verification}</p>
    {result.status === "UNKNOWN" && <p>The search was inconclusive.</p>}
    {result.status === "INFEASIBLE" && <p>No seating satisfies all confirmed requirements.</p>}
    {result.status === "MODEL_INVALID" && <p>Invalid result. Review the diagnostics.</p>}
    {result.assignments.length > 0 && <table>
      <caption className="sr-only">Guest assignments</caption>
      <thead><tr><th>Guest</th><th>Table</th></tr></thead>
      <tbody>{result.assignments.map(a => <tr key={a.guestId}><td>{a.guestId}</td><td>{a.tableId}</td></tr>)}</tbody>
    </table>}
    {result.diagnostics.map((d, i) => <p key={i}>{d.message}</p>)}
  </section>;
}
