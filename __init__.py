"""Hermes platform entry point."""

from importlib.util import find_spec

from .settings import (
    DEBOUNCE_ENV, DEBOUNCE_RULE, PATH_SECRET_ENV, PERFECTHUB_KEY_ENV, PUBLIC_URL_ENV, PUBLIC_URL_RULE,
    SECRET_FORMAT, accepts, normalize_public_url, parse_debounce,
)

PLATFORM = "whatsapp_webhook"
DEFAULT_PORT = 8690
DOCS_URL = "https://github.com/12webmarketing/hermes-webbhook-canal/blob/main/docs/dominio-webhook.md"


def _available():
    return find_spec("aiohttp") is not None and find_spec("fcntl") is not None


def _adapter(config):
    from .adapter import WhatsAppWebhookAdapter

    return WhatsAppWebhookAdapter(config)


def register(ctx):
    ctx.register_platform(
        name=PLATFORM,
        label="WhatsApp Webhook",
        adapter_factory=_adapter,
        check_fn=_available,
        required_env=[PATH_SECRET_ENV],
        install_hint="Requer Hermes em ambiente POSIX com aiohttp.",
        listen_port=("port", DEFAULT_PORT),
        pii_safe=True,
        allow_update_command=False,
        dashboard_description=(
            "Entrada de texto via webhook. Somente o agente pode responder via MCP. "
            "Com o canal conectado, o endereço do webhook aparece neste card com o segredo mascarado."
        ),
        docs_url=DOCS_URL,
        dashboard_env_vars=(PATH_SECRET_ENV, PUBLIC_URL_ENV, DEBOUNCE_ENV, PERFECTHUB_KEY_ENV),
        dashboard_required_env=(PATH_SECRET_ENV,),
        env_value_rules={
            PATH_SECRET_ENV: (
                lambda value: SECRET_FORMAT.fullmatch(value) is not None,
                "Use exatamente oito caracteres alfanuméricos ASCII.",
            ),
            PUBLIC_URL_ENV: (accepts(normalize_public_url), PUBLIC_URL_RULE),
            DEBOUNCE_ENV: (accepts(parse_debounce), DEBOUNCE_RULE),
            PERFECTHUB_KEY_ENV: (
                lambda value: 16 <= len(value) <= 512 and value.isascii() and value.isprintable() and " " not in value,
                "Cole só a chave da API PerfectHub, sem 'Bearer' e sem espaços.",
            ),
        },
    )
