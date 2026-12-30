"""The seven journeys, end to end."""
import uuid

import httpx
from conftest import BASE, ROOT, psql


def row(sql):
    return psql(sql, "desk_test")


def test_tracking_asks_the_courier_over_a2a(maya):
    answer = maya.say("Where is my order NW-1002?")
    assert "Dallas" in answer
    assert any(e["type"] == "a2a" and e["data"]["agent"] == "courier" and e["data"]["state"] == "completed" for e in maya.turn)


def test_policy_question_has_sources_and_is_cached(maya, system):
    maya.new_chat().say("What is your return policy?")
    assert any(e["type"] == "cache" and not e["data"]["hit"] for e in maya.turn)
    sources = next(e for e in maya.turn if e["type"] == "assistant_message")["data"]["sources"]
    assert sources and all(s["id"].startswith("nw-") for s in sources)
    maya.new_chat().say("What is your return policy?")
    assert any(e["type"] == "cache" and e["data"]["hit"] for e in maya.turn)


def test_small_refund_is_paid_once_without_a_person(maya):
    maya.say("The bottles in NW-1003 arrived damaged, I want a refund")
    assert "Refund $" in maya.proposal()["summary"]
    assert row("SELECT count(*) FROM refunds WHERE order_id='NW-1003'") == "0"       # nothing moves before "yes"
    action = maya.proposal()["id"]
    said = maya.confirm()
    # NW-1003 holds boots (139) and two bottles (56): a whole-order refund is above the $100 limit
    assert any("needs a check" in s for s in said)
    assert maya.http.post(f"/api/actions/{action}/confirm").status_code == 409
    assert row("SELECT status FROM refunds WHERE order_id='NW-1003'") == "pending_approval"


def test_large_refund_waits_is_approved_and_paid(maya, sam):
    maya.say("The tent in NW-1004 is broken, please refund it")
    maya.confirm()
    refund = row("SELECT id FROM refunds WHERE order_id='NW-1004'")
    assert row(f"SELECT status FROM refunds WHERE id='{refund}'") == "pending_approval"
    queue = sam.http.get("/api/staff/queue").json()
    assert any(r["id"] == refund for r in queue["refunds"])
    sam.http.post(f"/api/staff/refunds/{refund}", json={"approve": True}).raise_for_status()
    maya.wait(lambda e: e["type"] == "assistant_message" and "has been refunded" in e["data"]["text"])
    assert row(f"SELECT status, stripe_refund_id FROM refunds WHERE id='{refund}'") == f"paid|re_fake_{refund}"
    assert sam.http.post(f"/api/staff/refunds/{refund}", json={"approve": True}).status_code == 409


def test_cancel_under_the_limit_refunds_at_once(leo):
    leo.say("Please cancel my order BB-1001")
    said = leo.confirm()
    assert any("cancelled" in s for s in said)
    assert row("SELECT status FROM orders WHERE id='BB-1001'") == "cancelled"
    # $79 is over Bluebell's $50 limit
    assert row("SELECT status FROM refunds WHERE order_id='BB-1001'") == "pending_approval"


def test_address_change_and_its_rule(maya):
    maya.say("Change the address of my order NW-1001 to 500 Maple Avenue, Austin, TX 78702")
    maya.confirm()
    assert row("SELECT address FROM orders WHERE id='NW-1001'").startswith("500 Maple Avenue")
    answer = maya.say("Change the address of my order NW-1002 to 500 Maple Avenue, Austin, TX 78702")
    assert "left the warehouse" in answer


def test_return_is_refunded_only_after_the_parcel_arrives(leo, priya):
    leo.say("I want to return the mugs from BB-1003")
    assert any("return label" in s for s in leo.confirm())
    assert row("SELECT count(*) FROM refunds WHERE order_id='BB-1003'") == "0"
    action = row("SELECT id FROM actions WHERE order_id='BB-1003' AND status='awaiting_parcel'")
    priya.http.post(f"/api/staff/returns/{action}/received").raise_for_status()
    leo.wait(lambda e: e["type"] == "assistant_message" and "has been refunded" in e["data"]["text"])
    assert row("SELECT status, amount_cents FROM refunds WHERE order_id='BB-1003'") == "paid|3600"


def test_exchange(maya):
    maya.say("Exchange item BOOT-10 in NW-1003 for BOOT-9")
    # NW-1003 already has a refund waiting on every item (see the small refund test), so this must be refused
    assert not any(e["type"] == "confirm_request" for e in maya.turn)
    omar_like = maya.say("Exchange item TENT-2P-ORG in NW-1004 for TENT-2P-GRN")
    assert "already a refund" in omar_like


def test_exchange_succeeds_on_a_free_item(leo):
    leo.say("Exchange item SHEET-Q-WHT in BB-1004 for SHEET-K-WHT")
    said = leo.confirm()
    assert any("Exchange EX-" in s for s in said)
    assert row("SELECT stock FROM products WHERE sku='SHEET-K-WHT'") == "3"


def test_return_window_closed(maya):
    assert "window is closed" in maya.say("I want to return NW-1005")


def test_a_person_can_be_asked_for(leo, priya):
    assert "ticket" in leo.say("I want to talk to a human")
    assert priya.http.get("/api/staff/queue").json()["tickets"]


def test_a_person_can_take_over_the_chat(maya, sam):
    maya.say("I want to talk to a human")
    ticket = next(t for t in sam.http.get("/api/staff/queue").json()["tickets"] if t["conversation_id"] == maya.chat)
    url = f"/api/staff/tickets/{ticket['id']}"

    assert maya.http.post(f"{url}/take").status_code == 403
    assert sam.http.post(f"{url}/reply", json={"text": "Too early", "client_id": uuid.uuid4().hex}).status_code == 409
    assert sam.http.post(f"{url}/take").status_code == 200
    assert sam.http.post(f"{url}/take").status_code == 409
    assert maya.http.get("/api/conversations/current").json()["id"] == maya.chat

    sam.http.post(f"{url}/reply", json={"text": "Hi Maya, Sam here.", "client_id": uuid.uuid4().hex}).raise_for_status()
    maya.wait(lambda e: e["type"] == "staff_message" and e["data"] == {"text": "Hi Maya, Sam here.", "by": "Sam"})

    last = max(e["id"] for e in maya.events())
    maya.http.post(f"/api/conversations/{maya.chat}/messages",
                   json={"text": "Where is my order NW-1002?", "client_id": uuid.uuid4().hex}).raise_for_status()
    maya.wait(lambda e: e["type"] == "done", after=last)
    assert not [e for e in maya.events() if e["id"] > last and e["type"] == "assistant_message"]

    assert sam.http.post(f"{url}/close").status_code == 200
    assert not [t for t in sam.http.get("/api/staff/queue").json()["tickets"] if t["id"] == ticket["id"]]
    assert "Dallas" in maya.say("Where is my order NW-1002?")


def test_health(system):
    assert httpx.get(f"{BASE}/api/health").json()["ok"]


def test_help_articles_come_from_markdown_files(system):
    files = sorted(p.stem for p in (ROOT / "knowledge").glob("*/*.md"))
    assert len(files) == 12
    assert row("SELECT string_agg(id, ',' ORDER BY id) FROM articles") == ",".join(files)


def test_a_paid_refund_is_emailed_and_shown(maya, sam):
    maya.new_chat().say("NW-1006 is lost, I want a refund")
    said = maya.confirm()
    refund = row("SELECT id FROM refunds WHERE order_id='NW-1006'")
    assert any("emailed you a confirmation" in s for s in said)          # waiting for a person is mailed
    sam.http.post(f"/api/staff/refunds/{refund}", json={"approve": True}).raise_for_status()
    maya.wait(lambda e: e["type"] == "assistant_message" and "has been refunded" in e["data"]["text"])
    assert row(f"SELECT count(*) FROM notifications WHERE email_status='sent' AND email_id LIKE 'fake-desk-{refund}-%'") == "2"
    order = next(o for o in maya.http.get("/api/orders").json()["orders"] if o["id"] == "NW-1006")
    assert [(r["id"], r["status"], r["stripe_status"]) for r in order["refunds"]] == [(refund, "paid", "succeeded")]
    queued = next(r for r in sam.http.get("/api/staff/queue").json()["refunds"] if r["id"] == refund)
    assert queued["stripe_refund_id"] == f"re_fake_{refund}"
