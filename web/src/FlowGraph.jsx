import { useEffect, useMemo, useState } from "react";
import { EDGES, NODES, SIZE, toTurns } from "./flow.js";
import Icon from "./Icon.jsx";

const STEP_MS = 650;
// The long ways round: drawn only once something has travelled them, so the resting picture stays clean.
const RETURNS = ["agent-you", "cache-you", "guard-you", "payments-you", "staff-queue", "queue-orders"];

/** The live picture of one question travelling through the system. Steps play one by one, even when they arrive together. */
export default function FlowGraph({ events, payments, hint = "Send a message and watch it travel." }) {
  const turns = useMemo(() => toTurns(events), [events]);
  const [picked, setPicked] = useState(null); // null follows the newest question
  const index = Math.min(picked ?? turns.length - 1, turns.length - 1);
  const turn = turns[index];
  const steps = turn?.steps ?? [];
  const [cursor, setCursor] = useState(0); // how many steps are on screen
  const [focus, setFocus] = useState(null); // a part the viewer clicked

  useEffect(() => { setPicked(null); }, [turns.length]);
  useEffect(() => { setCursor(0); setFocus(null); }, [turn?.key]);
  useEffect(() => {
    if (cursor >= steps.length) return undefined;
    const timer = setTimeout(() => setCursor((c) => c + 1), cursor ? STEP_MS : 80);
    return () => clearTimeout(timer);
  }, [cursor, steps.length, turn?.key]);

  const shown = steps.slice(0, cursor);
  const current = shown[shown.length - 1];
  const moving = !!current && (!turn.done || cursor < steps.length);

  const nodeState = (id) => {
    const own = shown.filter((s) => s.nodes.includes(id));
    if (!own.length) return { state: "idle" };
    return { state: current.nodes.includes(id) ? "active" : "seen", tone: own[own.length - 1].tone, order: shown.indexOf(own[0]) + 1 };
  };
  const seenEdges = new Set(shown.flatMap((s) => s.edges));
  const clicked = focus ? shown.filter((s) => s.nodes.includes(focus)) : null;

  return (
    <section className="panel flow">
      <header>
        <h2><Icon name="spark" /> Behind the scenes</h2>
        {turns.length > 1 && (
          <div className="pager">
            <button onClick={() => setPicked(index - 1)} disabled={index === 0} aria-label="Previous question">‹</button>
            <span>{index + 1} / {turns.length}</span>
            <button onClick={() => setPicked(index + 1)} disabled={index === turns.length - 1} aria-label="Next question">›</button>
          </div>
        )}
      </header>
      <p className="question">{turn ? `“${turn.question}”` : hint}</p>

      <svg viewBox="0 0 456 676" role="img" aria-label="Flow of the request through the system">
        <g className="bands">
          <rect x="20" y="376" width="420" height="64" rx="12" />
          <text x="436" y="452" textAnchor="end">MCP TOOL SERVERS</text>
          <rect x="90" y="464" width="280" height="64" rx="12" />
          <text x="94" y="540">A2A AGENTS</text>
        </g>

        <g className="edges">
          {Object.entries(EDGES).map(([id, d]) => (
            <path key={id} d={d} className={seenEdges.has(id) ? "seen" : RETURNS.includes(id) ? "rest" : ""} />
          ))}
          {current?.edges.map((id) => (
            <g key={`${turn.key}-${cursor}-${id}`} className={`live ${current.tone}`}>
              <path d={EDGES[id]} className={`${moving ? "dash" : ""} ${current.reverse ? "back" : ""}`} />
              {moving && (
                <circle r="4.5">
                  <animateMotion dur="0.9s" repeatCount="indefinite" path={EDGES[id]}
                    calcMode="linear" keyTimes="0;1" keyPoints={current.reverse ? "1;0" : "0;1"} />
                </circle>
              )}
            </g>
          ))}
        </g>

        {Object.entries(NODES).map(([id, n]) => {
          const s = nodeState(id);
          return (
            <g key={id} className={`node ${n.kind} ${s.state} ${s.tone || ""} ${focus === id ? "focus" : ""}`}
              transform={`translate(${n.x - SIZE.w / 2} ${n.y - SIZE.h / 2})`}
              onClick={() => setFocus(focus === id || s.state === "idle" ? null : id)}>
              {s.state === "active" && moving && <rect className="halo" x="-4" y="-4" width={SIZE.w + 8} height={SIZE.h + 8} rx="14" />}
              <rect className="box" width={SIZE.w} height={SIZE.h} rx="11" />
              <Icon name={n.icon} x="10" y="14" width="18" height="18" />
              <text className="label" x="36" y="20">{n.label}</text>
              <text className="sub" x="36" y="35">{id === "payments" ? (payments === "stripe" ? "Stripe test mode" : "pretend money") : n.sub}</text>
              {s.order && (<g className="badge"><circle cx={SIZE.w - 2} cy="2" r="8.5" /><text x={SIZE.w - 2} y="5">{s.order}</text></g>)}
            </g>
          );
        })}
      </svg>

      <footer>
        {!!steps.length && (
          <div className="timeline">
            {steps.map((s, i) => (
              <button key={i} className={`${i < cursor ? `on ${s.tone}` : ""}`} title={s.title} aria-label={`Step ${i + 1}: ${s.title}`}
                onClick={() => { setCursor(i + 1); setFocus(null); }} />
            ))}
            <button className="replay" onClick={() => { setCursor(0); setFocus(null); }}>↻ Replay</button>
          </div>
        )}
        <div className="caption" aria-live="polite">
          {clicked ? clicked.map((s, i) => <StepText key={i} step={s} />)
            : current ? <StepText step={current} number={`${cursor} of ${steps.length}`} />
              : <p className="muted">Each box is a real part of the system. It lights up when your request reaches it.</p>}
        </div>
      </footer>
    </section>
  );
}

function StepText({ step, number }) {
  return (
    <div className={`step ${step.tone}`}>
      <b>{step.title}</b>{number && <small>step {number}</small>}
      {step.detail && <p>{step.detail}</p>}
      {step.code && <code>{step.code}</code>}
    </div>
  );
}
