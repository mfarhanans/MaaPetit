"""English client support for the daily claim tasks (phone grid, page detection, safe claim buttons)."""
from __future__ import annotations

from dataclasses import dataclass
import unittest

import numpy as np

from maapetit.agent.action import claim_tasks
from maapetit.agent.claim_assist import (
    ENCYCLOPEDIA_HEADER_ROI,
    REWARD_POPUP_PROMPT_ROI,
    has_reward_popup,
    is_encyclopedia_main_header,
    is_encyclopedia_value_header,
    load_resource_bgr,
)
from tests.test_claim_tasks import _FakeClaimRuntime, _FakeHit


@dataclass(frozen=True)
class _Hit:
    text: str
    box: tuple[int, int, int, int] = (0, 0, 10, 10)


def _substring_ocr(visible: dict[tuple[int, int, int, int], str]):
    """OCR double: a ROI shows one text line; matching is by substring like the real Runtime."""

    def handler(screen, kws, roi, exact):
        del screen
        text = visible.get(roi)
        if text is None:
            return None
        for kw in kws:
            if (text == kw) if exact else (kw in text):
                return _FakeHit(text, (100, 100, 80, 24))
        return None

    return handler


class EnglishKeywordTests(unittest.TestCase):
    def test_phone_grid_labels_seen_on_the_english_client_are_recognised(self) -> None:
        for label in ("Emporium", "Starsea Call", "Footprints", "Omnidex", "StarDash", "MiniCorner"):
            with self.subTest(label=label):
                self.assertIn(label, claim_tasks.PHONE_APP_KEYWORDS)
        self.assertIn("Event Center", claim_tasks.EVENTS_KEYWORDS)

    def test_phone_is_open_from_an_english_app_label(self) -> None:
        blank = np.full((720, 1280, 3), 40, dtype=np.uint8)
        rt = _FakeClaimRuntime(
            frame_factory=lambda _s: blank,
            ocr_handler=_substring_ocr({claim_tasks.PHONE_APPS_ROI: "Omnidex"}),
        )
        self.assertTrue(claim_tasks._is_phone_open(rt, blank))
        rt_empty = _FakeClaimRuntime(frame_factory=lambda _s: blank, ocr_handler=_substring_ocr({}))
        self.assertFalse(claim_tasks._is_phone_open(rt_empty, blank))

    def test_encyclopedia_headers_in_english(self) -> None:
        blank = np.full((720, 1280, 3), 40, dtype=np.uint8)
        main = _FakeClaimRuntime(ocr_handler=_substring_ocr({ENCYCLOPEDIA_HEADER_ROI: "Omnidex"}))
        self.assertTrue(is_encyclopedia_main_header(main, blank))
        self.assertFalse(is_encyclopedia_value_header(main, blank))
        value = _FakeClaimRuntime(ocr_handler=_substring_ocr({ENCYCLOPEDIA_HEADER_ROI: "Omnidex Collection Value"}))
        self.assertFalse(is_encyclopedia_main_header(value, blank))
        self.assertTrue(is_encyclopedia_value_header(value, blank))

    def test_reward_popup_prompt_in_english(self) -> None:
        blank = np.full((720, 1280, 3), 40, dtype=np.uint8)
        rt = _FakeClaimRuntime(ocr_handler=_substring_ocr({REWARD_POPUP_PROMPT_ROI: "Tap anywhere to continue"}))
        self.assertTrue(has_reward_popup(rt, blank))


class EnglishPageDetectionTests(unittest.TestCase):
    def _subpage_frame(self) -> np.ndarray:
        frame = np.full((720, 1280, 3), 40, dtype=np.uint8)
        close = load_resource_bgr("ui/close_x.png")
        assert close is not None
        x, y, w, h = claim_tasks.CLOSE_X_ROI
        ch, cw = close.shape[:2]
        frame[y + 10 : y + 10 + ch, x + 10 : x + 10 + cw] = close
        return frame

    def test_wait_page_accepts_an_english_header(self) -> None:
        blank = np.full((720, 1280, 3), 40, dtype=np.uint8)
        rt = _FakeClaimRuntime(
            frame_factory=lambda _s: blank,
            ocr_handler=_substring_ocr({claim_tasks.EVENTS_HEADER_ROI: "Event Center"}),
        )
        self.assertTrue(claim_tasks._wait_page(rt, claim_tasks.EVENTS_KEYWORDS, claim_tasks.EVENTS_HEADER_ROI, timeout=0.2))

    def test_wait_page_falls_back_to_any_subpage_with_a_close_button(self) -> None:
        frame = self._subpage_frame()
        rt = _FakeClaimRuntime(frame_factory=lambda _s: frame, ocr_handler=_substring_ocr({}))
        self.assertTrue(claim_tasks._wait_page(rt, claim_tasks.MAIL_HEADER_KEYWORDS, (20, 15, 480, 120), timeout=0.2))

    def test_wait_page_times_out_on_a_plain_screen(self) -> None:
        blank = np.full((720, 1280, 3), 40, dtype=np.uint8)
        rt = _FakeClaimRuntime(frame_factory=lambda _s: blank, ocr_handler=_substring_ocr({}))
        self.assertFalse(claim_tasks._wait_page(rt, claim_tasks.MAIL_HEADER_KEYWORDS, (20, 15, 480, 120), timeout=0.2))


class SafeClaimButtonTests(unittest.TestCase):
    def test_english_claim_buttons_are_picked(self) -> None:
        for text in ("Claim", "Claim All", "claim all", "Check In"):
            with self.subTest(text=text):
                hit = claim_tasks.pick_safe_claim_hit([_Hit("Event rules"), _Hit(text)])
                self.assertIsNotNone(hit)
                assert hit is not None
                self.assertEqual(hit.text, text)

    def test_spend_and_redirect_buttons_are_never_picked(self) -> None:
        for text in ("Buy", "Go to", "Unlock", "Redeem", "Top Up", "Purchase Claim"):
            with self.subTest(text=text):
                self.assertIsNone(claim_tasks.pick_safe_claim_hit([_Hit(text)]))

    def test_long_descriptive_lines_are_not_buttons(self) -> None:
        self.assertIsNone(claim_tasks.pick_safe_claim_hit([_Hit("Claim your reward after completing three tasks")]))

    def test_chinese_buttons_keep_working(self) -> None:
        hit = claim_tasks.pick_safe_claim_hit([_Hit("前往"), _Hit("领取")])
        assert hit is not None
        self.assertEqual(hit.text, "领取")
        self.assertIsNone(claim_tasks.pick_safe_claim_hit([_Hit("购买领取")]))



class SevenTeaAndFootprintsTests(unittest.TestCase):
    def _frame_with_badge(self, cx: int, cy: int, *, big: bool) -> np.ndarray:
        frame = np.full((720, 1280, 3), (60, 170, 200), dtype=np.uint8)  # plain gold-ish card colour (BGR)
        by = cy - (126 if big else 58)
        frame[by - 12 : by + 12, cx + 34 : cx + 58] = (70, 100, 255)  # orange-red gift badge (BGR)
        return frame

    def test_only_a_badged_card_is_claimable(self) -> None:
        cards = claim_tasks.SEVEN_TEA_CARDS
        for idx, (cx, cy) in enumerate(cards):
            big = idx == len(cards) - 1
            with self.subTest(card=idx + 1):
                frame = self._frame_with_badge(cx, cy, big=big)
                self.assertTrue(claim_tasks._is_card_claimable(frame, cx, cy, big=big))
                plain = np.full((720, 1280, 3), (60, 170, 200), dtype=np.uint8)
                self.assertFalse(claim_tasks._is_card_claimable(plain, cx, cy, big=big))

    def test_english_footprints_tabs_and_hints(self) -> None:
        from maapetit.agent import claim_assist

        self.assertIn("Ongoing", claim_assist.FOOTPRINTS_HEADER_KEYWORDS)
        self.assertIn("Daily", claim_assist.FOOTPRINTS_DAILY_TAB_KEYWORDS)
        self.assertIn("Ongoing", claim_assist.FOOTPRINTS_PERM_TAB_KEYWORDS)
        self.assertIn("Daily Footprints", claim_assist.FOOTPRINTS_DAILY_HINT_KEYWORDS)
        self.assertIn("Laps Around the Planet", claim_assist.FOOTPRINTS_DAILY_HINT_KEYWORDS)
        self.assertIn("每日", claim_assist.FOOTPRINTS_DAILY_TAB_KEYWORDS)

if __name__ == "__main__":
    unittest.main()
