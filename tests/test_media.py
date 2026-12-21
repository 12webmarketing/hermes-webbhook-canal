"""Audio download from PerfectHub and transcription hand-off (fake PerfectHub, fake STT)."""

import asyncio
from pathlib import Path
import tempfile
import unittest

import aiohttp
from aiohttp import web

from test_settings import inbox_module, payloads
import importlib

media = importlib.import_module(f"{payloads.__name__.rsplit('.', 1)[0]}.media")
WAMID = "wamid.TEST" + "A" * 72
KEY = "chave-perfecthub-123456"


class FakePerfectHub:
    def __init__(self, *, stored=True, private=False, name="media_6b296beea3874.ogg", delay_listing=0):
        self.stored, self.private, self.name, self.delay_listing = stored, private, name, delay_listing
        self.calls = []

    def app(self):
        app = web.Application()
        app.router.add_get("/api/v2/messages", self.listing)
        app.router.add_get("/api/v2/messages/{id}", self.detail)
        app.router.add_get("/storage/whatsapp-attachments/{name}", self.file)
        return app

    def authed(self, request):
        return request.headers.get("Authorization") == f"Bearer {KEY}"

    async def listing(self, request):
        self.calls.append("list")
        assert self.authed(request) and request.query["filter[type]"] == "audio"
        if self.delay_listing:
            self.delay_listing -= 1
            return web.json_response({"data": []})
        return web.json_response({"data": [{"id": 7, "message_id": "outro"}, {"id": 42, "message_id": WAMID}]})

    async def detail(self, request):
        self.calls.append("detail")
        assert self.authed(request) and request.match_info["id"] == "42"
        return web.json_response({"data": {"id": 42, "url": self.name if self.stored else ""}})

    async def file(self, request):
        self.calls.append("file+auth" if self.authed(request) else "file")
        if self.private and not self.authed(request):
            return web.Response(status=403)
        return web.Response(body=b"OggS fake audio", content_type="audio/ogg")


class AudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.originals = (media.API_BASE, media.STORAGE_BASE, media.LOOKUP_ATTEMPTS)
        media.LOOKUP_ATTEMPTS = (0, 0, 0)

    def tearDown(self):
        media.API_BASE, media.STORAGE_BASE, media.LOOKUP_ATTEMPTS = self.originals
        self.tmp.cleanup()

    def run_case(self, fake, transcriber):
        async def scenario():
            runner = web.AppRunner(fake.app())
            await runner.setup()
            site = web.TCPSite(runner, "127.0.0.1", 0)
            await site.start()
            port = runner.addresses[0][1]
            media.API_BASE = f"http://127.0.0.1:{port}/api/v2"
            media.STORAGE_BASE = f"http://127.0.0.1:{port}/storage/whatsapp-attachments"
            try:
                async with aiohttp.ClientSession() as client:
                    audio = media.PerfectHubAudio(client, KEY, Path(self.tmp.name) / "tmp")
                    return await audio.transcribe(WAMID, transcriber)
            finally:
                await runner.cleanup()
        return asyncio.run(scenario())

    def leftovers(self):
        tmp = Path(self.tmp.name) / "tmp"
        return [p for p in tmp.rglob("*")] if tmp.exists() else []

    def test_transcribes_and_deletes_the_file(self):
        seen = {}

        def stt(path):
            seen["suffix"], seen["bytes"] = Path(path).suffix, Path(path).read_bytes()
            return {"success": True, "transcript": " Quero marcar uma consulta. "}

        fake = FakePerfectHub()
        self.assertEqual(self.run_case(fake, stt), "[Áudio recebido] Quero marcar uma consulta.")
        self.assertEqual(seen, {"suffix": ".ogg", "bytes": b"OggS fake audio"})
        self.assertEqual(fake.calls, ["list", "detail", "file"])
        self.assertEqual(self.leftovers(), [])

    def test_private_storage_retries_with_the_key(self):
        fake = FakePerfectHub(private=True)
        result = self.run_case(fake, lambda path: {"success": True, "transcript": "oi"})
        self.assertEqual(result, "[Áudio recebido] oi")
        self.assertEqual(fake.calls[-2:], ["file", "file+auth"])

    def test_waits_for_perfecthub_to_store_the_file(self):
        fake = FakePerfectHub(delay_listing=2)
        self.assertEqual(self.run_case(fake, lambda path: {"success": True, "transcript": "oi"}), "[Áudio recebido] oi")
        self.assertEqual(fake.calls.count("list"), 3)

    def test_failures_become_the_not_transcribed_marker_and_clean_up(self):
        cases = [
            (FakePerfectHub(stored=False), lambda path: {"success": True, "transcript": "x"}),
            (FakePerfectHub(name="../../etc/passwd"), lambda path: {"success": True, "transcript": "x"}),
            (FakePerfectHub(), lambda path: {"success": False, "error": "no provider"}),
            (FakePerfectHub(), lambda path: {"success": True, "transcript": "   "}),
            (FakePerfectHub(), lambda path: (_ for _ in ()).throw(RuntimeError("stt crashed"))),
        ]
        for fake, stt in cases:
            with self.subTest(calls=fake.name):
                self.assertEqual(self.run_case(fake, stt), "[Áudio recebido] (não foi possível transcrever)")
                self.assertEqual(self.leftovers(), [])


class LocalFirstTests(unittest.TestCase):
    """``hermes_transcriber`` tries installed local Whisper, then the profile's configured provider."""

    def run_with(self, local_result, configured_result):
        import sys
        import types
        calls = []
        fake = types.ModuleType("speech.transcription.transcriber")

        def local(path):
            calls.append("local")
            return local_result

        def configured(path, source=None):
            calls.append(f"configured:{source}")
            return configured_result

        fake.transcribe_audio_local_fallback, fake.transcribe_audio = local, configured
        saved = {name: sys.modules.get(name) for name in ("speech", "speech.transcription", fake.__name__)}
        sys.modules.update({"speech": types.ModuleType("speech"),
                            "speech.transcription": types.ModuleType("speech.transcription"), fake.__name__: fake})
        try:
            return media.hermes_transcriber()("/tmp/a.ogg"), calls
        finally:
            for name, module in saved.items():
                if module is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = module

    def test_local_success_skips_the_configured_provider(self):
        result, calls = self.run_with({"success": True, "transcript": "oi"}, None)
        self.assertEqual((result["transcript"], result["route"], calls), ("oi", "local", ["local"]))

    def test_local_failure_falls_back_to_the_configured_provider(self):
        result, calls = self.run_with({"success": False, "error": "not installed"},
                                      {"success": True, "transcript": "olá", "provider": "groq"})
        self.assertEqual((result["transcript"], result["route"]), ("olá", "configured"))
        self.assertEqual(calls, ["local", "configured:whatsapp_webhook"])


class QueueKeepsAudioReferenceTests(unittest.TestCase):
    def test_audio_rows_carry_the_message_id_until_finished(self):
        with tempfile.TemporaryDirectory() as tmp:
            inbox = inbox_module.Inbox(Path(tmp) / "fila")
            try:
                rows = payloads.parse_payload({"object": "whatsapp_business_account", "entry": [{"changes": [{
                    "field": "messages", "value": {"messages": [
                        {"id": "t1", "from": "5511999990001", "type": "text", "text": {"body": "Bom dia!"}},
                        {"id": WAMID, "from": "5511999990001", "type": "audio", "audio": {"id": "1"}}]}}]}]})
                inbox.enqueue(rows, 0)
                claimed = [inbox.claim({}, 0)[1][0] for _ in range(2)]
                self.assertEqual([(row[2], row[3]) for row in claimed],
                                 [("Bom dia!", None), ("[Áudio recebido]", WAMID)])
                inbox.finish(claimed, "completed")
                left = inbox.db.execute("SELECT count(*) FROM messages WHERE media IS NOT NULL").fetchone()[0]
                self.assertEqual(left, 0)
            finally:
                inbox.close()

    def test_old_queue_without_media_column_is_upgraded(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "fila"
            directory.mkdir(mode=0o700)
            db = sqlite3.connect(directory / "inbox.sqlite3")
            db.executescript("""CREATE TABLE messages (seq INTEGER PRIMARY KEY, digest TEXT NOT NULL UNIQUE,
                sender TEXT, body TEXT, ready_at REAL, first_at REAL, status TEXT NOT NULL, finished_at REAL);
                INSERT INTO messages(digest, sender, body, ready_at, first_at, status)
                VALUES ('d', '+5511999990001', 'oi', 0, 0, 'queued');""")
            db.close()
            inbox = inbox_module.Inbox(directory)
            try:
                self.assertEqual(inbox.claim({}, 0)[1][0][2:], ("oi", None))
            finally:
                inbox.close()


if __name__ == "__main__":
    unittest.main()
