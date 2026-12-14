"""English-client behavior of the daily modules (`daily/modules.py`, `daily/t1_modules.py`)."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from maapetit.agent.daily import keywords as kw
from maapetit.agent.daily.catalog import PHONE_APPS, classify_daily_mission, route_for_daily_mission
from maapetit.agent.daily.modules import (
    run_activity_center,
    run_daily_shop_freebies,
    run_letter_box,
    run_lemi_footprints,
    run_little_corner,
    run_vip_card,
)
from maapetit.agent.daily.runtime import OCRHit
from maapetit.agent.daily.t1_modules import (
    _extract_ratio_near_crop,
    run_crop_market,
    run_galactic_bazaar,
    run_luca_tree_check,
    run_npc_daily_social,
    run_rebel_open_stone,
    run_scarecrow_delegation,
    run_star_express,
)
from maapetit.agent.daily.ui import GameUI, click_kw, find_kw


class FakeRuntime:
    """OCR shows a fixed set of lines; clicks are recorded by the text of the line that was hit."""

    def __init__(self, texts: list[str], *, template_box=None) -> None:
        self.hits = [OCRHit(t, (10 + 150 * i, 100 + 40 * i, 140, 30)) for i, t in enumerate(texts)]
        self.stopped = False
        self.clicked: list[str] = []
        self.points: list[tuple[int, int]] = []
        self.keys: list[str] = []
        self.template_box = template_box
        self.log = Mock()
        self.diagnostic = Mock()
        self.sleep = Mock()
        self.swipe = Mock()
        self.ui = SimpleNamespace(
            open_phone_app=Mock(return_value=True),
            open_phone=Mock(return_value=True),
            claim_visible_rewards=Mock(return_value=0),
            dismiss_popups=Mock(return_value=0),
            ensure_main_hud=Mock(return_value=True),
            close_page=Mock(),
        )

    def capture(self):
        return None

    def ocr(self, *, roi=None, frame=None):
        return list(self.hits)

    def _text_of(self, box) -> str:
        return next(h.text for h in self.hits if h.box == tuple(box))

    def click_box(self, box, *, post_delay=0.45) -> bool:
        self.clicked.append(self._text_of(box))
        return True

    def click(self, x, y, *, post_delay=0.45) -> bool:
        self.points.append((x, y))
        return True

    def press_key(self, key, *, post_delay=0.45, **_kw) -> bool:
        self.keys.append(key)
        return True

    def find_template(self, templates, **_kw):
        return self.template_box

    # Chinese-only code paths still use the runtime's plain substring matching.
    def find_text(self, patterns, *, roi=None, frame=None, exact=False, regex=False, ignore_case=False):
        pattern_list = [patterns] if isinstance(patterns, str) else list(patterns)
        for pattern in pattern_list:
            for hit in self.hits:
                if pattern in hit.text:
                    return hit
        return None

    def click_text(self, patterns, *, roi=None, post_delay=0.65, **_kw):
        hit = self.find_text(patterns)
        if hit is None:
            return None
        self.click_box(hit.box)
        return hit


def _claim_kwargs(rt: FakeRuntime) -> dict:
    return rt.ui.claim_visible_rewards.call_args.kwargs


class KeywordTableTests(unittest.TestCase):
    def test_guess_tables_are_english_only_and_non_empty(self) -> None:
        for name in dir(kw):
            if not name.endswith("_GUESS"):
                continue
            value = getattr(kw, name)
            # Dict tables pair a Chinese canonical name with English aliases; check the English side.
            if isinstance(value, dict):
                entries = tuple(k for k, v in value.items() if k.isascii()) + tuple(
                    a for v in value.values() for a in ((v,) if isinstance(v, str) else v)
                )
                if all(k.isascii() for k in value):
                    entries = tuple(value)
            else:
                entries = tuple(value)
            self.assertTrue(entries, name)
            for entry in entries:
                self.assertTrue(entry.isascii(), f"{name}: {entry!r}")

    def test_chinese_only_tables_stay_chinese_only(self) -> None:
        for name in (
            "ANCHOR_ITEM", "ANCHOR_LIMIT", "ANCHOR_BUY",
            "BAZAAR_WHEEL", "BAZAAR_WHEEL_START", "BAZAAR_CHAT",
            "NPC_GIFT_BUTTON", "NPC_GIFT_LIMIT", "NPC_GIFT_SEND",
        ):
            for entry in getattr(kw, name):
                self.assertFalse(entry.isascii(), f"{name}: {entry!r}")

    def test_spend_and_redirect_words_are_forbidden_while_claiming(self) -> None:
        for word in ("Go", "Buy", "Top Up", "Unlock", "Redeem", "Draw"):
            self.assertIn(word, kw.FORBID_EN)

    def test_phone_apps_cover_verified_english_labels(self) -> None:
        for app_id, label in (("camera", "Camera"), ("photo_album", "Album"), ("planet_build", "Planetmaker")):
            self.assertIn(label, PHONE_APPS[app_id])


class FindKwTests(unittest.TestCase):
    def test_whole_word_and_case_insensitive(self) -> None:
        rt = FakeRuntime(["Unlike", "Liked", "like"])
        self.assertEqual(find_kw(rt, ("Like",)).text, "like")
        self.assertIsNone(find_kw(FakeRuntime(["Unlike", "Liked"]), ("Like",)))

    def test_click_kw_clicks_the_matching_line(self) -> None:
        rt = FakeRuntime(["Daily", "Ongoing"])
        self.assertIsNotNone(click_kw(rt, ("ongoing",)))
        self.assertEqual(rt.clicked, ["Ongoing"])

    def test_claim_skips_lines_with_go_or_redeem(self) -> None:
        rt = SimpleNamespace(
            stopped=False,
            capture=Mock(return_value="f"),
            ocr=Mock(side_effect=[[OCRHit("Claim and Redeem", (1, 1, 50, 20))], []]),
            click_box=Mock(return_value=True),
        )
        self.assertEqual(GameUI(rt).claim_visible_rewards(max_clicks=1), 0)
        rt.click_box.assert_not_called()


class DailyListModuleTests(unittest.TestCase):
    def test_vip_card_claims_from_english_banner(self) -> None:
        rt = FakeRuntime(["Monthly Card", "Claim"])
        result = run_vip_card(rt, {})
        self.assertEqual(result.status, "done")
        rt.ui.claim_visible_rewards.assert_called_once()
        self.assertIn("Claim", _claim_kwargs(rt)["keywords"])

    def test_activity_center_visits_english_pills_and_forbids_spend_and_makeup(self) -> None:
        rt = FakeRuntime(["Seven Cups", "Planet Growth", "A", "Discover"])
        result = run_activity_center(rt, {})
        self.assertEqual(result.status, "done")
        self.assertEqual(rt.clicked, ["Seven Cups", "Planet Growth"])
        forbid = _claim_kwargs(rt)["forbid_keywords"]
        for word in ("Make-up", "Go", "Buy", "Redeem", "Draw", "Unlock", "Top Up"):
            self.assertIn(word, forbid)

    def test_activity_center_allows_makeup_only_when_configured(self) -> None:
        rt = FakeRuntime(["Seven Cups"])
        run_activity_center(rt, {"allow_makeup_signin": True})
        self.assertNotIn("Make-up", _claim_kwargs(rt)["forbid_keywords"])
        self.assertIn("Buy", _claim_kwargs(rt)["forbid_keywords"])

    def test_lemi_footprints_clicks_english_tabs(self) -> None:
        rt = FakeRuntime(["Daily", "Ongoing"])
        result = run_lemi_footprints(rt, {})
        self.assertEqual(result.status, "done")
        self.assertEqual(rt.clicked, ["Daily", "Ongoing"])
        rt.ui.open_phone_app.assert_called_once()
        self.assertIn("Footprints", rt.ui.open_phone_app.call_args.kwargs["extra_aliases"])

    def test_letter_box_uses_puffpost_header_and_claim_all(self) -> None:
        rt = FakeRuntime(["PuffPost Box", "General", "Claim All", "Delete Read"])
        result = run_letter_box(rt, {})
        self.assertEqual(result.status, "done")
        self.assertEqual(rt.clicked, ["PuffPost Box", "Claim All"])

    def test_letter_box_deletes_read_only_when_configured(self) -> None:
        rt = FakeRuntime(["PuffPost Box", "Claim All", "Delete Read", "Confirm"])
        run_letter_box(rt, {"delete_read_mail": True})
        self.assertEqual(rt.clicked, ["PuffPost Box", "Claim All", "Delete Read", "Confirm"])

    def test_letter_box_falls_back_to_the_phone_dock_icon(self) -> None:
        rt = FakeRuntime(["Backpack"], template_box=(360, 600, 40, 30))
        result = run_letter_box(rt, {})
        self.assertEqual(result.status, "done")
        self.assertEqual(rt.points, [(380, 615)])
        rt.ui.open_phone.assert_called_once()

    def test_letter_box_skips_when_nothing_is_found(self) -> None:
        rt = FakeRuntime(["Backpack"])
        self.assertEqual(run_letter_box(rt, {}).status, "skipped")
        self.assertEqual(rt.points, [])

    def test_little_corner_likes_but_never_unlikes(self) -> None:
        rt = FakeRuntime(["Unlike", "Like", "Rewards"])
        result = run_little_corner(rt, {"little_corner_browse_count": 1})
        self.assertEqual(result.status, "done")
        self.assertEqual(rt.clicked, ["Like", "Rewards"])

    def test_daily_shop_english_only_touches_free_items(self) -> None:
        rt = FakeRuntime(["Daily", "Free", "Buy", "Exchange", "Confirm", "Recommended"])
        result = run_daily_shop_freebies(rt, {"buy_star_anchors": 3})
        self.assertEqual(result.status, "done")
        self.assertEqual(rt.clicked, ["Daily", "Recommended"])
        self.assertIn("Free", _claim_kwargs(rt)["keywords"])
        for word in ("Buy", "Purchase", "Exchange", "Top Up", "Sold Out", "$"):
            self.assertIn(word, _claim_kwargs(rt)["forbid_keywords"])


class T1ModuleTests(unittest.TestCase):
    def test_star_express_accepts_english_orders_and_never_refreshes(self) -> None:
        rt = FakeRuntime(["StarDash", "Local Orders", "Refresh", "Accept Order"])
        result = run_star_express(rt, {"star_express_max_orders": 2})
        self.assertEqual(result.status, "done")
        self.assertEqual(rt.clicked.count("Accept Order"), 2)
        self.assertNotIn("Refresh", rt.clicked)
        self.assertIn("Refresh", _claim_kwargs(rt)["forbid_keywords"])

    def test_star_express_stops_when_everything_is_delivered(self) -> None:
        rt = FakeRuntime(["All delivered", "Accept Order"])
        result = run_star_express(rt, {})
        self.assertIn("上限", result.summary)
        self.assertNotIn("Accept Order", rt.clicked)

    def test_crop_ratio_is_found_through_english_alias(self) -> None:
        hits = [OCRHit("Wheat", (100, 200, 80, 30)), OCRHit("180%", (300, 205, 60, 30))]
        self.assertIsNone(_extract_ratio_near_crop(hits, "小麦"))
        self.assertEqual(_extract_ratio_near_crop(hits, "小麦", ("Wheat",)), 180)

    def test_crop_market_sells_only_above_threshold(self) -> None:
        rt = FakeRuntime(["Glenn's Market", "Wheat", "180%", "Sell All", "Confirm"])
        result = run_crop_market(rt, {"crop_market_min_ratio": 150})
        self.assertEqual(result.status, "done")
        self.assertEqual(rt.clicked, ["Glenn's Market", "Wheat", "Sell All", "Confirm"])
        rt = FakeRuntime(["Glenn's Market", "Wheat", "120%", "Sell All"])
        run_crop_market(rt, {"crop_market_min_ratio": 150})
        self.assertEqual(rt.clicked, ["Glenn's Market"])

    def test_scarecrow_english_panel_and_watering(self) -> None:
        rt = FakeRuntime(["Scarecrow", "Field Management", "Water All"])
        result = run_scarecrow_delegation(rt, {})
        self.assertEqual(result.status, "done")
        self.assertEqual(rt.clicked, ["Field Management", "Water All"])

    def test_galactic_bazaar_never_touches_the_wheel_on_english(self) -> None:
        rt = FakeRuntime(["Galactic Bazaar", "Daily Social", "Fortune Wheel", "Free", "Start"])
        result = run_galactic_bazaar(rt, {"bazaar_auto_chat": True})
        self.assertEqual(result.status, "done")
        for text in rt.clicked:
            self.assertNotIn(text, ("Fortune Wheel", "Free", "Start"))
        self.assertIn("Daily Social", rt.clicked)

    def test_rebel_opens_stones_but_never_guess_stone(self) -> None:
        rt = FakeRuntime(["Rebel", "Guess Stone", "Open Stone", "Confirm"])
        result = run_rebel_open_stone(rt, {})
        self.assertEqual(result.status, "done")
        self.assertNotIn("Guess Stone", rt.clicked)
        self.assertEqual(rt.clicked.count("Open Stone"), 3)

    def test_rebel_stops_when_the_daily_limit_text_is_shown(self) -> None:
        rt = FakeRuntime(["Rebel", "Come back tomorrow", "Open Stone"])
        run_rebel_open_stone(rt, {})
        self.assertEqual(rt.clicked, [])

    def test_npc_social_chats_but_never_gifts_on_english(self) -> None:
        rt = FakeRuntime(["Talk", "Gift", "Send"])
        result = run_npc_daily_social(rt, {"npc_gift_enabled": True})
        self.assertEqual(result.status, "done")
        self.assertEqual(rt.clicked, ["Talk"])

    def test_npc_social_ignores_the_multiplayer_chat_button(self) -> None:
        rt = FakeRuntime(["Chat"])
        self.assertEqual(run_npc_daily_social(rt, {}).status, "skipped")

    def test_luca_tree_waters_or_reports_not_ready(self) -> None:
        rt = FakeRuntime(["Luca Tree", "Water the Luca Tree"])
        result = run_luca_tree_check(rt, {})
        self.assertEqual(rt.clicked, ["Water the Luca Tree"])
        self.assertIn("浇灌", result.summary)
        rt = FakeRuntime(["Luca Tree", "Water the Luca Tree", "Not enough Luca drops"])
        self.assertIn("尚未攒满", run_luca_tree_check(rt, {}).summary)
        self.assertEqual(run_luca_tree_check(FakeRuntime(["Backpack"]), {}).status, "skipped")


class MissionRouterTests(unittest.TestCase):
    def test_english_cues_map_to_the_chinese_tiers_and_routes(self) -> None:
        self.assertEqual(classify_daily_mission("Photography Master"), "A")
        self.assertEqual(route_for_daily_mission("Photography Master"), "quick_photo")
        self.assertEqual(route_for_daily_mission("Delivery Expert"), "star_express")
        self.assertIsNone(classify_daily_mission("Fish with a friend"))

    def test_chinese_titles_still_classify(self) -> None:
        self.assertEqual(classify_daily_mission("摄影达人"), "A")
        self.assertEqual(route_for_daily_mission("摄影达人"), "quick_photo")


if __name__ == "__main__":
    unittest.main()
