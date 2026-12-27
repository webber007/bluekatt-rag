"""Fail when a new control has no English copy or loses a formatting placeholder."""

import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "app/static"


class PageStrings(HTMLParser):
    def __init__(self):
        super().__init__()
        self.strings = set()

    def handle_data(self, data):
        if re.search("[一-龥]", data) and "Please enable JavaScript" not in data:
            self.strings.add(data.strip())

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key in {"title", "placeholder", "aria-label", "data-prompt", "data-empty"}:
                self.handle_data(value)


class TranslationTests(unittest.TestCase):
    def test_all_controls_and_formatting(self):
        parser = PageStrings()
        parser.feed((STATIC / "index.html").read_text(encoding="utf-8"))
        dictionary = {}
        for name in ("i18n.js", "messages.js", "member-messages.js", "model-messages.js", "mail-messages.js", "usage-messages.js", "proxy-messages.js", "setup-messages.js"):
            module = (STATIC / name).read_text(encoding="utf-8")
            for source, english in re.findall(r'^  "([^"]+)": *"([^"]+)"', module, flags=re.M):
                with self.subTest(source=source):
                    self.assertEqual(sorted(re.findall(r"{\w+}", source)), sorted(re.findall(r"{\w+}", english)))
                    self.assertNotIn(source, dictionary)
                dictionary[source] = english
        self.assertEqual(dictionary["大蓝猫知识库"], "BlueKatt-Rag")
        self.assertEqual(dictionary["基于 BlueKatt-Rag 搭建"], "Powered by BlueKatt-Rag")
        self.assertFalse(parser.strings - dictionary.keys(), parser.strings - dictionary.keys())
        for name in ("app.js", "models.js", "library-ui.js", "api-access.js", "account.js", "start.js", "branding.js", "settings.js", "mail.js", "usage.js", "model-proxy.js", "onboarding.js"):
            module = (STATIC / name).read_text(encoding="utf-8")
            phrases = set(re.findall(r'\bt\("([^"]*[一-龥][^"]*)"', module))
            self.assertFalse(phrases - dictionary.keys(), (name, phrases - dictionary.keys()))
