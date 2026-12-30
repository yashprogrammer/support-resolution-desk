import { useEffect, useRef } from "react";
import Icon from "./Icon.jsx";

const clock = (at) => (at ? new Date(at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : "");
export const initials = (name = "") => name.split(" ").map((w) => w[0]).join("").slice(0, 2).toUpperCase();

const NOTES = {
  pending_approval: (d) => ["wait", `Sent to the support team: ${d.amount} needs approval`],
  approved: (d) => ["ok", `${d.by || "The team"} approved the ${d.amount} refund`],
  rejected: (d) => ["bad", `${d.by || "The team"} did not approve the ${d.amount} refund`],
  paid: (d) => ["ok", `${d.amount} refunded`],
};

/** The transcript. With onDecide the reader is the customer; without it, staff reading along. */
export default function Messages({ events, customer, greeting, onDecide, thinking }) {
  const end = useRef(null);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }); }, [events.length, thinking]);
  const actions = Object.fromEntries(events.filter((e) => e.type === "action_update").map((e) => [e.data.id, e.data.status]));
  const mine = !!onDecide;

  return (
    <div className="messages">
      {greeting && <Reply><p>{greeting}</p></Reply>}
      {events.map((e) => {
        const d = e.data;
        if (e.type === "user_message") return (
          <div key={e.id} className={`row ${mine ? "right" : "left"}`}>
            {!mine && <span className="avatar">{initials(customer)}</span>}
            <div><p className="bubble customer">{d.text}</p><small>{mine ? "" : `${customer} · `}{clock(e.created_at)}</small></div>
          </div>
        );
        if (e.type === "staff_message") return (
          <div key={e.id} className={`row ${mine ? "left" : "right"}`}>
            {mine && <span className="avatar">{initials(d.by)}</span>}
            <div><p className="bubble staff">{d.text}</p><small>{d.by} · Support team · {clock(e.created_at)}</small></div>
          </div>
        );
        if (e.type === "handover") {
          const joined = d.state === "joined";
          return <p key={e.id} className={`note ${joined ? "ok" : ""}`}><span>{joined ? `${d.by} joined the chat` : `${d.by} closed the ticket. The assistant is back.`}</span></p>;
        }
        if (e.type === "assistant_message") return (
          <Reply key={e.id} at={e.created_at}>
            <p>{d.text.replace(/\*\*/g, "")}</p>
            {d.sources?.length ? <p className="sources">{d.sources.map((s) => <span key={s.id}><Icon name="book" width="11" height="11" /> {s.title}</span>)}</p> : null}
          </Reply>
        );
        if (e.type === "confirm_request") {
          const state = actions[d.id];
          return (
            <div key={e.id} className={`card ${state ? "decided" : ""}`}>
              <h4><Icon name="check" /> {state ? "Request" : mine ? "Please check this" : "Waiting for the customer"}</h4>
              <p>{d.summary}</p>
              {state ? <small>{state === "cancelled" ? "Declined by the customer" : state === "failed" ? "Could not be done" : "Confirmed"}</small> : mine && (
                <div><button onClick={() => onDecide(d.id, "confirm")}>Confirm</button><button className="ghost" onClick={() => onDecide(d.id, "cancel")}>No</button></div>
              )}
            </div>
          );
        }
        if (e.type === "approval" && NOTES[d.status]) {
          const [tone, text] = NOTES[d.status](d);
          return <p key={e.id} className={`note ${tone}`}><span>{text}</span></p>;
        }
        if (e.type === "guard" && d.where === "message") return <p key={e.id} className="note bad"><span>Stopped by the safety check</span></p>;
        return null;
      })}
      {thinking && <Reply><p className="typing"><i /><i /><i /></p></Reply>}
      <div ref={end} />
    </div>
  );
}

function Reply({ children, at }) {
  return (
    <div className="row left">
      <span className="avatar bot"><Icon name="spark" /></span>
      <div><div className="bubble agent">{children}</div>{at && <small>AI agent · {clock(at)}</small>}</div>
    </div>
  );
}
