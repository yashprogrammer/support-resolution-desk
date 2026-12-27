const PARTS = ["Guardrail", "Router", "Cache (Redis)", "Agent", "MCP tools", "A2A courier", "A2A refunds team", "Payments", "Human"];

function describe(e) {
  const d = e.data;
  switch (e.type) {
    case "user_message": return { part: null, title: "Message received", note: "queued in Redis Streams" };
    case "guard": return { part: "Guardrail", title: d.where === "courier note" ? "Removed an instruction hidden in courier text" : "Blocked", note: d.reason, bad: true };
    case "route": return { part: "Router", title: `Routed to ${d.to}`, note: "small model picks the path" };
    case "cache": return { part: "Cache (Redis)", title: d.hit ? "Answer found in cache" : "Not in cache", note: d.hit ? "no model call needed" : "" };
    case "tool_call": {
      const part = d.server === "payments" ? "Payments" : d.server === "courier" ? "A2A courier" : "MCP tools";
      return { part, title: `${d.tool}`, note: `${d.server} server`, code: d.args && Object.keys(d.args).length ? JSON.stringify(d.args) : "" };
    }
    case "tool_result": return { part: null, title: `↳ ${d.summary}`, small: true };
    case "a2a": return { part: d.agent === "courier" ? "A2A courier" : "A2A refunds team", title: `${d.agent === "courier" ? "Courier" : "Refunds"} agent: ${d.state.replace("_", " ")}`, note: d.detail };
    case "confirm_request": return { part: "Human", title: "Waiting for the customer to confirm", note: d.id };
    case "action_update": return { part: null, title: `Request ${d.status}`, note: d.id };
    case "approval": return { part: d.status === "paid" ? "Payments" : "Human", title: `Refund ${d.amount}: ${d.status.replace("_", " ")}`, note: d.by || d.refund_id };
    case "assistant_message": return { part: "Agent", title: "Answer sent" };
    default: return null;
  }
}

export default function Trace({ events, hint = "Send a message to watch the agents work." }) {
  const lastUser = events.map((e) => e.type).lastIndexOf("user_message");
  const current = events.slice(Math.max(lastUser, 0)).map(describe).filter(Boolean);
  const used = new Set(current.map((s) => s.part));
  return (
    <section className="panel trace">
      <header><h2>Behind the scenes</h2></header>
      <div className="parts">{PARTS.map((p) => <span key={p} className={used.has(p) ? "on" : ""}>{p}</span>)}</div>
      <ol>
        {events.map((e) => {
          const s = describe(e);
          if (!s) return null;
          return (
            <li key={e.id} className={`${s.small ? "small" : ""} ${s.bad ? "bad" : ""} ${e.type}`}>
              <b>{s.title}</b>
              {s.note ? <em>{s.note}</em> : null}
              {s.code ? <code>{s.code}</code> : null}
            </li>
          );
        })}
        {!events.length && <li className="empty">{hint}</li>}
      </ol>
    </section>
  );
}
