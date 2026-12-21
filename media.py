"""Voice-note download from PerfectHub and transcription with Hermes' native STT.

The webhook only carries the WhatsApp message ID. PerfectHub stores the file itself and exposes its
name on ``GET /messages/{id}``; the file is served from ``/storage/whatsapp-attachments/<name>``.
Files go to a private temporary directory and are always deleted, also on failure."""

import asyncio
import logging
from pathlib import Path
import re
import secrets
import shutil

import aiohttp

logger = logging.getLogger(__name__)

PERFECTHUB_ORIGIN = "https://app.perfecthub.com.br"
API_BASE = f"{PERFECTHUB_ORIGIN}/api/v2"
STORAGE_BASE = f"{PERFECTHUB_ORIGIN}/storage/whatsapp-attachments"
FILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,120}\.(ogg|oga|opus|mp3|m4a|aac|amr|wav|mp4)")
MAX_AUDIO_BYTES = 16 * 1024 * 1024
LOOKUP_ATTEMPTS = (0, 5, 10)  # PerfectHub may store the file a little after the webhook
LIST_PAGE = 30
USER_AGENT = "hermes-webbhook-canal"

TRANSCRIBED = "[Áudio recebido] {text}"
NOT_TRANSCRIBED = "[Áudio recebido] (não foi possível transcrever)"


class AudioUnavailable(Exception):
    """A step failed; ``reason`` is a fixed label safe to log (never IDs, names or text)."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


class PerfectHubAudio:
    def __init__(self, client, api_key, tmp_dir):
        self._client = client
        self._api_headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json",
                             "User-Agent": USER_AGENT}
        self._tmp_dir = Path(tmp_dir)

    async def _json(self, url, params=None):
        async with self._client.get(url, params=params, headers=self._api_headers, allow_redirects=False) as response:
            if response.status in (401, 403):
                raise AudioUnavailable("perfecthub_auth")
            if response.status != 200:
                raise AudioUnavailable(f"perfecthub_http_{response.status}")
            return await response.json()

    async def _file_name(self, wamid):
        """Name of the stored file for the WhatsApp message ``wamid``, or None while not stored yet."""
        listing = await self._json(f"{API_BASE}/messages", {
            "per_page": str(LIST_PAGE), "sort": "-created_at", "filter[type]": "audio"})
        items = listing.get("data") if isinstance(listing, dict) else None
        match = next((item for item in items or () if isinstance(item, dict) and item.get("message_id") == wamid), None)
        if match is None or not isinstance(match.get("id"), (int, str)):
            return None
        detail = await self._json(f"{API_BASE}/messages/{match['id']}")
        name = (detail.get("data") or {}).get("url") if isinstance(detail, dict) else None
        if not isinstance(name, str) or not name:
            return None
        if not FILE_NAME.fullmatch(name):
            raise AudioUnavailable("unexpected_file_name")
        return name

    async def _download(self, name):
        self._tmp_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        work = self._tmp_dir / secrets.token_hex(8)
        work.mkdir(mode=0o700)
        target = work / f"audio{Path(name).suffix.lower()}"
        url = f"{STORAGE_BASE}/{name}"
        try:
            for headers in ({"User-Agent": USER_AGENT}, self._api_headers):
                async with self._client.get(url, headers=headers, allow_redirects=False) as response:
                    if response.status in (401, 403) and "Authorization" not in headers:
                        continue  # private storage: retry once with the API key
                    if response.status != 200:
                        raise AudioUnavailable(f"storage_http_{response.status}")
                    if (response.content_length or 0) > MAX_AUDIO_BYTES:
                        raise AudioUnavailable("audio_too_large")
                    size = 0
                    with target.open("wb") as handle:
                        async for chunk in response.content.iter_chunked(64 * 1024):
                            size += len(chunk)
                            if size > MAX_AUDIO_BYTES:
                                raise AudioUnavailable("audio_too_large")
                            handle.write(chunk)
                    if size == 0:
                        raise AudioUnavailable("audio_empty")
                    return work, target
            raise AudioUnavailable("storage_auth")
        except BaseException:
            shutil.rmtree(work, ignore_errors=True)
            raise

    async def transcribe(self, wamid, transcriber):
        """``[Áudio recebido] <texto>``, or the not-transcribed marker. Never raises."""
        work = None
        try:
            name = None
            for delay in LOOKUP_ATTEMPTS:
                if delay:
                    await asyncio.sleep(delay)
                name = await self._file_name(wamid)
                if name:
                    break
            if not name:
                raise AudioUnavailable("not_found_in_perfecthub")
            work, path = await self._download(name)
            result = await asyncio.to_thread(transcriber, str(path))
            text = (result.get("transcript") or "").strip() if isinstance(result, dict) else ""
            if not (isinstance(result, dict) and result.get("success")) or not text:
                raise AudioUnavailable("stt_failed")
            logger.info("WhatsApp webhook audio transcribed (%s)", result.get("route") or result.get("provider") or "stt")
            return TRANSCRIBED.format(text=text)
        except AudioUnavailable as exc:
            logger.warning("WhatsApp webhook audio not transcribed (%s)", exc.reason)
        except (aiohttp.ClientError, TimeoutError, ValueError, OSError) as exc:
            logger.warning("WhatsApp webhook audio not transcribed (%s)", type(exc).__name__)
        except Exception as exc:  # the STT backend is external code: never break the batch
            logger.warning("WhatsApp webhook audio not transcribed (%s)", type(exc).__name__)
        finally:
            if work is not None:
                shutil.rmtree(work, ignore_errors=True)
        return NOT_TRANSCRIBED


def hermes_transcriber():
    """Hermes' native STT, local first: an installed local Whisper, then the profile's ``stt`` provider.

    Step 1 (``transcribe_audio_local_fallback``) never installs anything and never calls a cloud API.
    Step 2 (``transcribe_audio``) runs whatever ``stt.provider`` the profile selects (e.g. ``groq``);
    with no provider selected Hermes itself stays local. Returns None when the STT module is missing."""
    try:
        from speech.transcription.transcriber import transcribe_audio, transcribe_audio_local_fallback
    except ImportError:
        return None

    def transcribe(path):
        local = transcribe_audio_local_fallback(path)
        if isinstance(local, dict) and local.get("success") and (local.get("transcript") or "").strip():
            return {**local, "route": "local"}
        configured = transcribe_audio(path, source="whatsapp_webhook")
        return {**configured, "route": "configured"} if isinstance(configured, dict) else configured

    return transcribe
