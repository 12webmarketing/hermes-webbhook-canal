"""Message classification, sanitized structure and per-type counters (no Hermes needed)."""

import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from test_settings import inbox_module, payloads

SENDER = "5511999990001"


def meta(*items):
    return {"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages", "value": {
        "messaging_product": "whatsapp", "messages": list(items)}}]}]}


def item(kind, mid, **extra):
    return {"id": mid, "from": SENDER, "timestamp": "1765800000", "type": kind, **extra}


AUDIO = item("audio", "wamid.AUDIO1", audio={
    "id": "1234567890123456", "mime_type": "audio/ogg; codecs=opus", "sha256": "abc=", "voice": True,
    "url": "https://lookaside.fbsbx.com/whatsapp_business/attachments/?mid=1&ext=2"})


class ClassificationTests(unittest.TestCase):
    def test_text_audio_and_order_are_kept(self):
        rows = payloads.parse_payload(meta(
            item("text", "m1", text={"body": "Bom dia!"}), AUDIO,
            item("text", "m3", text={"body": "Só pela manhã."})))
        self.assertEqual([(r.kind, r.text) for r in rows], [
            ("text", "Bom dia!"), ("audio", "[Áudio recebido]"), ("text", "Só pela manhã.")])
        self.assertTrue(all(r.deliver and r.sender == "+" + SENDER for r in rows))

    def test_unsupported_media_tells_the_agent_and_keeps_caption(self):
        image, = payloads.parse_payload(meta(item("image", "m1", image={"id": "9", "caption": "minha receita"})))
        self.assertEqual(image.kind, "image")
        self.assertEqual(image.text, "[Imagem recebida — só aceitamos texto e áudio]\nLegenda: minha receita")
        sticker, = payloads.parse_payload(meta(item("sticker", "m2", sticker={"id": "9"})))
        self.assertEqual(sticker.text, "[Figurinha recebida — só aceitamos texto e áudio]")

    def test_unknown_type_gets_generic_notice(self):
        row, = payloads.parse_payload(meta(item("novidade", "m1")))
        self.assertEqual(row.kind, "novidade")
        self.assertTrue(row.deliver)
        self.assertIn("tipo não suportado", row.text)

    def test_reactions_and_system_events_are_register_only(self):
        rows = payloads.parse_payload(meta(
            item("reaction", "m1", reaction={"emoji": "👍", "message_id": "x"}),
            {"id": "m2", "type": "system", "system": {"body": "changed"}}))
        self.assertEqual([(r.kind, r.deliver, r.text) for r in rows], [("reaction", False, ""), ("system", False, "")])

    def test_own_messages_are_still_skipped(self):
        self.assertEqual(payloads.parse_payload(meta({**AUDIO, "from_me": True})), ())

    def test_perfecthub_audio_envelope(self):
        envelope = {"event": {"type": "whatsapp.message.received", "version": "1.0"},
                    "data": {"resource": {"id": "wamid.AUDIO1", "type": "message",
                                          "attributes": {"type": "audio", "from": SENDER}}},
                    "whatsapp": {"original_payload": meta(AUDIO)}}
        row, = payloads.parse_payload(envelope)
        self.assertEqual((row.kind, row.text), ("audio", "[Áudio recebido]"))


class SanitizedShapeTests(unittest.TestCase):
    def test_keeps_format_and_hides_personal_data(self):
        shape = payloads.sanitized_shape(meta(AUDIO))
        dump = json.dumps(shape, ensure_ascii=False)
        prefix = "entry[].changes[].value.messages[]"
        self.assertEqual(shape[f"{prefix}.type"], "audio")
        self.assertEqual(shape[f"{prefix}.audio.mime_type"], "audio/ogg; codecs=opus")
        self.assertIs(shape[f"{prefix}.audio.voice"], True)
        self.assertEqual(shape[f"{prefix}.audio.url"], f"<string url len={len(AUDIO['audio']['url'])}>")
        self.assertEqual(shape[f"{prefix}.from"], "<string dígitos len=13>")
        for secret in (SENDER, "1234567890123456", "lookaside", "wamid.AUDIO1", "abc="):
            self.assertNotIn(secret, dump)

    def test_odd_keys_and_long_values_are_masked(self):
        shape = payloads.sanitized_shape({"+5511999990001": {"type": "x" * 100}})
        self.assertEqual(shape, {"<chave>.type": "<string texto len=100>"})


class CountersTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "fila"
        self.inbox = inbox_module.Inbox(self.dir)

    def tearDown(self):
        self.inbox.close()
        self.tmp.cleanup()

    def read(self, sql):
        db = sqlite3.connect(self.dir / "inbox.sqlite3")
        try:
            return db.execute(sql).fetchall()
        finally:
            db.close()

    def test_counts_new_messages_once_and_queues_only_deliverable(self):
        rows = payloads.parse_payload(meta(
            item("text", "m1", text={"body": "oi"}), AUDIO, item("reaction", "m3", reaction={})))
        shape = payloads.sanitized_shape(meta(AUDIO))
        self.assertEqual(self.inbox.enqueue(rows, 0, shape), 2)
        self.assertEqual(self.inbox.enqueue(rows, 0, shape), 0)  # provider retry: no double count
        counts = dict(self.read("SELECT kind, total FROM received"))
        self.assertEqual(counts, {"text": 1, "audio": 1, "reaction": 1})
        stored = json.loads(self.read("SELECT shape FROM shapes WHERE kind='audio'")[0][0])
        self.assertEqual(stored, shape)
        queued = self.read("SELECT body FROM messages WHERE status='queued' ORDER BY seq")
        self.assertEqual(queued, [("oi",), ("[Áudio recebido]",)])

    def test_rejected_posts_are_counted_with_structure(self):
        self.inbox.record_rejected({"evento": "<string texto len=3>"})
        self.inbox.record_rejected(None)
        self.assertEqual(self.read("SELECT total FROM received WHERE kind='rejeitado'"), [(2,)])
        self.assertEqual(len(self.read("SELECT shape FROM shapes WHERE kind='rejeitado'")), 1)


if __name__ == "__main__":
    unittest.main()
