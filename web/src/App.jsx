import { useEffect, useState } from "react";
import { api, session, setSession } from "./api.js";
import Customer from "./Customer.jsx";
import Staff from "./Staff.jsx";

const PEOPLE = [
  ["maya", "Maya", "Customer of Northwind Outdoors"],
  ["leo", "Leo", "Customer of Bluebell Home"],
  ["sam", "Sam", "Support staff at Northwind"],
  ["priya", "Priya", "Support staff at Bluebell"],
];

export default function App() {
  const [who, setWho] = useState(session());
  const [shop, setShop] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [demo, setDemo] = useState({ personas: [], payments: "stripe" });
  const people = PEOPLE.filter(([id]) => demo.personas.includes(id));

  useEffect(() => { api("/demo").then(setDemo).catch((e) => setError(e.message)); }, []);

  useEffect(() => { if (who) api("/me").then((m) => setShop(m.shop)).catch((e) => setError(e.message)); else setShop(null); }, [who]);

  const signIn = async (persona) => {
    setBusy(persona); setError("");
    try {
      const value = await api("/demo-login", { persona });
      setSession(value); setWho(value);
    } catch (e) { setError(e.message); }
    setBusy("");
  };
  const signOut = () => { setSession(null); setWho(null); };

  if (!who) {
    return (
      <main className="welcome">
        <h1>Support Resolution Desk</h1>
        <p>AI agents that finish the job: track, refund, cancel, return and exchange. Code sets the limits, and a person approves large refunds.</p>
        <div className="people">
          {people.map(([id, name, role]) => (
            <button key={id} onClick={() => signIn(id)} disabled={!!busy}>
              <b>{busy === id ? "Signing in…" : `Try as ${name}`}</b><span>{role}</span>
            </button>
          ))}
        </div>
        {error && <p className="error">{error}</p>}
        <p className="stack">LangGraph · MCP · A2A · Redis (Valkey) · Amazon Bedrock · {demo.payments === "stripe" ? "Stripe test mode" : "pretend payments"}</p>
        <p className="stack">Demo only: invented shops and customers, no real money. <a href="https://github.com/yashprogrammer/support-resolution-desk">Source code</a></p>
      </main>
    );
  }

  return (
    <main className="app">
      <nav>
        <b>Support Resolution Desk</b>
        <span>{shop?.name}{shop && who.user.role === "staff" ? ` · refunds up to $${shop.refund_limit_cents / 100} are automatic` : ""}</span>
        <div>
          <span>{who.user.name}</span>
          {people.filter(([id]) => id !== who.user.username).map(([id, name]) => (
            <button key={id} className="link" onClick={() => signIn(id)}>{name}</button>
          ))}
          <button className="link" onClick={signOut}>Sign out</button>
        </div>
      </nav>
      {who.user.role === "staff" ? <Staff key={who.user.username} /> : <Customer key={who.user.username} user={who.user} />}
    </main>
  );
}
