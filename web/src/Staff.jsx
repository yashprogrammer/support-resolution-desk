import { useEffect, useState } from "react";
import { api, money, refundState } from "./api.js";
import FlowGraph from "./FlowGraph.jsx";
import Icon from "./Icon.jsx";
import Messages, { initials } from "./Messages.jsx";

const VIEWS = [
  ["waiting", "Approvals"],
  ["returns", "Returns"],
  ["tickets", "Tickets"],
  ["refunds", "Refunds"],
];
const EMPTY = {
  waiting: "No refunds are waiting. Sign in as a customer and ask for one above the shop's limit.",
  returns: "No parcels are on their way back.",
  tickets: "No open tickets.",
  refunds: "No refunds yet.",
};
const ago = (at) => {
  const minutes = Math.max(0, Math.round((Date.now() - new Date(at)) / 60000));
  if (!at) return "";
  return minutes < 1 ? "now" : minutes < 60 ? `${minutes}m` : minutes < 1440 ? `${Math.round(minutes / 60)}h` : `${Math.round(minutes / 1440)}d`;
};

const fromStripe = (refund) => !!refund.stripe_refund_id && !refund.stripe_refund_id.startsWith("re_fake_");

export default function Staff({ payments }) {
  const [queue, setQueue] = useState({ refunds: [], returns: [], tickets: [] });
  const [view, setView] = useState("waiting");
  const [picked, setPicked] = useState(null);
  const [events, setEvents] = useState([]);
  const [error, setError] = useState("");
  const [draft, setDraft] = useState("");
  const [sent, setSent] = useState(0); // bumped after an action, to read the chat again at once

  const load = () => api("/staff/queue").then(setQueue).catch((e) => setError(e.message));
  useEffect(() => { load(); const timer = setInterval(load, 3000); return () => clearInterval(timer); }, []);

  const lists = {
    waiting: queue.refunds.filter((r) => r.status === "pending_approval").map((r) => ({ ...r, kind: "refund" })),
    returns: queue.returns.map((r) => ({ ...r, kind: "return" })),
    tickets: queue.tickets.map((t) => ({ ...t, kind: "ticket" })),
    refunds: queue.refunds.map((r) => ({ ...r, kind: "refund" })),
  };
  // A case keeps its place on screen after a decision moves it to another list.
  const everything = VIEWS.flatMap(([id]) => lists[id]);
  const current = everything.find((c) => c.id === picked) || lists[view][0];
  const chat = current?.conversation_id;

  useEffect(() => { setEvents([]); setDraft(""); }, [chat]);
  useEffect(() => {
    if (!chat) return undefined;
    let open = true;
    const read = () => api(`/conversations/${chat}/history`).then((r) => { if (open) setEvents(r.events); }).catch(() => {});
    read();
    const timer = setInterval(read, 3000);
    return () => { open = false; clearInterval(timer); };
  }, [chat, sent]);

  const act = (id, path, body) => {
    setPicked(id); setError("");
    return api(path, body || {}, "POST").then(() => { load(); setSent((n) => n + 1); }).catch((e) => { setError(e.message); throw e; });
  };
  const reply = (event) => {
    event.preventDefault();
    const text = draft.trim();
    if (!text) return;
    setDraft("");
    act(current.id, `/staff/tickets/${current.id}/reply`, { text, client_id: crypto.randomUUID() }).catch(() => setDraft(text));
  };

  return (
    <div className="columns staff">
      <aside className="panel inbox">
        <header><h2><Icon name="chat" /> Inbox</h2></header>
        <div className="tabs" role="tablist">
          {VIEWS.map(([id, label]) => (
            <button key={id} role="tab" aria-selected={view === id} className={view === id ? "on" : ""} onClick={() => { setView(id); setPicked(null); }}>
              {label}<span className={id === "waiting" && lists[id].length ? "hot" : ""}>{lists[id].length}</span>
            </button>
          ))}
        </div>
        <ul>
          {!lists[view].length && <li className="empty">{EMPTY[view]}</li>}
          {lists[view].map((c) => (
            <li key={c.id}>
              <button className={`case ${current?.id === c.id ? "on" : ""}`} onClick={() => setPicked(c.id)}>
                <span className="avatar">{initials(c.customer)}</span>
                <span className="who"><b>{c.customer}</b><em>{c.summary}</em></span>
                <span className="meta">
                  {c.amount_cents ? <b>{money(c.amount_cents)}</b> : null}
                  {view === "refunds" ? <span className={`status ${refundState(c)[1]}`}>{refundState(c)[0]}</span> : <small>{ago(c.created_at)}</small>}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </aside>

      <section className="panel case-view">
        {!current ? <div className="blank"><Icon name="check" width="34" height="34" /><p>All clear. {EMPTY[view]}</p></div> : (
          <>
            <header>
              <div className="agent-head">
                <span className="avatar">{initials(current.customer)}</span>
                <div><h2>{current.customer}</h2><p>{current.order_id || current.id}</p></div>
              </div>
              {current.kind === "refund" && <span className={`status ${refundState(current)[1]}`}>{refundState(current)[0]}</span>}
            </header>

            {current.kind === "refund" && current.status === "pending_approval" && (
              <div className="decision">
                <h3>{money(current.amount_cents)} <span>refund needs your decision</span></h3>
                <p>{current.summary}</p>
                <dl>
                  <div><dt>Reason given</dt><dd>{current.reason}</dd></div>
                  <div><dt>Order</dt><dd>{current.order_status}, {money(current.total_cents)}{current.delivered_at ? `, delivered ${current.delivered_at.slice(0, 10)}` : ""}</dd></div>
                  <div><dt>Earlier refunds</dt><dd>{current.past_refunds}</dd></div>
                </dl>
                <button onClick={() => act(current.id, `/staff/refunds/${current.id}`, { approve: true })}>Approve and pay</button>
                <button className="ghost" onClick={() => act(current.id, `/staff/refunds/${current.id}`, { approve: false })}>Reject</button>
              </div>
            )}
            {current.kind === "refund" && current.status !== "pending_approval" && (
              <div className="decision">
                <h3>{money(current.amount_cents)} <span>{refundState(current)[0]}</span></h3>
                <p>{current.summary}</p>
                <dl>
                  <div><dt>Reference</dt><dd>{current.id}</dd></div>
                  <div><dt>Decided by</dt><dd>{current.decided_by}</dd></div>
                  {current.stripe_refund_id && <div><dt>{fromStripe(current) ? "Stripe refund" : "Pretend payment"}</dt><dd>{current.stripe_refund_id}</dd></div>}
                  {current.paid_at && <div><dt>Paid</dt><dd>{new Date(current.paid_at).toLocaleString()}</dd></div>}
                </dl>
                {fromStripe(current) && current.payment_intent && (
                  <a href={`https://dashboard.stripe.com/test/payments/${current.payment_intent}`} target="_blank" rel="noreferrer">Open in Stripe (test mode)</a>
                )}
              </div>
            )}
            {current.kind === "return" && (
              <div className="decision">
                <p>{current.summary}</p>
                <button onClick={() => act(current.id, `/staff/returns/${current.id}/received`)}>Parcel received</button>
              </div>
            )}
            {current.kind === "ticket" && (
              <div className="decision">
                <p>{current.summary}</p>
                {current.status === "open"
                  ? <button onClick={() => act(current.id, `/staff/tickets/${current.id}/take`)}>Take over chat</button>
                  : <p className="muted">You have this chat. The assistant is paused.</p>}
                <button className="ghost" onClick={() => act(current.id, `/staff/tickets/${current.id}/close`)}>Close ticket</button>
              </div>
            )}

            {error && <p className="error">{error}</p>}
            <Messages events={events} customer={current.customer} />
            {current.kind === "ticket" && current.status === "taken" && (
              <form onSubmit={reply}>
                <input value={draft} onChange={(e) => setDraft(e.target.value)} placeholder={`Reply to ${current.customer}…`} maxLength={1000} aria-label="Reply" autoFocus />
                <button type="submit" aria-label="Send reply" disabled={!draft.trim()}><Icon name="send" /></button>
              </form>
            )}
          </>
        )}
      </section>

      <FlowGraph events={events} payments={payments} hint="Pick a case to replay what the agents did." />
    </div>
  );
}
