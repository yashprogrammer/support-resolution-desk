export function session() {
  try { return JSON.parse(sessionStorage.getItem("desk")) || null; } catch { return null; }
}
export function setSession(value) {
  if (value) sessionStorage.setItem("desk", JSON.stringify(value));
  else sessionStorage.removeItem("desk");
}

export async function api(path, body, method) {
  const who = session();
  const reply = await fetch(`/api${path}`, {
    method: method || (body ? "POST" : "GET"),
    headers: {
      ...(body ? { "content-type": "application/json" } : {}),
      ...(who ? { authorization: `Bearer ${who.token}` } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (reply.status === 401 && who) { setSession(null); location.reload(); }
  const data = await reply.json().catch(() => ({}));
  if (!reply.ok) throw new Error(data.detail || "The demo is not answering. It may be switched off.");
  return data;
}

/** Live events of one chat. Reconnects from the last event it saw. Returns a stop function. */
export function follow(chat, onEvent) {
  const abort = new AbortController();
  let after = 0;
  (async () => {
    while (!abort.signal.aborted) {
      try {
        const reply = await fetch(`/api/conversations/${chat}/events?after=${after}`, {
          headers: { authorization: `Bearer ${session().token}` }, signal: abort.signal,
        });
        const reader = reply.body.pipeThrough(new TextDecoderStream()).getReader();
        let buffer = "";
        for (;;) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += value;
          const blocks = buffer.split("\n\n");
          buffer = blocks.pop();
          for (const block of blocks) {
            if (!block.startsWith("data: ")) continue;
            const event = JSON.parse(block.slice(6));
            after = Math.max(after, event.id);
            onEvent(event);
          }
        }
      } catch { /* network hiccup: try again */ }
      await new Promise((r) => setTimeout(r, 1500));
    }
  })();
  return () => abort.abort();
}

/** What to call a refund's state, and which colour it gets. */
export const refundState = (r) => {
  if (r.status === "pending_approval") return ["waiting for approval", "pending_approval"];
  if (r.status === "approved" || (r.status === "paid" && r.stripe_status === "pending")) return ["processing", "approved"];
  return r.status === "paid" ? ["refunded", "paid"] : ["rejected", "rejected"];
};
export const money = (cents) => `$${(cents / 100).toLocaleString("en-US", { minimumFractionDigits: 2 })}`;
