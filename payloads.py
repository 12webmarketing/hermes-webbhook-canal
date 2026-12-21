"""Normalize documented inbound formats and classify each message. No runtime or I/O dependencies."""

from dataclasses import dataclass
import re

PHONE = re.compile(r"\+?[1-9][0-9]{1,14}")
KIND = re.compile(r"[a-z][a-z0-9_]{0,31}")
MAX_BODY_BYTES = 256 * 1024
MAX_TEXT_CHARS = 4096

TEXT = "text"
AUDIO = "audio"
AUDIO_MARKER = "[Áudio recebido]"
# Media and replies the channel does not handle: the agent is told so it can answer the person.
UNSUPPORTED_MARKERS = {
    "image": "[Imagem recebida — só aceitamos texto e áudio]",
    "video": "[Vídeo recebido — só aceitamos texto e áudio]",
    "document": "[Documento recebido — só aceitamos texto e áudio]",
    "sticker": "[Figurinha recebida — só aceitamos texto e áudio]",
    "location": "[Localização recebida — só aceitamos texto e áudio]",
    "contacts": "[Contato recebido — só aceitamos texto e áudio]",
    "interactive": "[Resposta interativa recebida — só aceitamos texto e áudio]",
    "button": "[Resposta de botão recebida — só aceitamos texto e áudio]",
    "order": "[Pedido recebido — só aceitamos texto e áudio]",
}
UNKNOWN_MARKER = "[Mensagem de tipo não suportado recebida — só aceitamos texto e áudio]"
# Events with no person-authored content: counted, never sent to the agent.
REGISTER_ONLY = frozenset({"reaction", "system", "unsupported", "errors", "request_welcome", "ephemeral"})
CAPTIONED = frozenset({"image", "video", "document"})


@dataclass(frozen=True)
class InboundMessage:
    """One provider message. ``deliver`` False: counted for the dashboard, never queued for the agent."""
    upstream_id: str
    sender: str
    text: str
    kind: str = TEXT
    deliver: bool = True


# Name kept for code written against v0.1/v0.2.
TextMessage = InboundMessage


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


def _valid_id(upstream_id):
    return (isinstance(upstream_id, str) and 1 <= len(upstream_id) <= 256 and upstream_id.isascii()
            and upstream_id.isprintable() and bool(upstream_id.strip()))


def _valid_text(text):
    return (isinstance(text, str) and bool(text.strip()) and len(text) <= MAX_TEXT_CHARS
            and "\x00" not in text and not any(0xD800 <= ord(char) <= 0xDFFF for char in text))


def _message(upstream_id, sender, text, kind=TEXT):
    if not _valid_id(upstream_id):
        raise InvalidPayload("invalid message ID")
    if not isinstance(sender, str) or not PHONE.fullmatch(sender):
        raise InvalidPayload("invalid sender number")
    if not _valid_text(text):
        raise InvalidPayload("invalid text")
    return InboundMessage(upstream_id, "+" + sender.removeprefix("+"), text, kind)


def _caption(item, kind):
    media = item.get(kind)
    caption = media.get("caption") if isinstance(media, dict) else None
    return caption.strip() if isinstance(caption, str) and caption.strip() else None


def _classified(item, kind):
    """Text, audio marker, unsupported-type marker, or a register-only record."""
    if kind == TEXT:
        return _message(item.get("id"), item.get("from"), _object(item.get("text")).get("body"))
    safe_kind = kind if KIND.fullmatch(kind) else "desconhecido"
    if kind in REGISTER_ONLY:
        # Lenient: these carry no content and some arrive without a sender; never fail the POST.
        if not _valid_id(item.get("id")):
            return None
        sender = item.get("from")
        sender = "+" + sender.removeprefix("+") if isinstance(sender, str) and PHONE.fullmatch(sender) else ""
        return InboundMessage(item["id"], sender, "", safe_kind, deliver=False)
    if kind == AUDIO:
        return _message(item.get("id"), item.get("from"), AUDIO_MARKER, AUDIO)
    marker = UNSUPPORTED_MARKERS.get(kind, UNKNOWN_MARKER)
    caption = _caption(item, kind) if kind in CAPTIONED else None
    text = f"{marker}\nLegenda: {caption}" if caption else marker
    if len(text) > MAX_TEXT_CHARS:
        text = text[:MAX_TEXT_CHARS - 1] + "…"
    if not _valid_text(text):
        text = marker
    return _message(item.get("id"), item.get("from"), text, safe_kind)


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
                if item.get("from_me", False) is not False:
                    continue
                message = _classified(item, kind)
                if message is not None:
                    yield message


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
    if attributes["type"] == TEXT:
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


# --- Sanitized structure (dashboard diagnostics) ------------------------------------------------

# Keys whose short values describe the format, never the person or the content.
_SAFE_VALUE_KEYS = frozenset({
    "type", "version", "object", "field", "messaging_product", "mime_type", "voice", "animated",
    "duration", "seconds", "file_size", "filesize", "size", "direction", "status", "kind",
})
_SAFE_VALUE = re.compile(r"[A-Za-z0-9._/+=;: -]{1,64}")
_SAFE_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]{0,63}")
_MAX_PATHS = 300
_MAX_DEPTH = 12


def _describe(key, value):
    if isinstance(value, bool):
        return value if key in _SAFE_VALUE_KEYS else "<bool>"
    if isinstance(value, (int, float)):
        return value if key in _SAFE_VALUE_KEYS else "<número>"
    if value is None:
        return "<null>"
    if isinstance(value, str):
        if key in _SAFE_VALUE_KEYS and _SAFE_VALUE.fullmatch(value):
            return value
        hint = ("url" if value.startswith(("http://", "https://")) else
                "dígitos" if value.isdigit() else "texto")
        return f"<string {hint} len={len(value)}>"
    return f"<{type(value).__name__}>"


def sanitized_shape(payload):
    """``{path: description}`` of a JSON document: field paths, value types and lengths.

    Values survive only for format keys (``type``, ``mime_type``, ``voice``, ``duration``…) and
    only when short and plain. Numbers, IDs, links, text and media never appear; array items
    merge under ``[]``. Safe to show on the dashboard."""
    shape = {}

    def walk(node, path, key, depth):
        if len(shape) >= _MAX_PATHS:
            return
        if depth > _MAX_DEPTH:
            shape[path or "$"] = "<profundidade máxima>"
            return
        if isinstance(node, dict):
            if not node:
                shape[path or "$"] = "<objeto vazio>"
            for child_key, child in node.items():
                name = child_key if isinstance(child_key, str) and _SAFE_KEY.fullmatch(child_key) else "<chave>"
                walk(child, f"{path}.{name}" if path else name, name, depth + 1)
        elif isinstance(node, list):
            if not node:
                shape[f"{path}[]"] = "<lista vazia>"
            for child in node:
                walk(child, f"{path}[]", key, depth + 1)
        else:
            shape.setdefault(path or "$", _describe(key, node))

    walk(payload, "", None, 0)
    return shape
