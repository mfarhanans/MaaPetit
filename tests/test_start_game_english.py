"""English-client support for `start_game` (in-game keywords, HUD-ready, launcher biz id)."""
from __future__ import annotations

import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from maapetit.agent import start_game as bootstrap
from maapetit.agent.action import start_game as action
from maapetit.agent.daily.runtime import OCRHit


class FakeRuntime:
    """Minimal `Runtime` stand-in: OCR texts per ROI are served by case-insensitive substring match."""

    def __init__(self, texts: list[str], template_hit: bool = False) -> None:
        self.texts = texts
        self.template_hit = template_hit

    def find_template(self, templates, *, roi, threshold, frame):
        return (0, 0, 10, 10) if self.template_hit else None

    def find_text(self, patterns, *, roi, frame, ignore_case=False, **_):
        patterns = [patterns] if isinstance(patterns, str) else list(patterns)
        for pattern in patterns:
            for text in self.texts:
                if (pattern.casefold() in text.casefold()) if ignore_case else (pattern in text):
                    return OCRHit(text, (0, 0, 10, 10))
        return None


class InGameReadyTests(unittest.TestCase):
    def test_hud_template_alone_is_enough(self) -> None:
        self.assertTrue(action._is_in_game_ready(FakeRuntime([], template_hit=True), "frame"))

    def test_english_hud_label_is_enough(self) -> None:
        self.assertTrue(action._is_in_game_ready(FakeRuntime(["Backpack"]), "frame"))

    def test_title_screen_is_not_ready(self) -> None:
        self.assertFalse(action._is_in_game_ready(FakeRuntime(["Start Game"]), "frame"))


class KeywordTests(unittest.TestCase):
    def test_title_button_is_found_case_insensitively(self) -> None:
        hit = FakeRuntime(["• START GAME •"]).find_text(
            action.START_KEYWORDS, roi=action.TITLE_BTN_ROI, frame="f", ignore_case=True
        )
        self.assertIsNotNone(hit)

    def test_english_tables_follow_chinese_ones(self) -> None:
        for table in (
            action.START_KEYWORDS, action.ENTER_KEYWORDS, action.RESTART_KEYWORDS, action.UPDATE_KEYWORDS,
            action.CONFIRM_KEYWORDS, action.CONTINUE_KEYWORDS, action.MAIN_HUD_KEYWORDS,
            action.PHONE_APP_KEYWORDS, action.LOGIN_MODAL_KEYWORDS, action.LOGIN_TOAST_KEYWORDS,
        ):
            self.assertTrue(any(kw.isascii() for kw in table), table)
            self.assertTrue(any(not kw.isascii() for kw in table), table)


class GameBizTests(unittest.TestCase):
    def _winreg(self, entries: dict[str, str]) -> types.ModuleType:
        mod = types.ModuleType("winreg")
        mod.HKEY_CURRENT_USER = object()

        class Key:
            def __init__(self, sub: str) -> None:
                if sub not in entries:
                    raise OSError(sub)
                self.sub = sub

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        mod.OpenKey = lambda _root, sub: Key(sub)
        mod.QueryValueEx = lambda key, _name: (entries[key.sub], 1)
        return mod

    def test_global_launcher_gets_global_biz(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            launcher = Path(tmp) / "launcher.exe"
            launcher.touch()
            game = Path(tmp) / "games" / "Petit Planet Game"
            game.mkdir(parents=True)
            entries = {bootstrap.HYP_GAME_KEYS[1][0]: str(game)}
            with patch.dict(sys.modules, {"winreg": self._winreg(entries)}):
                self.assertEqual(bootstrap.detect_game_biz(launcher), "hyg_global")

    def test_cn_launcher_and_unknown_default_to_cn(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            launcher = Path(tmp) / "launcher.exe"
            launcher.touch()
            game = Path(tmp) / "games" / "Petit Planet Game"
            game.mkdir(parents=True)
            with patch.dict(sys.modules, {"winreg": self._winreg({bootstrap.HYP_GAME_KEYS[0][0]: str(game)})}):
                self.assertEqual(bootstrap.detect_game_biz(launcher), "hyg_cn")
            with patch.dict(sys.modules, {"winreg": self._winreg({})}):
                self.assertEqual(bootstrap.detect_game_biz(launcher), "hyg_cn")

    def test_entry_under_another_launcher_is_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as other:
            launcher = Path(tmp) / "launcher.exe"
            launcher.touch()
            entries = {bootstrap.HYP_GAME_KEYS[1][0]: str(Path(other) / "games" / "x")}
            with patch.dict(sys.modules, {"winreg": self._winreg(entries)}):
                self.assertEqual(bootstrap.detect_game_biz(launcher), "hyg_cn")


if __name__ == "__main__":
    unittest.main()
