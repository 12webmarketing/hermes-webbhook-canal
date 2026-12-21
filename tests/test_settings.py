"""Unit tests that run without Hermes installed: ``python3 -m unittest discover -s tests``."""

import importlib.util
from pathlib import Path
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = "whatsapp_webhook_plugin_under_test"


def _load_package():
    if PACKAGE in sys.modules:
        return sys.modules[PACKAGE]
    spec = importlib.util.spec_from_file_location(PACKAGE, ROOT / "__init__.py",
                                                  submodule_search_locations=[str(ROOT)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = module
    spec.loader.exec_module(module)
    return module


plugin = _load_package()
settings = importlib.import_module(f"{PACKAGE}.settings")
inbox_module = importlib.import_module(f"{PACKAGE}.inbox")
payloads = importlib.import_module(f"{PACKAGE}.payloads")


class DebounceTests(unittest.TestCase):
    def test_accepts_env_strings_and_config_integers(self):
        self.assertEqual(settings.parse_debounce("0"), 0)
        self.assertEqual(settings.parse_debounce(" 15 "), 15)
        self.assertEqual(settings.parse_debounce(60), 60)

    def test_rejects_out_of_range_and_non_integers(self):
        for value in ("61", "-1", "1.5", "dez", "", "100", 61, -1, 1.5, True, None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                settings.parse_debounce(value)


class PublicUrlTests(unittest.TestCase):
    def test_normalizes_https_origin(self):
        self.assertEqual(settings.normalize_public_url(" https://webhook.exemplo.com/ "),
                         "https://webhook.exemplo.com")
        self.assertEqual(settings.normalize_public_url("https://exemplo.com:8443/hermes"),
                         "https://exemplo.com:8443/hermes")

    def test_rejects_unsafe_or_secret_bearing_values(self):
        for value in (
            "http://webhook.exemplo.com",
            "webhook.exemplo.com",
            "https://user:pass@exemplo.com",
            "https://exemplo.com/?token=abc",
            "https://exemplo.com/#x",
            "https://exemplo.com/p/perfil/whatsapp-webhook/Ab12Cd34",
            "https://exemplo.com:99999",
            "https://exem plo.com",
            "https://exemplo.com/ç",
            "",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                settings.normalize_public_url(value)


class WebhookPathTests(unittest.TestCase):
    def test_masks_secret_and_adds_shared_listener_prefix(self):
        self.assertEqual(settings.webhook_path(), "/whatsapp-webhook/••••••••")
        self.assertEqual(settings.webhook_path("atendimento_clior"),
                         "/p/atendimento_clior/whatsapp-webhook/••••••••")


class RegistrationTests(unittest.TestCase):
    def setUp(self):
        captured = {}

        class Context:
            def register_platform(self, **kwargs):
                captured.update(kwargs)

        plugin.register(Context())
        self.entry = captured

    def test_card_lists_all_fields_and_requires_only_the_secret(self):
        self.assertEqual(self.entry["dashboard_env_vars"], (
            "WHATSAPP_WEBHOOK_PATH_SECRET", "WHATSAPP_WEBHOOK_PUBLIC_URL",
            "WHATSAPP_WEBHOOK_DEBOUNCE_SECONDS", "WHATSAPP_WEBHOOK_PERFECTHUB_API_KEY"))
        self.assertEqual(self.entry["dashboard_required_env"], ("WHATSAPP_WEBHOOK_PATH_SECRET",))

    def test_dashboard_rules_reject_bad_values(self):
        rules = self.entry["env_value_rules"]
        accepts_secret = rules["WHATSAPP_WEBHOOK_PATH_SECRET"][0]
        accepts_url = rules["WHATSAPP_WEBHOOK_PUBLIC_URL"][0]
        accepts_debounce = rules["WHATSAPP_WEBHOOK_DEBOUNCE_SECONDS"][0]
        self.assertTrue(accepts_secret("Ab12Cd34"))
        self.assertFalse(accepts_secret("curto"))
        self.assertTrue(accepts_url("https://webhook.exemplo.com"))
        self.assertFalse(accepts_url("https://webhook.exemplo.com/whatsapp-webhook/Ab12Cd34"))
        self.assertTrue(accepts_debounce("20"))
        self.assertFalse(accepts_debounce("90"))


class InboxDebounceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.inbox = inbox_module.Inbox(Path(self.tmp.name) / "fila")

    def tearDown(self):
        self.inbox.close()
        self.tmp.cleanup()

    def _message(self, upstream_id, text="oi"):
        return payloads.TextMessage(upstream_id, "+5511999999999", text)

    def test_zero_debounce_releases_each_message_alone(self):
        self.inbox.enqueue([self._message("a"), self._message("b")], 0)
        sender, rows = self.inbox.claim({}, 0)
        self.assertEqual(sender, "+5511999999999")
        self.assertEqual(len(rows), 1)

    def test_debounce_holds_then_batches_messages(self):
        self.inbox.enqueue([self._message("a"), self._message("b")], 1)
        self.assertIsNone(self.inbox.claim({}, 1))
        time.sleep(1.1)
        _sender, rows = self.inbox.claim({}, 1)
        self.assertEqual([row[2] for row in rows], ["oi", "oi"])

    def test_duplicate_provider_ids_are_ignored(self):
        self.assertEqual(self.inbox.enqueue([self._message("a")], 0), 1)
        self.assertEqual(self.inbox.enqueue([self._message("a")], 0), 0)


if __name__ == "__main__":
    unittest.main()
