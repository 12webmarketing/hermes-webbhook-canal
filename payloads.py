"""Normalize documented inbound text formats. No runtime or I/O dependencies."""

from dataclasses import dataclass
import re

PHONE = re.compile(r"\+?[1-9][0-9]{1,14}")
MAX_BODY_BYTES = 256 * 1024
MAX_TEXT_CHARS = 4096


@dataclass(frozen=True)
class TextMessage:
    upstream_id: str
    sender: str
    text: str


class InvalidPayload(ValueError):
    pass


class UnsupportedPayload(InvalidPayload):
    pass


def _object(value):
    if not isinstance(value, dict):
        raise InvalidPayload("expected an object")
    return value


def _array(value):
    if not isinstance(value, list):
        raise InvalidPayload("expected an array")
    return value


def _message(upstream_id, sender, text):
    if (not isinstance(upstream_id, str) or not 1 <= len(upstream_id) <= 256
            or not upstream_id.isascii() or not upstream_id.isprintable()
            or not upstream_id.strip()):
        raise InvalidPayload("invalid message ID")
    if not isinstance(sender, str) or not PHONE.fullmatch(sender):
        raise InvalidPayload("invalid sender number")
    if (not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT_CHARS
            or "\x00" in text or any(0xD800 <= ord(char) <= 0xDFFF for char in text)):
        raise InvalidPayload("invalid text")
    return TextMessage(upstream_id, "+" + sender.removeprefix("+"), text)


def _meta(payload):
    if payload.get("object") != "whatsapp_business_account":
        raise UnsupportedPayload("unknown WhatsApp object")
    for entry in _array(payload.get("entry")):
        for change in _array(_object(entry).get("changes")):
            change = _object(change)
            if change.get("field") != "messages":
                continue
            value = _object(change.get("value"))
            for item in _array(value.get("messages", [])):
                item = _object(item)
                kind = item.get("type")
                if not isinstance(kind, str):
                    raise InvalidPayload("missing message type")
                if kind != "text" or item.get("from_me", False) is not False:
                    continue
                yield _message(item.get("id"), item.get("from"), _object(item.get("text")).get("body"))


def _perfecthub(payload):
    event = _object(payload.get("event"))
    if not isinstance(event.get("type"), str):
        raise InvalidPayload("missing event type")
    if event["type"] != "whatsapp.message.received":
        return
    if event.get("version") != "1.0":
        raise UnsupportedPayload("unknown forwarding version")
    resource = _object(_object(payload.get("data")).get("resource"))
    attributes = _object(resource.get("attributes"))
    if resource.get("type") != "message" or not isinstance(attributes.get("type"), str):
        raise InvalidPayload("invalid message resource")
    if attributes.get("direction", "inbound") != "inbound":
        return
    original = _object(_object(payload.get("whatsapp")).get("original_payload"))
    rows = tuple(_meta(original))
    if attributes["type"] == "text":
        projected = _message(attributes.get("message_id"), attributes.get("from"), attributes.get("text"))
        if resource.get("id") != projected.upstream_id or projected not in rows:
            raise InvalidPayload("inconsistent forwarded message")
    yield from rows


# Add explicit recognizers and adapters for new, documented envelopes here.
PARSERS = (
    (lambda payload: payload.get("object") == "whatsapp_business_account", _meta),
    (lambda payload: "event" in payload and "whatsapp" in payload, _perfecthub),
)


def parse_payload(payload):
    payload = _object(payload)
    for matches, parser in PARSERS:
        if matches(payload):
            rows = {}
            for row in parser(payload):
                if rows.setdefault(row.upstream_id, row) != row:
                    raise InvalidPayload("conflicting message ID")
            return tuple(rows.values())
    raise UnsupportedPayload("unknown webhook envelope")
