"""English-client behavior of the shared daily UI layer (`daily/ui.py`)."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from maapetit.agent.daily.catalog import PHONE_APPS
from maapetit.agent.daily.runtime import OCRHit
from maapetit.agent.daily.ui import GameUI, kw_in


def _hit(text: str, x: int = 600, y: int = 400) -> OCRHit:
    return OCRHit(text, (x, y, 120, 30))


class KeywordMatchTests(unittest.TestCase):
    def test_ascii_keywords_match_whole_words_case_insensitively(self) -> None:
        self.assertTrue(kw_in("Claim", "claim"))
        self.assertTrue(kw_in("Claim All", "Claim All Rewards"))
        self.assertFalse(kw_in("Claim", "Claimed"))
        self.assertFalse(kw_in("OK", "Cooking"))
        self.assertTrue(kw_in("OK", "OK"))

    def test_chinese_keywords_stay_substring_matches(self) -> None:
        self.assertTrue(kw_in("领取", "一键领取"))
        self.assertFalse(kw_in("领取", "确定"))


class PhoneAppsTests(unittest.TestCase):
    def test_english_phone_labels_are_mapped(self) -> None:
        expected = {
            "lemi_footprints": "Footprints",
            "activity_center": "Event Center",
            "little_corner": "MiniCorner",
            "star_express": "StarDash",
            "curio_shop": "Emporium",
            "stellar_bay": "Starcove",
            "friend_social": "Yoohoo",
            "memo": "Memo",
            "appearance": "My Look",
        }
        for app_id, label in expected.items():
            self.assertIn(label, PHONE_APPS[app_id], app_id)

    def test_phone_open_from_english_labels_without_templates(self) -> None:
        hits = [_hit("Emporium"), _hit("StarDash"), _hit("Starcove"), _hit("Yoohoo")]
        rt = SimpleNamespace(capture=Mock(return_value=None), ocr=Mock(return_value=hits))
        self.assertTrue(GameUI(rt).is_phone_open())
        rt.ocr = Mock(return_value=hits[:2])
        self.assertFalse(GameUI(rt).is_phone_open())


class PopupTests(unittest.TestCase):
    def _runtime(self, hits: list[OCRHit]) -> SimpleNamespace:
        return SimpleNamespace(
            stopped=False,
            capture=Mock(return_value="f"),
            ocr=Mock(return_value=hits),
            click_box=Mock(),
            click=Mock(),
            press_key=Mock(),
        )

    def test_tap_anywhere_clicks_empty_space(self) -> None:
        rt = self._runtime([_hit("Tap anywhere to claim")])
        self.assertEqual(GameUI(rt).dismiss_popups(max_attempts=1), 1)
        rt.click.assert_called_once()
        rt.click_box.assert_not_called()

    def test_english_confirm_button_is_clicked(self) -> None:
        rt = self._runtime([_hit("Confirm")])
        self.assertEqual(GameUI(rt).dismiss_popups(max_attempts=1), 1)
        rt.click_box.assert_called_once()

    def test_english_spend_buttons_are_never_clicked(self) -> None:
        rt = self._runtime([_hit("Confirm Purchase"), _hit("Buy", y=450), _hit("Top Up", y=500)])
        self.assertEqual(GameUI(rt).dismiss_popups(max_attempts=1), 0)
        rt.click_box.assert_not_called()
        rt.click.assert_not_called()

    def test_ok_does_not_match_inside_other_words(self) -> None:
        rt = self._runtime([_hit("Cooking")])
        self.assertEqual(GameUI(rt).dismiss_popups(max_attempts=1), 0)

    def test_exit_dialog_is_cancelled_in_english(self) -> None:
        rt = self._runtime([])
        cancel = _hit("Cancel", x=485, y=440)
        hits = [_hit("Exit Game?"), cancel, _hit("Exit Game", x=700, y=440)]
        self.assertTrue(GameUI(rt)._dismiss_exit_dialog(hits))
        rt.click_box.assert_called_once_with(cancel.box, post_delay=0.5)

    def test_english_network_error_is_not_treated_as_exit_dialog(self) -> None:
        rt = self._runtime([])
        hits = [_hit("Network Error, please Reconnect"), _hit("Exit Game", y=450)]
        self.assertFalse(GameUI(rt)._dismiss_exit_dialog(hits))
        rt.press_key.assert_not_called()


class ClaimVisibleRewardsTests(unittest.TestCase):
    def test_claimed_and_spend_buttons_are_skipped_in_english(self) -> None:
        rt = SimpleNamespace(
            stopped=False,
            capture=Mock(return_value="f"),
            ocr=Mock(return_value=[_hit("Claimed"), _hit("Buy", y=450), _hit("Go to", y=500)]),
            click_box=Mock(),
            click=Mock(),
            press_key=Mock(),
        )
        self.assertEqual(GameUI(rt).claim_visible_rewards(), 0)
        rt.click_box.assert_not_called()

    def test_claim_button_is_clicked(self) -> None:
        rt = SimpleNamespace(
            stopped=False,
            capture=Mock(return_value="f"),
            ocr=Mock(side_effect=[[_hit("Claim")], [], [], []]),
            click_box=Mock(),
            click=Mock(),
            press_key=Mock(),
        )
        self.assertEqual(GameUI(rt).claim_visible_rewards(max_clicks=1), 1)


if __name__ == "__main__":
    unittest.main()
