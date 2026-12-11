"""Hermes platform entry point."""

from importlib.util import find_spec
import re

PLATFORM = "whatsapp_webhook"
PATH_SECRET_ENV = "WHATSAPP_WEBHOOK_PATH_SECRET"
DEFAULT_PORT = 8690
SECRET_FORMAT = re.compile(r"[A-Za-z0-9]{8}")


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
        dashboard_description="Entrada de texto via webhook. Somente o agente pode responder via MCP.",
        dashboard_env_vars=(PATH_SECRET_ENV,),
        env_value_rules={PATH_SECRET_ENV: (
            lambda value: SECRET_FORMAT.fullmatch(value) is not None,
            "Use exatamente oito caracteres alfanuméricos ASCII.",
        )},
    )
