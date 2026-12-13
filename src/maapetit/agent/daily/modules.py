"""Modular T0/T1 daily routines and unified module registry for 《星布谷地》."""
from __future__ import annotations

from typing import Any, Callable

from .catalog import (
    ACTIVITY_DAILY_TABS,
    ModuleResult,
    STAR_ANCHOR_DAILY_LIMIT,
    classify_daily_mission,
)
from .keywords import (
    ACTIVITY_ALIASES, ACTIVITY_CLAIM, ACTIVITY_CLAIM_GUESS, ACTIVITY_TABS_EN, ACTIVITY_TABS_GUESS,
    CONFIRM, CONFIRM_GUESS, FOOTPRINT_ALIASES, FOOTPRINT_TABS, FOOTPRINT_TABS_GUESS, FORBID_EN,
    LETTER_BOX_ENTRY, LETTER_BOX_PROMPT, LITTLE_CORNER_ALIASES, LITTLE_LIKE, LITTLE_LIKE_GUESS,
    LITTLE_REWARDS, LITTLE_REWARDS_GUESS, MAIL_CLAIM_ALL, MAIL_CLAIM_ALL_GUESS, MAIL_DELETE_READ,
    MAIL_DELETE_READ_GUESS, MAKEUP_EN, SHOP_FORBID, SHOP_FORBID_GUESS, SHOP_FREE, SHOP_FREE_GUESS,
    SHOP_TABS, SHOP_TABS_GUESS, ANCHOR_BUY, ANCHOR_ITEM, ANCHOR_LIMIT, VIP_BANNER, VIP_BANNER_GUESS,
    VIP_CLAIM, VIP_CLAIM_GUESS, kw_in,
)
from .runtime import Runtime
from .ui import PHONE_DOCK_ROI, PHONE_DOCK_TEMPLATES, click_kw, find_kw
from maapetit.agent.i18n import tr


def run_vip_card(runtime: Runtime, config: dict[str, Any]) -> ModuleResult:
    """Claim daily 种星月卡 reward popup or clear startup modals."""
    del config
    runtime.log(tr("daily_mod.vip_start"))
    actions = 0
    frame = runtime.capture()
    hits = runtime.ocr(frame=frame)
    vip_visible = any(
        any(kw_in(kw, hit.text) for kw in VIP_BANNER + VIP_BANNER_GUESS)
        for hit in hits
    )
    if vip_visible:
        actions += runtime.ui.claim_visible_rewards(
            keywords=VIP_CLAIM + VIP_CLAIM_GUESS,
            max_clicks=3,
        )
        runtime.ui.dismiss_popups(max_attempts=3)
        return ModuleResult(tr("daily_mod.label_vip"), "done", tr("daily_mod.vip_handled", actions=actions))

    dismissed = runtime.ui.dismiss_popups(max_attempts=3)
    if dismissed > 0:
        return ModuleResult(tr("daily_mod.label_vip"), "done", tr("daily_mod.vip_cleared", dismissed=dismissed))
    return ModuleResult(tr("daily_mod.label_vip"), "done", tr("daily_mod.vip_none"))


def _tab_matches(tab_name: str, text: str) -> bool:
    """Chinese tabs match on their first four characters; English tabs match case-insensitively."""
    if tab_name.isascii():
        return len(text) >= 4 and (tab_name.casefold() in text.casefold() or text.casefold() in tab_name.casefold())
    return tab_name[:4] in text or text in tab_name


def run_activity_center(runtime: Runtime, config: dict[str, Any]) -> ModuleResult:
    """Open 活动中心 and claim daily sign-in / milestone rewards (never spends 络米 on 补签)."""
    allow_makeup = bool(config.get("allow_makeup_signin", False))
    runtime.log(tr("daily_mod.ac_start"))
    if not runtime.ui.open_phone_app("activity_center", extra_aliases=ACTIVITY_ALIASES):
        runtime.diagnostic("activity_center_entry", tr("daily_mod.ac_diag"))
        return ModuleResult(tr("daily_mod.label_ac"), "not_found", tr("daily_mod.ac_missing"))

    forbid = ("已领取", "已签到", "购买", "前往", "充值") + FORBID_EN
    if not allow_makeup:
        forbid = ("补签",) + MAKEUP_EN + forbid
    total_claimed = 0
    visited_tabs: list[str] = []

    try:
        total_claimed += runtime.ui.claim_visible_rewards(max_clicks=4, forbid_keywords=forbid)
        left_roi = (0, 60, 420, 620)
        for _scroll in range(2):
            if runtime.stopped:
                break
            tab_hits = runtime.ocr(roi=left_roi)
            for tab_name in ACTIVITY_DAILY_TABS + ACTIVITY_TABS_EN + ACTIVITY_TABS_GUESS:
                if tab_name in visited_tabs or runtime.stopped:
                    continue
                match = next((h for h in tab_hits if _tab_matches(tab_name, h.text)), None)
                if match is None:
                    continue
                visited_tabs.append(tab_name)
                runtime.click_box(match.box, post_delay=0.75)
                claimed_here = runtime.ui.claim_visible_rewards(
                    keywords=ACTIVITY_CLAIM + ACTIVITY_CLAIM_GUESS,
                    max_clicks=5,
                    forbid_keywords=forbid,
                )
                total_claimed += claimed_here
            runtime.swipe(180, 560, 180, 220, duration_ms=350, post_delay=0.5)
    finally:
        runtime.ui.ensure_main_hud(max_escapes=4)

    summary = tr("daily_mod.ac_summary", tabs=len(visited_tabs), total_claimed=total_claimed)
    return ModuleResult(tr("daily_mod.label_ac"), "done", summary)


def run_lemi_footprints(runtime: Runtime, config: dict[str, Any]) -> ModuleResult:
    """Open 络米足迹, inspect today's rotating daily missions, and claim completed rewards."""
    del config
    runtime.log(tr("daily_mod.fp_start"))
    if not runtime.ui.open_phone_app("lemi_footprints", extra_aliases=FOOTPRINT_ALIASES):
        runtime.diagnostic("lemi_footprints_entry", tr("daily_mod.fp_diag"))
        return ModuleResult(tr("daily_mod.label_fp"), "not_found", tr("daily_mod.fp_missing"))

    claimed = 0
    detected_missions: list[str] = []

    try:
        hits = runtime.ocr()
        for hit in hits:
            tier = classify_daily_mission(hit.text)
            if tier is not None:
                tag = tr("daily_mod.fp_tag", text=hit.text, tier=tier)
                if tag not in detected_missions:
                    detected_missions.append(tag)
        if detected_missions:
            runtime.log(tr("daily_mod.fp_missions") + tr('common.list_sep').join(detected_missions), detail=True)

        claimed += runtime.ui.claim_visible_rewards(max_clicks=6)

        for tab_label in FOOTPRINT_TABS + FOOTPRINT_TABS_GUESS:
            if runtime.stopped:
                break
            tab_hit = click_kw(runtime, (tab_label,), roi=(0, 0, 1280, 200), post_delay=0.7)
            if tab_hit is not None:
                claimed += runtime.ui.claim_visible_rewards(max_clicks=6)
    finally:
        runtime.ui.ensure_main_hud(max_escapes=4)

    mission_note = tr("daily_mod.fp_mission_note", count=len(detected_missions)) if detected_missions else ""
    return ModuleResult(tr("daily_mod.label_fp"), "done", tr("daily_mod.fp_summary", claimed=claimed, mission_note=mission_note))


def run_little_corner(runtime: Runtime, config: dict[str, Any]) -> ModuleResult:
    """Open 小街角, browse/like posts toward daily cap, and claim participation rewards."""
    browse_count = max(1, min(12, int(config.get("little_corner_browse_count", 5))))
    runtime.log(tr("daily_mod.lc_start", browse_count=browse_count))
    if not runtime.ui.open_phone_app("little_corner", extra_aliases=LITTLE_CORNER_ALIASES):
        runtime.diagnostic("little_corner_entry", tr("daily_mod.lc_diag"))
        return ModuleResult(tr("daily_mod.label_lc"), "not_found", tr("daily_mod.lc_missing"))

    browsed = 0
    liked = 0
    claimed = 0

    try:
        for _ in range(browse_count):
            if runtime.stopped:
                break
            like_hit = click_kw(runtime, LITTLE_LIKE + LITTLE_LIKE_GUESS, roi=(120, 120, 1040, 540), post_delay=0.45)
            if like_hit is not None:
                liked += 1
            runtime.swipe(640, 560, 640, 200, duration_ms=380, post_delay=0.6)
            browsed += 1

        if click_kw(runtime, LITTLE_REWARDS + LITTLE_REWARDS_GUESS, roi=(0, 0, 1280, 180), post_delay=0.7) is not None:
            claimed += runtime.ui.claim_visible_rewards(max_clicks=5)
        else:
            claimed += runtime.ui.claim_visible_rewards(max_clicks=3)
    finally:
        runtime.ui.ensure_main_hud(max_escapes=4)

    summary = tr("daily_mod.lc_summary", browsed=browsed, liked=liked, claimed=claimed)
    return ModuleResult(tr("daily_mod.label_lc"), "done", summary)


def run_daily_shop_freebies(runtime: Runtime, config: dict[str, Any]) -> ModuleResult:
    """Claim daily 0-cost freebies (store_id=8101 wheel ticket) and optional daily Star Anchors (store_id=2)."""
    buy_anchors = max(0, min(STAR_ANCHOR_DAILY_LIMIT, int(config.get("buy_star_anchors", 0))))
    anchor_note = tr("daily_mod.anchor_buy", buy_anchors=buy_anchors) if buy_anchors > 0 else tr("daily_mod.anchor_free")
    runtime.log(tr("daily_mod.shop_start", anchor_note=anchor_note))

    if not runtime.ui.open_phone_app("curio_shop", extra_aliases=("奇物商城", "商城", "Emporium")):
        runtime.diagnostic("curio_shop_entry", tr("daily_mod.shop_diag"))
        return ModuleResult(tr("daily_mod.label_shop"), "not_found", tr("daily_mod.shop_missing"))

    claimed = 0
    anchors_bought = 0
    try:
        for tab in SHOP_TABS + SHOP_TABS_GUESS:
            if runtime.stopped:
                break
            click_kw(runtime, (tab,), roi=(0, 0, 1280, 220), post_delay=0.6)
            claimed += runtime.ui.claim_visible_rewards(
                keywords=SHOP_FREE + SHOP_FREE_GUESS,
                max_clicks=4,
                forbid_keywords=SHOP_FORBID + SHOP_FORBID_GUESS,
            )

        # Buying Star Anchors spends currency, so this branch stays Chinese-only (keywords.ANCHOR_*).
        if buy_anchors > 0 and not runtime.stopped:
            if runtime.click_text(ANCHOR_ITEM, post_delay=0.7) is not None:
                for _ in range(buy_anchors):
                    if runtime.stopped:
                        break
                    if runtime.find_text(ANCHOR_LIMIT) is not None:
                        break
                    if runtime.click_text(ANCHOR_BUY, post_delay=0.7) is None:
                        break
                    runtime.click_text(CONFIRM, post_delay=0.6)
                    runtime.ui.dismiss_popups(max_attempts=2)
                    anchors_bought += 1
    finally:
        runtime.ui.ensure_main_hud(max_escapes=4)

    anchor_summary = tr("daily_mod.anchor_bought", anchors_bought=anchors_bought) if buy_anchors > 0 else ""
    return ModuleResult(tr("daily_mod.label_shop"), "done", tr("daily_mod.shop_summary", claimed=claimed, anchor_summary=anchor_summary))


def _open_mail_from_dock(runtime: Runtime) -> bool:
    """Language independent entry: open the phone and click the mail icon in the dock (template cue)."""
    if not runtime.ui.open_phone():
        return False
    box = runtime.find_template(PHONE_DOCK_TEMPLATES[0], roi=PHONE_DOCK_ROI, threshold=0.78)
    if box is None:
        runtime.ui.ensure_main_hud(max_escapes=3)
        return False
    x, y, w, h = box
    return bool(runtime.click(x + w // 2, y + h // 2, post_delay=0.9))


def run_letter_box(runtime: Runtime, config: dict[str, Any]) -> ModuleResult:
    """Claim all attachments in 飞件箱 (【一键领取】) and optionally 【删除已读】."""
    delete_read = bool(config.get("delete_read_mail", False))
    runtime.log(tr("daily_mod.lb_start"))

    opened = False
    if click_kw(runtime, LETTER_BOX_ENTRY, post_delay=0.8) is not None:
        opened = True
    elif find_kw(runtime, LETTER_BOX_PROMPT) is not None:
        runtime.press_key("interact", post_delay=0.9)
        opened = True
    elif _open_mail_from_dock(runtime):
        opened = True

    if not opened:
        return ModuleResult(
            tr("daily_mod.label_lb"),
            "skipped",
            tr("daily_mod.lb_missing"),
        )

    actions = 0
    try:
        if click_kw(runtime, MAIL_CLAIM_ALL + MAIL_CLAIM_ALL_GUESS, post_delay=0.9) is not None:
            actions += 1
            runtime.ui.dismiss_popups(max_attempts=3)
        if delete_read:
            if click_kw(runtime, MAIL_DELETE_READ + MAIL_DELETE_READ_GUESS, post_delay=0.7) is not None:
                actions += 1
                click_kw(runtime, CONFIRM + CONFIRM_GUESS, post_delay=0.6)
    finally:
        runtime.ui.ensure_main_hud(max_escapes=4)

    note = tr("daily_mod.lb_deleted") if delete_read else ""
    return ModuleResult(tr("daily_mod.label_lb"), "done", tr("daily_mod.lb_summary", note=note, actions=actions))


def _load_t1_runners() -> dict[str, tuple[str, Callable[[Runtime, dict[str, Any]], ModuleResult]]]:
    from .t1_modules import (
        run_crop_market,
        run_footprint_router,
        run_galactic_bazaar,
        run_luca_tree_check,
        run_npc_daily_social,
        run_rebel_open_stone,
        run_scarecrow_delegation,
        run_star_express,
    )
    return {
        "star_express": (tr("daily_mod.label_star_express"), run_star_express),
        "crop_market": (tr("daily_mod.label_crop_market"), run_crop_market),
        "scarecrow_farm": (tr("daily_mod.label_scarecrow"), run_scarecrow_delegation),
        "galactic_bazaar": (tr("daily_mod.label_bazaar"), run_galactic_bazaar),
        "footprint_router": (tr("daily_mod.label_fp_router"), run_footprint_router),
        "rebel_stone": (tr("daily_mod.label_rebel"), run_rebel_open_stone),
        "npc_social": (tr("daily_mod.label_npc_social"), run_npc_daily_social),
        "luca_tree": (tr("daily_mod.label_luca"), run_luca_tree_check),
    }


# Optimal execution order:
#   1) Clear login/VIP & sign-in + grab free wheel ticket/star anchors FIRST
#   2) Run T1 gameplay actions (scarecrow, StarExpress, Crop Market, Bazaar wheel/jelly, footprint router)
#   3) Optional T2 short interactions (Rebel open-stone, NPC chat/gift, Luca Tree irrigation)
#   4) Finish with Little Corner + Letter Box + final LeMi Footprints reward sweep
DEFAULT_MODULE_ORDER: tuple[str, ...] = (
    "vip_card",
    "activity_center",
    "daily_shop",
    "scarecrow_farm",
    "star_express",
    "crop_market",
    "galactic_bazaar",
    "footprint_router",
    "rebel_stone",
    "npc_social",
    "luca_tree",
    "little_corner",
    "letter_box",
    "lemi_footprints",
)

MODULE_REGISTRY: dict[str, tuple[str, Callable[[Runtime, dict[str, Any]], ModuleResult]]] = {
    "vip_card": (tr("daily_mod.label_vip"), run_vip_card),
    "activity_center": (tr("daily_mod.label_ac"), run_activity_center),
    "daily_shop": (tr("daily_mod.label_shop"), run_daily_shop_freebies),
    "little_corner": (tr("daily_mod.label_lc"), run_little_corner),
    "letter_box": (tr("daily_mod.label_lb"), run_letter_box),
    "lemi_footprints": (tr("daily_mod.label_fp"), run_lemi_footprints),
    **_load_t1_runners(),
}
