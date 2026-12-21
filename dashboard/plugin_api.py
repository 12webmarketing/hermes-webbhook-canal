"""Dashboard backend of the WhatsApp Webhook plugin, mounted at /api/plugins/hermes-webbhook-canal/.

Runs in the selected profile's scope (the dashboard adds ``?profile=``). Reads only that profile's
``.env``, ``config.yaml`` and gateway runtime status. The path secret leaves this module only in the
``POST /webhook-url`` answer, which the tab copies to the clipboard and never renders.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from agent.secret_scope import load_env_file
from hermes_constants import get_hermes_home, profile_name_for_home

router = APIRouter()
PLATFORM = "whatsapp_webhook"
NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}
KIND_LABELS = {
    "text": "Texto", "audio": "Áudio", "image": "Imagem", "video": "Vídeo", "document": "Documento",
    "sticker": "Figurinha", "location": "Localização", "contacts": "Contato",
    "interactive": "Resposta interativa", "button": "Resposta de botão", "order": "Pedido",
    "reaction": "Reação", "system": "Aviso do sistema", "unsupported": "Não suportado pelo WhatsApp",
    "errors": "Erro do WhatsApp", "rejeitado": "POST recusado (formato não reconhecido)",
}
# What the plugin does with each type, mirrored from payloads.py for the tab.
HANDLING = {"text": "enviado ao agente", "audio": "transcrito e enviado ao agente",
            "rejeitado": "recusado, não chega ao agente"}
REGISTER_ONLY = {"reaction", "system", "unsupported", "errors", "request_welcome", "ephemeral"}


def _settings():
    """``settings.py`` of this plugin: the dashboard loads this file alone, outside the package."""
    name = "hermes_webbhook_canal_dashboard_settings"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent.parent / "settings.py")
        if spec is None or spec.loader is None:
            raise ImportError("settings.py not found")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        sys.modules[name] = module
    return sys.modules[name]


def _config_extra() -> dict[str, Any]:
    """``platforms.whatsapp_webhook.extra`` of the request's profile (the dashboard scopes the home)."""
    try:
        from hermes_cli.config import read_raw_config_readonly
        platforms = read_raw_config_readonly().get("platforms") or {}
        extra = (platforms.get(PLATFORM) or {}).get("extra") or {}
        return dict(extra) if isinstance(extra, dict) else {}
    except Exception:
        return {}


def _runtime_platform(home: Path) -> dict[str, Any]:
    """This profile's adapter entry, from its own gateway or the multiplexer serving it."""
    try:
        from gateway.status import read_runtime_status
        from gateway.status_served import served_profile_runtime
        own = read_runtime_status(path=home / "gateway_state.json")
        runtime = served_profile_runtime(home, own) or own or {}
        entry = (runtime.get("platforms") or {}).get(PLATFORM)
        return entry if isinstance(entry, dict) else {}
    except Exception:
        return {}


def _debounce(values: dict[str, str], extra: dict[str, Any], settings) -> dict[str, Any]:
    raw_env = values.get(settings.DEBOUNCE_ENV, "").strip()
    if raw_env:
        source, raw = "card", raw_env
    elif "debounce_seconds" in extra:
        source, raw = "config.yaml", extra["debounce_seconds"]
    else:
        source, raw = "padrão", settings.DEFAULT_DEBOUNCE
    try:
        return {"seconds": settings.parse_debounce(raw), "source": source, "valid": True}
    except ValueError:
        return {"seconds": None, "source": source, "valid": False}


def _shared_profile(home: Path, runtime: dict[str, Any]) -> str | None:
    """``/p/<profile>`` prefix: the adapter's own report wins; a named profile otherwise assumes multiplex."""
    url = runtime.get("ingress_url")
    profile = profile_name_for_home(home)
    if isinstance(url, str) and url:
        return profile if profile and f"/p/{profile}/" in url else None
    return profile if profile and profile != "default" else None


def _received(home: Path) -> dict[str, Any]:
    """Per-type counters and sanitized structures written by the adapter (read-only, best effort)."""
    path = home / PLATFORM / "inbox.sqlite3"
    result: dict[str, Any] = {"types": [], "shapes": {}, "available": False}
    if not path.exists():
        return result
    try:
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=1)
        try:
            rows = db.execute("SELECT kind, total, last_at FROM received ORDER BY total DESC").fetchall()
            shapes = db.execute("SELECT kind, shape, at FROM shapes").fetchall()
        finally:
            db.close()
    except sqlite3.Error:
        return result
    result["available"] = True
    for kind, total, last_at in rows:
        handling = HANDLING.get(kind) or (
            "só registrado" if kind in REGISTER_ONLY else "agente avisado: só aceitamos texto e áudio")
        result["types"].append({"kind": kind, "label": KIND_LABELS.get(kind, kind), "total": total,
                                "last_at": last_at, "handling": handling})
    for kind, shape, at in shapes:
        try:
            result["shapes"][kind] = {"at": at, "fields": json.loads(shape)}
        except ValueError:
            continue
    return result


def _transcription(values: dict[str, str], settings) -> dict[str, Any]:
    """Where the PerfectHub key comes from and the profile's STT settings (never the key itself)."""
    source = "card" if values.get(settings.PERFECTHUB_KEY_ENV, "").strip() else None
    try:
        from hermes_cli.config import read_raw_config_readonly
        config = read_raw_config_readonly()
    except Exception:
        config = {}
    if source is None:
        for name, server in (config.get("mcp_servers") or {}).items():
            if isinstance(server, dict) and "perfecthub" in f"{name} {server.get('url', '')}".lower() and any(
                    h.lower() in ("authorization", "x-api-key") for h in (server.get("headers") or {})):
                source = "mcp"
                break
    stt = config.get("stt") or {}
    return {
        "key_source": source,
        "stt_enabled": str(stt.get("enabled", True)).lower() not in ("false", "0", "no", "off"),
        "stt_provider": stt.get("provider") or "automático",
        "stt_language": stt.get("language") or "detecção automática",
    }


def _view() -> dict[str, Any]:
    settings = _settings()
    home = Path(get_hermes_home()).resolve()
    values = load_env_file(home / ".env")
    runtime = _runtime_platform(home)
    secret = values.get(settings.PATH_SECRET_ENV, "")
    raw_public = values.get(settings.PUBLIC_URL_ENV, "").strip()
    try:
        public_url = settings.normalize_public_url(raw_public) if raw_public else None
    except ValueError:
        public_url = None
    shared = _shared_profile(home, runtime)
    path = settings.webhook_path(shared)
    return {
        "settings": settings, "values": values, "secret": secret, "public_url": public_url, "shared": shared,
        "payload": {
            "profile": profile_name_for_home(home) or "default",
            "state": runtime.get("state") or "unknown",
            "error_message": runtime.get("error_message"),
            "updated_at": runtime.get("updated_at"),
            "secret_set": bool(settings.SECRET_FORMAT.fullmatch(secret)),
            "public_url": public_url,
            "public_url_invalid": bool(raw_public) and public_url is None,
            "multiplex": shared is not None,
            "masked_url": f"{public_url}{path}" if public_url else path,
            "debounce": _debounce(values, _config_extra(), settings),
            "max_debounce": settings.MAX_DEBOUNCE,
            "received": _received(home),
            "transcription": _transcription(values, settings),
        },
    }


@router.get("/status")
def status() -> JSONResponse:
    return JSONResponse(_view()["payload"], headers=NO_STORE)


@router.post("/webhook-url")
def webhook_url() -> JSONResponse:
    """Full URL with the real path secret, for the copy button only. POST keeps it out of caches and prefetch."""
    view = _view()
    settings = view["settings"]
    if not settings.SECRET_FORMAT.fullmatch(view["secret"]):
        raise HTTPException(status_code=409, detail="Segredo do webhook ausente ou inválido neste perfil.")
    prefix = f"/p/{view['shared']}" if view["shared"] else ""
    path = f"{prefix}{settings.ROUTE}/{view['secret']}"
    return JSONResponse({"url": f"{view['public_url']}{path}" if view["public_url"] else path,
                         "complete": view["public_url"] is not None}, headers=NO_STORE)
