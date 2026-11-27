"""Pull inbound user messages out of a webhook payload (§3.5).

Status updates (sent/delivered/read) and any change without `messages` are
dropped here, so the rest of the app only ever sees real user messages.
"""

from dataclasses import dataclass

IMAGE_MIME_TYPES = {"image/jpeg", "image/png"}


@dataclass(frozen=True)
class InboundMessage:
    id: str
    wa_id: str            # sender, full number: never log it unmasked
    type: str             # raw WhatsApp type: text, image, document, sticker...
    media_id: str | None  # set when this is a usable photo (§3.3)
    text: str | None = None      # body of a text message
    reply_id: str | None = None  # id of a tapped reply button (interactive message)

    @property
    def is_photo(self) -> bool:
        """Image, or an image sent "as a file" as a document (§9)."""
        return self.media_id is not None


def extract_messages(payload: dict, own_phone_number_id: str) -> list[InboundMessage]:
    """Return inbound user messages, ignoring statuses and other events (§3.5)."""
    if payload.get("object") != "whatsapp_business_account":
        return []

    out: list[InboundMessage] = []
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            if change.get("field") != "messages":
                continue
            value = change.get("value") or {}
            # Only events for our number.
            if (value.get("metadata") or {}).get("phone_number_id") != own_phone_number_id:
                continue
            for msg in value.get("messages") or []:
                parsed = _parse(msg)
                if parsed:
                    out.append(parsed)
    return out


def _parse(msg: dict) -> InboundMessage | None:
    msg_id, wa_id, mtype = msg.get("id"), msg.get("from"), msg.get("type")
    if not (msg_id and wa_id and mtype):
        return None
    media_id = None
    if mtype == "image":
        media_id = (msg.get("image") or {}).get("id")
    elif mtype == "document":
        doc = msg.get("document") or {}
        if doc.get("mime_type") in IMAGE_MIME_TYPES:
            media_id = doc.get("id")
    text = (msg.get("text") or {}).get("body") if mtype == "text" else None
    reply_id = None
    if mtype == "interactive":
        inter = msg.get("interactive") or {}
        reply_id = (inter.get("button_reply") or inter.get("list_reply") or {}).get("id")
    return InboundMessage(id=msg_id, wa_id=wa_id, type=mtype, media_id=media_id, text=text, reply_id=reply_id)
