from __future__ import annotations

import ast
import json
import os
from pathlib import Path
from string import Formatter
import re
import tempfile
import unittest
from unittest import mock

from maapetit.agent import i18n

ROOT = Path(__file__).resolve().parents[1]
AGENT_DIR = ROOT / "src" / "maapetit" / "agent"
CATALOG_DIR = ROOT / "resource" / "i18n"
CJK_RE = re.compile(r"[一-鿿　-〿＀-￯]")
KEY_RE = re.compile(r"^[a-z0-9_]+(\.[a-z0-9_]+)+$")

# Call name -> index of the positional argument that carries log text.
LOG_ARGS = {"log": 0, "notify": 0, "print": 0, "write_message": 0, "diagnostic": 1}
# Files that still pass Chinese literals straight to a log call (path relative to agent/).
UNMIGRATED: frozenset[str] = frozenset()


def _catalog(language: str) -> dict[str, str]:
    return json.loads((CATALOG_DIR / f"agent.{language}.json").read_text(encoding="utf-8"))


def _fields(text: str) -> set[tuple[str, str, str]]:
    """(name, conversion, format spec) of every placeholder; empty for text without any."""
    try:
        parsed = list(Formatter().parse(text))
    except ValueError:
        return set()
    return {(name, conv or "", spec or "") for _, name, spec, conv in parsed if name is not None}


def _agent_trees():
    for path in sorted(AGENT_DIR.rglob("*.py")):
        yield path.relative_to(AGENT_DIR).as_posix(), ast.parse(path.read_text(encoding="utf-8"))


def _call_name(call: ast.Call) -> str | None:
    func = call.func
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)


def _chinese_leaves(node: ast.AST):
    """Yield string literals holding Chinese that would be logged as written."""
    if isinstance(node, (ast.Constant, ast.JoinedStr)):
        if any(isinstance(c, ast.Constant) and isinstance(c.value, str) and CJK_RE.search(c.value)
               for c in ast.walk(node)):
            yield node
    elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        yield from _chinese_leaves(node.left)
        yield from _chinese_leaves(node.right)
    elif isinstance(node, ast.IfExp):
        yield from _chinese_leaves(node.body)
        yield from _chinese_leaves(node.orelse)


def _tr_calls():
    for rel, tree in _agent_trees():
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and _call_name(node) == "tr" and node.args:
                yield rel, node


class CatalogTests(unittest.TestCase):
    def test_catalogs_have_the_same_keys(self):
        zh, en = _catalog("zh_cn"), _catalog("en_us")
        self.assertEqual(sorted(set(zh) - set(en)), [], "missing from en_us")
        self.assertEqual(sorted(set(en) - set(zh)), [], "missing from zh_cn")

    def test_keys_are_namespaced_and_texts_are_plain_strings(self):
        for language in ("zh_cn", "en_us"):
            for key, text in _catalog(language).items():
                with self.subTest(language=language, key=key):
                    self.assertRegex(key, KEY_RE)
                    self.assertIsInstance(text, str)
                    self.assertTrue(text.strip())

    def test_placeholders_match_between_languages(self):
        zh, en = _catalog("zh_cn"), _catalog("en_us")
        for key in zh.keys() & en.keys():
            with self.subTest(key=key):
                self.assertEqual(_fields(zh[key]), _fields(en[key]))

    def test_english_text_has_no_chinese(self):
        for key, text in _catalog("en_us").items():
            with self.subTest(key=key):
                self.assertIsNone(CJK_RE.search(text))


class TranslatorTests(unittest.TestCase):
    def setUp(self):
        # Keep these cases independent of any client config on the test machine.
        patcher = mock.patch.object(i18n, "config_language", return_value="")
        patcher.start()
        self.addCleanup(patcher.stop)

    CATALOGS = {
        "zh_cn": {"a.b": "你好 {name}", "a.only_zh": "仅中文", "a.fmt": "{n:.1f} 秒", "a.plain": "括号{}"},
        "en_us": {"a.b": "Hello {name}", "a.fmt": "{n:.1f} s", "a.plain": "braces{}"},
    }

    def _tr(self, language: str, key: str, **params):
        env = {i18n.ENV_VAR: language} if language else {}
        with mock.patch.dict(os.environ, env, clear=False), \
                mock.patch.object(i18n, "load_catalog", side_effect=lambda lang: self.CATALOGS[lang]):
            if not language:
                os.environ.pop(i18n.ENV_VAR, None)
            return i18n.tr(key, **params)

    def test_language_selection(self):
        cases = {"": "zh_cn", "zh_cn": "zh_cn", "zh_tw": "zh_cn", "zh-CN": "zh_cn",
                 "en_us": "en_us", "ja_jp": "en_us", "ko_kr": "en_us", " EN_US ": "en_us"}
        for raw, expected in cases.items():
            with self.subTest(raw=raw), mock.patch.dict(os.environ, {i18n.ENV_VAR: raw}):
                self.assertEqual(i18n.current_language(), expected)

    def test_unset_language_uses_chinese(self):
        self.assertEqual(self._tr("", "a.b", name="X"), "你好 X")

    def test_english_and_format_specs(self):
        self.assertEqual(self._tr("en_us", "a.b", name="X"), "Hello X")
        self.assertEqual(self._tr("en_us", "a.fmt", n=1.25), "1.2 s")
        self.assertEqual(self._tr("zh_cn", "a.fmt", n=1.25), "1.2 秒")

    def test_text_without_params_is_not_formatted(self):
        self.assertEqual(self._tr("en_us", "a.plain"), "braces{}")

    def test_missing_english_falls_back_to_chinese_then_key(self):
        self.assertEqual(self._tr("en_us", "a.only_zh"), "仅中文")
        self.assertEqual(self._tr("en_us", "a.unknown"), "a.unknown")
        self.assertEqual(self._tr("zh_cn", "a.unknown", x=1), "a.unknown")

    def test_mismatched_params_do_not_raise(self):
        self.assertEqual(self._tr("en_us", "a.b"), "Hello {name}")
        self.assertEqual(self._tr("en_us", "a.b", other=1), "Hello {name}")
        self.assertEqual(self._tr("en_us", "a.fmt", n="text"), "{n:.1f} s")

    def test_missing_catalog_file_yields_empty_catalog(self):
        i18n.load_catalog.cache_clear()
        with mock.patch.object(i18n, "app_root", return_value=ROOT / "does-not-exist"):
            self.assertEqual(i18n.load_catalog("en_us"), {})
        i18n.load_catalog.cache_clear()

    def test_real_catalogs_load_and_are_cached(self):
        i18n.load_catalog.cache_clear()
        self.assertEqual(i18n.load_catalog("zh_cn"), _catalog("zh_cn"))
        self.assertIs(i18n.load_catalog("zh_cn"), i18n.load_catalog("zh_cn"))


class SourceTests(unittest.TestCase):
    def test_log_calls_carry_no_chinese_literals(self):
        offenders = []
        for rel, tree in _agent_trees():
            if rel in UNMIGRATED:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                index = LOG_ARGS.get(_call_name(node) or "")
                if index is None or len(node.args) <= index:
                    continue
                offenders += [f"{rel}:{leaf.lineno}" for leaf in _chinese_leaves(node.args[index])]
        self.assertEqual(offenders, [], "wrap these in tr() and add catalog entries")

    def test_unmigrated_list_has_no_stale_entries(self):
        files = {rel for rel, _ in _agent_trees()}
        self.assertLessEqual(UNMIGRATED, files)

    def test_tr_keys_exist_and_params_match_the_catalog(self):
        zh, en = _catalog("zh_cn"), _catalog("en_us")
        for rel, call in _tr_calls():
            key = call.args[0]
            if not (isinstance(key, ast.Constant) and isinstance(key.value, str)):
                continue
            where = f"{rel}:{call.lineno} {key.value}"
            self.assertIn(key.value, zh, where)
            self.assertIn(key.value, en, where)
            if any(kw.arg is None for kw in call.keywords):
                continue
            passed = {kw.arg for kw in call.keywords}
            for catalog in (zh, en):
                self.assertEqual(passed, {name for name, _, _ in _fields(catalog[key.value])}, where)

    def test_every_catalog_key_is_used(self):
        # Keys may also sit in lookup tables (for example item names), so any string constant counts.
        constants = {node.value for _, tree in _agent_trees() for node in ast.walk(tree)
                     if isinstance(node, ast.Constant) and isinstance(node.value, str)}
        self.assertEqual(sorted(set(_catalog("zh_cn")) - constants), [], "unused catalog keys")


class ConfigLanguageFallbackTests(unittest.TestCase):
    """Agent processes started without PI_CLIENT_LANGUAGE use the saved GUI language."""

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.object(i18n, "app_root", return_value=self.root))
        self.enterContext(mock.patch.object(i18n, "load_catalog", side_effect=_catalog))
        env = self.enterContext(mock.patch.dict(os.environ))
        env.pop(i18n.ENV_VAR, None)
        i18n.config_language.cache_clear()
        self.addCleanup(i18n.config_language.cache_clear)

    def _write_config(self, text: str) -> None:
        path = self.root / "config" / "mxu-MaaPetit.json"
        path.parent.mkdir()
        path.write_text(text, encoding="utf-8")

    def test_missing_env_uses_config_language(self):
        self._write_config(json.dumps({"settings": {"language": "en-US"}}))
        self.assertEqual(i18n.current_language(), "en_us")
        self.assertEqual(i18n.tr("start_game.detecting"), _catalog("en_us")["start_game.detecting"])

    def test_empty_env_uses_config_language(self):
        self._write_config(json.dumps({"settings": {"language": "en-US"}}))
        os.environ[i18n.ENV_VAR] = "  "
        self.assertEqual(i18n.current_language(), "en_us")

    def test_chinese_config_language(self):
        self._write_config(json.dumps({"settings": {"language": "zh-CN"}}))
        self.assertEqual(i18n.current_language(), "zh_cn")

    def test_env_wins_over_config(self):
        self._write_config(json.dumps({"settings": {"language": "en-US"}}))
        os.environ[i18n.ENV_VAR] = "zh_cn"
        self.assertEqual(i18n.current_language(), "zh_cn")

    def test_unusable_config_falls_back_to_chinese(self):
        cases = {"missing": None, "corrupt": "{not json", "not an object": "[1]",
                 "no settings": "{}", "settings not an object": '{"settings": 3}',
                 "language not a string": '{"settings": {"language": 7}}'}
        for name, text in cases.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp,                     mock.patch.object(i18n, "app_root", return_value=Path(tmp)):
                self.root = Path(tmp)
                if text is not None:
                    self._write_config(text)
                i18n.config_language.cache_clear()
                self.assertEqual(i18n.current_language(), "zh_cn")
                self.assertIsInstance(i18n.tr("start_game.detecting"), str)


if __name__ == "__main__":
    unittest.main()
