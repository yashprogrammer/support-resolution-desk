import { useEffect, useState } from "react";
import { api, session, setSession } from "./api.js";
import Customer from "./Customer.jsx";
import Icon from "./Icon.jsx";
import { initials } from "./Messages.jsx";
import Staff from "./Staff.jsx";

const PEOPLE = [
  ["maya", "Maya", "Customer", "Northwind Outdoors", "Track a parcel, or ask for a refund on a broken tent"],
  ["leo", "Leo", "Customer", "Bluebell Home", "Exchange bed sheets, or send back some mugs"],
  ["sam", "Sam", "Support staff", "Northwind Outdoors", "Approve large refunds and close returns"],
  ["priya", "Priya", "Support staff", "Bluebell Home", "Approve large refunds and close returns"],
];
const STACK = ["LangGraph", "MCP", "A2A", "Redis (Valkey)", "Amazon Bedrock"];
const theme = (shopName) => (shopName?.startsWith("Bluebell") ? "bluebell" : "northwind");

export default function App() {
  const [who, setWho] = useState(session());
  const [shop, setShop] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [demo, setDemo] = useState({ personas: [], payments: "stripe" });
  const people = PEOPLE.filter(([id]) => demo.personas.includes(id));

  useEffect(() => { api("/demo").then(setDemo).catch((e) => setError(e.message)); }, []);
  useEffect(() => { setShop(null); if (who) api("/me").then((m) => setShop(m.shop)).catch((e) => setError(e.message)); }, [who]);

  const signIn = async (persona) => {
    setBusy(persona); setError("");
    try {
      const value = await api("/demo-login", { persona });
      setSession(value); setWho(value);
    } catch (e) { setError(e.message); }
    setBusy("");
  };
  const signOut = () => { setSession(null); setWho(null); };
  const money = demo.payments === "stripe" ? "Stripe test mode" : "pretend payments";

  if (!who) {
    return (
      <main className="welcome">
        <span className="pill"><Icon name="spark" /> AI support that finishes the job</span>
        <h1>Support Resolution Desk</h1>
        <p className="lead">Agents that track, refund, cancel, return and exchange. Code sets the limits, a person approves large refunds, and you can watch every step.</p>
        <div className="people">
          {people.map(([id, name, role, where, hint]) => (
            <button key={id} className={theme(where)} onClick={() => signIn(id)} disabled={!!busy}>
              <span className="avatar">{initials(name)}</span>
              <span className="who"><b>{busy === id ? "Signing in…" : `Try as ${name}`}</b><small>{role} · {where}</small></span>
              <em>{hint}</em>
            </button>
          ))}
        </div>
        {error && <p className="error">{error}</p>}
        <p className="stack">{[...STACK, money].map((s) => <span key={s}>{s}</span>)}</p>
        <p className="fine">Demo only: invented shops and customers, no real money. <a href="https://github.com/yashprogrammer/support-resolution-desk">Source code</a></p>
      </main>
    );
  }

  const staff = who.user.role === "staff";
  return (
    <main className={`app ${theme(shop?.name)}`}>
      <nav>
        <span className="mark"><Icon name="chat" /></span>
        <div className="brand">
          <b>{shop?.name || "Support Resolution Desk"}</b>
          <small>{staff ? (shop ? `Support desk · refunds up to $${shop.refund_limit_cents / 100} are automatic` : "Support desk") : "Help centre"}</small>
        </div>
        <div className="switch">
          {people.map(([id, name, role]) => (
            <button key={id} className={id === who.user.username ? "on" : ""} disabled={!!busy}
              onClick={() => id !== who.user.username && signIn(id)}>
              <span className="avatar">{initials(name)}</span>{name}<small>{role === "Customer" ? "customer" : "staff"}</small>
            </button>
          ))}
          <button className="out" onClick={signOut}>Sign out</button>
        </div>
      </nav>
      {staff ? <Staff key={who.user.username} payments={demo.payments} />
        : <Customer key={who.user.username} user={who.user} shop={shop} payments={demo.payments} />}
    </main>
  );
}
