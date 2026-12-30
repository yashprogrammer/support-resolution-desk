// The behind-the-scenes graph: where each part sits, and which events light which parts up.

export const SIZE = { w: 124, h: 46 };

export const NODES = {
  you: { x: 230, y: 34, label: "Customer", sub: "chat window", kind: "person", icon: "user" },
  queue: { x: 230, y: 102, label: "Redis Streams", sub: "job queue", kind: "infra", icon: "queue" },
  guard: { x: 230, y: 170, label: "Guardrail", sub: "Bedrock + rules", kind: "infra", icon: "shield" },
  router: { x: 230, y: 238, label: "Router", sub: "small model", kind: "model", icon: "route" },
  cache: { x: 372, y: 238, label: "Cache", sub: "Redis", kind: "infra", icon: "bolt" },
  agent: { x: 230, y: 318, label: "Agent", sub: "LangGraph", kind: "model", icon: "spark" },
  orders: { x: 88, y: 408, label: "Orders", sub: "look up, propose", kind: "mcp", icon: "box" },
  help: { x: 230, y: 408, label: "Help articles", sub: "search", kind: "mcp", icon: "book" },
  tickets: { x: 372, y: 408, label: "Tickets", sub: "hand to a person", kind: "mcp", icon: "ticket" },
  courier: { x: 159, y: 496, label: "Courier agent", sub: "another company", kind: "a2a", icon: "truck" },
  refunds: { x: 301, y: 496, label: "Refunds agent", sub: "Google ADK", kind: "a2a", icon: "coins" },
  staff: { x: 88, y: 576, label: "Support staff", sub: "a person decides", kind: "person", icon: "check" },
  payments: { x: 372, y: 576, label: "Payments", sub: "MCP server", kind: "mcp", icon: "card" },
  notify: { x: 230, y: 646, label: "Email", sub: "sent by Resend", kind: "mcp", icon: "send" },
};

export const EDGES = {
  "you-queue": "M230 57V79",
  "queue-guard": "M230 125V147",
  "guard-router": "M230 193V215",
  "router-cache": "M292 238H310",
  "router-agent": "M230 261V295",
  "router-tickets": "M292 252C340 270 372 330 372 385",
  "agent-orders": "M186 341C186 368 88 358 88 385",
  "agent-help": "M230 341V385",
  "agent-tickets": "M274 341C274 368 372 358 372 385",
  "agent-courier": "M172 341C160 356 159 370 159 385V473",
  "queue-orders": "M168 102C70 102 60 150 60 220V385",
  "queue-refunds": "M292 102C301 102 301 112 301 124V473",
  "refunds-payments": "M301 519C301 545 372 535 372 553",
  "refunds-staff": "M270 519C250 560 200 576 150 576",
  "staff-queue": "M26 576H6V102H168",
  "agent-you": "M168 318H16V34H168",
  "cache-you": "M372 215V34H292",
  "guard-you": "M168 170C130 170 130 34 168 34",
  "payments-you": "M434 576H450V34H292",
  "refunds-notify": "M301 519C301 580 230 560 230 623",
};

const TOOL_WORDS = {
  list_orders: "Listing the orders", get_order: "Reading the order", exchange_options: "Checking sizes in stock",
  propose_cancel: "Preparing a cancellation", propose_address_change: "Preparing an address change",
  propose_refund: "Preparing a refund", propose_return: "Preparing a return", propose_exchange: "Preparing an exchange",
  search_help: "Searching the help articles", open_ticket: "Opening a ticket", track_parcel: "Tracking the parcel",
};
const words = (name) => TOOL_WORDS[name] || String(name).replace(/_/g, " ");

/** One turn is a customer's message and everything that followed it, as a list of steps on the graph. */
export function toTurns(events) {
  const turns = [];
  let turn = null;
  let person = ""; // who has taken over the chat, if anyone
  const step = (nodes, title, extra = {}) => turn.steps.push({ nodes, edges: [], tone: "ok", detail: "", code: "", ...extra, title });
  const visited = (node) => turn.steps.some((s) => s.nodes.includes(node));
  const think = () => { if (!visited("agent")) step(["agent"], "The agent takes over", { edges: ["router-agent"], detail: "Decides what to look up" }); };

  for (const e of events) {
    const d = e.data;
    if (e.type === "user_message") {
      turn = { key: e.id, question: d.text, steps: [], done: false, route: "", cached: false, blocked: false, confirmed: false, paid: false };
      turns.push(turn);
      step(["you", "queue"], "Message queued", { edges: ["you-queue"], detail: "Any worker can pick it up" });
      if (person) step(["staff"], `Left for ${person} to answer`, { edges: ["staff-queue"], reverse: true, tone: "wait", detail: "The assistant stays quiet while a person has the chat" });
      continue;
    }
    if (!turn) continue;
    switch (e.type) {
      case "guard":
        if (d.where === "message") {
          turn.blocked = true;
          step(["guard"], "Blocked by the guardrail", { edges: ["queue-guard"], tone: "bad", detail: String(d.reason || "").replace(/_/g, " ") });
        } else {
          step(["guard"], d.where === "courier note" ? "Removed an instruction hidden in the courier's note" : "Held back the answer", { tone: "bad" });
        }
        break;
      case "route":
        turn.route = d.to;
        step(["guard"], "Safety check passed", { edges: ["queue-guard"] });
        step(["router"], `Routed to ${d.to === "human" ? "a person" : d.to}`, { edges: ["guard-router"], detail: "A small, cheap model picks the path" });
        break;
      case "cache":
        turn.cached = d.hit;
        step(["cache"], d.hit ? "Answer found in the cache" : "Not in the cache",
          { edges: ["router-cache"], detail: d.hit ? "No model call needed" : "So the agent has to work it out" });
        break;
      case "tool_call": {
        const code = d.args && Object.keys(d.args).length ? JSON.stringify(d.args) : "";
        const title = words(d.tool);
        const detail = `${d.tool} · ${d.server} server`;
        if (d.server === "notify") step(["notify"], "Confirmation emailed", { edges: ["refunds-notify"], detail: "Code picks the address and the words" });
        else if (d.server === "payments") step(["payments"], title, { edges: ["refunds-payments"], detail, code });
        else if (d.tool === "execute_action") step(["orders"], "Carrying out the confirmed request", { edges: ["queue-orders"], detail, code });
        else if (d.server === "courier") { think(); step(["courier"], title, { edges: ["agent-courier"], detail: "track_parcel", code }); }
        else if (turn.route === "human") step(["tickets"], title, { edges: ["router-tickets"], detail, code });
        else if (NODES[d.server]) { think(); step([d.server], title, { edges: [`agent-${d.server}`], detail, code }); }
        break;
      }
      case "tool_result": {
        const last = [...turn.steps].reverse().find((s) => s.detail.includes(d.tool));
        if (last && d.summary !== "ok") { last.detail = d.summary; last.tone = "wait"; }
        break;
      }
      case "a2a": {
        const state = String(d.state).replace(/[_-]/g, " ");
        const note = String(d.detail || "").replace(/_/g, " ");
        const bad = d.state === "failed";
        if (d.agent === "courier") {
          if (d.state === "sent") step(["courier"], "Only the tracking number is sent", { edges: ["agent-courier"], detail: `${note} · over A2A` });
          else step(["courier"], `Courier agent replied: ${note || state}`, { edges: ["agent-courier"], reverse: true, tone: bad ? "bad" : "ok", detail: "Over A2A" });
        } else if (d.state === "sent") {
          step(["refunds"], "Asking the refunds team's agent", { edges: ["queue-refunds"], detail: "Over A2A" });
        } else {
          step(["refunds"], `Refunds agent: ${note || state}`, { tone: bad ? "bad" : d.state.includes("input") ? "wait" : "ok", detail: `Task ${state}` });
        }
        break;
      }
      case "confirm_request":
        step(["you"], "Card shown: waiting for Confirm", { edges: ["agent-you"], tone: "wait", detail: d.summary || "" });
        break;
      case "action_update":
        turn.confirmed = turn.confirmed || d.status === "confirmed";
        if (d.status === "confirmed") step(["you", "queue"], "Customer pressed Confirm", { edges: ["you-queue"] });
        else if (d.status === "cancelled") step(["you"], "Customer said no", { tone: "wait" });
        else step(["orders"], d.status === "done" ? "Request carried out" : "Request could not be done", { tone: d.status === "done" ? "ok" : "bad" });
        break;
      case "approval":
        if (d.status === "pending_approval") step(["staff"], `${d.amount} needs a person`, { edges: ["refunds-staff"], tone: "wait", detail: "Above the shop's automatic limit" });
        else if (d.status === "paid") { turn.paid = true; step(["payments"], `${d.amount} refunded`, { edges: ["refunds-payments"], detail: d.refund_id }); }
        else step(["staff", "queue"], `${d.by || "Staff"} ${d.status === "approved" ? "approved" : "rejected"} ${d.amount}`,
          { edges: ["staff-queue"], tone: d.status === "approved" ? "ok" : "bad" });
        break;
      case "assistant_message": {
        const last = turn.steps[turn.steps.length - 1];
        // The card already points back at the customer; the text that follows it needs no step of its own.
        if (last?.title.startsWith("Card shown")) break;
        if (!turn.blocked && !turn.cached && turn.route && turn.route !== "human" && !visited("agent")) think();
        const edge = turn.blocked ? "guard-you" : turn.cached ? "cache-you" : turn.paid ? "payments-you" : turn.confirmed ? "" : visited("agent") ? "agent-you" : "";
        step(["you"], "Answer sent", { edges: edge ? [edge] : [], detail: d.text });
        break;
      }
      case "handover":
        person = d.state === "joined" ? d.by : "";
        step(["staff"], d.state === "joined" ? `${d.by} took over the chat` : `${d.by} closed the ticket`,
          { detail: d.state === "joined" ? "The assistant is paused" : "The assistant answers again" });
        break;
      case "staff_message":
        step(["staff", "you"], `${d.by} replied`, { edges: ["staff-queue"], detail: d.text });
        break;
      case "done":
        turn.done = true;
        break;
      default:
        break;
    }
  }
  return turns;
}
