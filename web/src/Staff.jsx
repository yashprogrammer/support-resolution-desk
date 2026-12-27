import { useEffect, useState } from "react";
import { api, money } from "./api.js";
import Trace from "./Trace.jsx";

export default function Staff() {
  const [queue, setQueue] = useState({ refunds: [], returns: [], tickets: [] });
  const [selected, setSelected] = useState(null);
  const [events, setEvents] = useState([]);
  const [error, setError] = useState("");

  const load = () => {
    api("/staff/queue").then(setQueue).catch((e) => setError(e.message));
    if (selected) api(`/conversations/${selected}/history`).then((r) => setEvents(r.events)).catch(() => {});
  };
  useEffect(() => { load(); const timer = setInterval(load, 3000); return () => clearInterval(timer); }, [selected]);
  const act = (path, body) => api(path, body || {}, "POST").then(load).catch((e) => setError(e.message));
  const waiting = queue.refunds.filter((r) => r.status === "pending_approval");
  const decided = queue.refunds.filter((r) => r.status !== "pending_approval");

  return (
    <div className="columns staff">
      <section className="panel desk">
        <header><h2>Waiting for your decision</h2></header>
        {error && <p className="error">{error}</p>}
        <div className="list">
          {!waiting.length && <p className="empty">No refunds are waiting. Sign in as a customer and ask for one above the shop's limit.</p>}
          {waiting.map((r) => (
            <article key={r.id} onClick={() => setSelected(r.conversation_id)}>
              <h3>{money(r.amount_cents)} <span>{r.customer} · {r.order_id}</span></h3>
              <p>{r.summary}</p>
              <dl>
                <dt>Reason given</dt><dd>{r.reason}</dd>
                <dt>Order</dt><dd>{r.order_status}, {money(r.total_cents)}{r.delivered_at ? `, delivered ${r.delivered_at.slice(0, 10)}` : ""}</dd>
                <dt>Earlier refunds</dt><dd>{r.past_refunds}</dd>
              </dl>
              <div>
                <button onClick={() => act(`/staff/refunds/${r.id}`, { approve: true })}>Approve and pay</button>
                <button className="ghost" onClick={() => act(`/staff/refunds/${r.id}`, { approve: false })}>Reject</button>
              </div>
            </article>
          ))}

          {!!queue.returns.length && <h4>Returns on their way</h4>}
          {queue.returns.map((r) => (
            <article key={r.id} onClick={() => setSelected(r.conversation_id)}>
              <p><b>{r.customer}</b>: {r.summary}</p>
              <div><button onClick={() => act(`/staff/returns/${r.id}/received`)}>Parcel received</button></div>
            </article>
          ))}

          {!!queue.tickets.length && <h4>Open tickets</h4>}
          {queue.tickets.map((t) => (
            <article key={t.id} onClick={() => setSelected(t.conversation_id)}>
              <p><b>{t.id}</b> {t.customer}: {t.summary}</p>
            </article>
          ))}

          {!!decided.length && <h4>Recent refunds</h4>}
          {decided.map((r) => (
            <article key={r.id} className="done" onClick={() => setSelected(r.conversation_id)}>
              <p><span className={`status ${r.status}`}>{r.status}</span> {money(r.amount_cents)} · {r.customer} · {r.order_id} · {r.decided_by}</p>
            </article>
          ))}
        </div>
      </section>
      <Trace events={events} hint="Pick a case to see what the agents did." />
    </div>
  );
}
