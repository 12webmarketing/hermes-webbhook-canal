"""Profile settings shared by the entry point and the adapter. No Hermes or I/O dependencies."""

import re
from urllib.parse import urlsplit

PATH_SECRET_ENV = "WHATSAPP_WEBHOOK_PATH_SECRET"
PUBLIC_URL_ENV = "WHATSAPP_WEBHOOK_PUBLIC_URL"
DEBOUNCE_ENV = "WHATSAPP_WEBHOOK_DEBOUNCE_SECONDS"
PERFECTHUB_KEY_ENV = "WHATSAPP_WEBHOOK_PERFECTHUB_API_KEY"

ROUTE = "/whatsapp-webhook"
SECRET_FORMAT = re.compile(r"[A-Za-z0-9]{8}")
MASKED_SECRET = "••••••••"
DEFAULT_DEBOUNCE = 10
MAX_DEBOUNCE = 60

DEBOUNCE_RULE = f"Use um número inteiro de segundos entre 0 e {MAX_DEBOUNCE}."
PUBLIC_URL_RULE = ("Use só a origem HTTPS pública, por exemplo https://webhook.exemplo.com, "
                   "sem o caminho do webhook, o segredo, parâmetros ou credenciais.")


def parse_debounce(value):
    """Seconds from a profile ``.env`` string or a config.yaml integer; ValueError otherwise."""
    if type(value) is int:
        seconds = value
    elif isinstance(value, str) and re.fullmatch(r"[0-9]{1,2}", value.strip()):
        seconds = int(value.strip())
    else:
        raise ValueError("invalid debounce_seconds")
    if not 0 <= seconds <= MAX_DEBOUNCE:
        raise ValueError("invalid debounce_seconds")
    return seconds


def normalize_public_url(value):
    """``https://host[:port][/prefix]`` without a trailing slash; ValueError otherwise.

    The webhook path is refused so a pasted full URL never stores the path secret in this field."""
    if not isinstance(value, str):
        raise ValueError("invalid public URL")
    text = value.strip()
    if not text or not text.isascii() or any(char.isspace() for char in text):
        raise ValueError("invalid public URL")
    parts = urlsplit(text)
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None
            or parts.password is not None or parts.query or parts.fragment or "?" in text or "#" in text
            or ROUTE.strip("/") in parts.path):
        raise ValueError("invalid public URL")
    parts.port  # noqa: B018 - raises ValueError for an out-of-range port
    return text.rstrip("/")


def accepts(parser):
    """Dashboard ``env_value_rules`` predicate built from a parser that raises ValueError."""
    def check(value):
        try:
            parser(value)
        except ValueError:
            return False
        return True
    return check


def webhook_path(shared_profile=None):
    """Public path with the secret masked: the multiplex shared listener prefixes ``/p/<profile>``."""
    prefix = f"/p/{shared_profile}" if shared_profile else ""
    return f"{prefix}{ROUTE}/{MASKED_SECRET}"
