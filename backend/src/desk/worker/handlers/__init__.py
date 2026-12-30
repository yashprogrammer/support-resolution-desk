"""What to do for each kind of job."""
from desk.worker.handlers.actions import on_confirm
from desk.worker.handlers.messages import on_message, on_staff_reply
from desk.worker.handlers.refunds import on_refund_decision, on_return_received

HANDLERS = {
    "message": on_message,
    "staff_reply": on_staff_reply,
    "confirm": on_confirm,
    "refund_decision": on_refund_decision,
    "return_received": on_return_received,
}
