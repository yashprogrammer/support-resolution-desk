"""The courier's small model loop, straight on the Bedrock Converse API."""
from desk import config
from desk.agents.courier.parcels import lookup

PROMPT = ("You are the tracking assistant of a parcel courier. Call lookup_parcel, then answer in one or two plain "
          "sentences with the status, last location and expected arrival. Never discuss anything but parcels.")
TOOL = {"toolSpec": {"name": "lookup_parcel", "description": "Look up a parcel by tracking number.",
                     "inputSchema": {"json": {"type": "object", "properties": {"tracking_no": {"type": "string"}}, "required": ["tracking_no"]}}}}


def ask_model(tracking_no: str) -> str:
    from desk.llm import bedrock
    messages = [{"role": "user", "content": [{"text": f"Where is parcel {tracking_no}?"}]}]
    for _ in range(3):
        reply = bedrock().converse(modelId=config.COURIER_MODEL, system=[{"text": PROMPT}], messages=messages,
                                    toolConfig={"tools": [TOOL]}, inferenceConfig={"maxTokens": 300, "temperature": 0})
        message = reply["output"]["message"]
        messages.append(message)
        uses = [b["toolUse"] for b in message["content"] if "toolUse" in b]
        if not uses:
            return " ".join(b.get("text", "") for b in message["content"]).strip()
        messages.append({"role": "user", "content": [
            {"toolResult": {"toolUseId": u["toolUseId"], "content": [{"json": lookup(u["input"].get("tracking_no", ""))}]}} for u in uses]})
    return ""
