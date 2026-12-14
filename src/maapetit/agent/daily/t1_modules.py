"""T1 high-value effort-saving daily modules for 《星布谷地》(Petit Planet).

Focuses on daily must-dos identified from beta feedback + ed.obb ground truth:
  1. StarExpress (星订单) — local order acceptance & rating claim
  2. GeLian Crop Market (格连菜市) — 14-crop price inspection & threshold selling
  3. Scarecrow Delegation (守耕稻草人) — one-click YunGuo auto-watering & garden check
  4. Galactic Bazaar (星空街市每日交游) — arrival, solo daily tasks & free Fortune Wheel
  5. Footprints Mission Router (络米足迹智能路由) — classify today's 4 tasks (A/B/C/D) & auto-dispatch
"""
from __future__ import annotations

from collections.abc import Sequence
import re
from typing import Any

from .catalog import (
    CROP_MARKET_CROPS,
    CROP_MARKET_DAILY_LIMIT,
    CROP_MARKET_PRICE_RESET_HOURS,
    ModuleResult,
    NPC_GIFT_PREFERENCES,
    REBEL_OPEN_STONE_DAILY_LIMIT,
    STAR_EXPRESS_DAILY_LOCAL_LIMIT,
    STAR_EXPRESS_NPCS,
    classify_daily_mission,
    route_for_daily_mission,
)
from .clock import DAILY_RESET_HOUR, server_now
from .keywords import (
    BAZAAR_ARRIVED, BAZAAR_ARRIVED_GUESS, BAZAAR_BULLETIN, BAZAAR_BULLETIN_GUESS, BAZAAR_CHAT,
    BAZAAR_CLAIM, BAZAAR_CLAIM_GUESS, BAZAAR_TELEPORT, BAZAAR_TELEPORT_GUESS, BAZAAR_WHEEL,
    BAZAAR_WHEEL_START, CONFIRM, CONFIRM_GUESS, CROP_MARKET_CAP, CROP_MARKET_CAP_GUESS,
    CROP_MARKET_ENTRY, CROP_MARKET_ENTRY_GUESS, CROP_MARKET_TALK, CROP_MARKET_TALK_GUESS,
    CROP_MARKET_TELEPORT, CROP_MARKET_TELEPORT_GUESS, CROP_NAMES_GUESS, CROP_SELL, CROP_SELL_GUESS,
    FOOTPRINT_ALIASES, FORBID_EN, LUCA_NOT_READY, LUCA_NOT_READY_GUESS, LUCA_PROMPT,
    LUCA_PROMPT_GUESS, LUCA_WATER, LUCA_WATER_GUESS, MAP_TELEPORT_CONFIRM, MAP_TELEPORT_CONFIRM_GUESS,
    NPC_CHAT, NPC_CHAT_AVAILABLE, NPC_CHAT_AVAILABLE_GUESS, NPC_CHAT_GUESS, NPC_GIFT_BUTTON,
    NPC_GIFT_LIMIT, NPC_GIFT_SEND, REBEL_AFTER_TALK, REBEL_AFTER_TALK_GUESS, REBEL_CONFIRM,
    REBEL_CONFIRM_GUESS, REBEL_LIMIT, REBEL_LIMIT_GUESS, REBEL_LIMIT_ZERO, REBEL_LIMIT_ZERO_GUESS,
    REBEL_OPEN, REBEL_OPEN_GUESS, REBEL_PRESENT, REBEL_PRESENT_GUESS, REBEL_TELEPORT,
    REBEL_TELEPORT_GUESS, SCARECROW_ENABLE, SCARECROW_ENABLE_GUESS, SCARECROW_HARVEST,
    SCARECROW_HARVEST_GUESS, SCARECROW_PANEL, SCARECROW_PANEL_GUESS, SCARECROW_PROMPT,
    SCARECROW_PROMPT_GUESS, SCARECROW_WATER, SCARECROW_WATER_GUESS, SHUTTER, SHUTTER_GUESS,
    STAR_ACCEPT, STAR_ACCEPT_GUESS, STAR_CLAIM, STAR_CLAIM_GUESS, STAR_FORBID, STAR_FORBID_GUESS,
    STAR_LIMIT, STAR_LIMIT_GUESS, STAR_LOCAL_TAB, STAR_LOCAL_TAB_GUESS, kw_in,
)
from .runtime import OCRHit, Runtime
from .ui import click_kw, find_kw
from maapetit.agent.i18n import tr

_PERCENT_RE = re.compile(r"([+-]?\d{2,3})\s*%")


def _extract_ratio_near_crop(
    hits: Sequence[OCRHit], crop_name: str, aliases: Sequence[str] = ()
) -> int | None:
    """Find percentage price ratio (e.g., '180%' or '+60%' -> 160%) near a crop label."""
    crop_hit = next((h for h in hits if crop_name in h.text or any(kw_in(a, h.text) for a in aliases)), None)
    if crop_hit is None:
        return None
    # First check inline percentage inside the same OCR line.
    inline = _PERCENT_RE.search(crop_hit.text)
    if inline:
        val = int(inline.group(1))
        return 100 + val if crop_hit.text[inline.start()] in "+-" else val
    # Otherwise look for the closest percentage hit on the same horizontal band.
    cx, cy = crop_hit.center
    best_dist = 999999
    best_pct: int | None = None
    for h in hits:
        if h is crop_hit:
            continue
        m = _PERCENT_RE.search(h.text)
        if not m:
            continue
        hx, hy = h.center
        if abs(hy - cy) > 75:
            continue
        dist = abs(hx - cx) + abs(hy - cy) * 2
        if dist < best_dist:
            best_dist = dist
            raw = int(m.group(1))
            best_pct = 100 + raw if h.text[m.start()] in "+-" else raw
    return best_pct


def _try_map_teleport(runtime: Runtime, targets: tuple[str, ...]) -> bool:
    """Open map and attempt to teleport to one of the named landmarks."""
    if not runtime.ui.open_phone_app("map", extra_aliases=("地图",)):
        runtime.press_key("map", post_delay=0.9)
    hit = click_kw(runtime, targets, post_delay=0.8)
    if hit is None:
        runtime.ui.close_page(1)
        return False
    confirm = click_kw(runtime, MAP_TELEPORT_CONFIRM + MAP_TELEPORT_CONFIRM_GUESS, post_delay=2.5)
    if confirm is not None:
        runtime.ui.dismiss_popups(max_attempts=2)
        return True
    runtime.ui.close_page(1)
    return False


def run_star_express(runtime: Runtime, config: dict[str, Any]) -> ModuleResult:
    """Open 星订单, claim previous delivery ratings, and accept eligible local orders."""
    max_orders = max(1, min(STAR_EXPRESS_DAILY_LOCAL_LIMIT, int(config.get("star_express_max_orders", 3))))
    include_universe = bool(config.get("star_express_include_universe", False))
    runtime.log(tr("daily_t1.se_start", max_orders=max_orders))

    if not runtime.ui.open_phone_app("star_express", extra_aliases=("星订单", "StarDash")):
        runtime.diagnostic("star_express_entry", tr("daily_t1.se_diag"))
        return ModuleResult(tr("daily_t1.label_se"), "not_found", tr("daily_t1.se_missing"))

    accepted = 0
    claimed = 0
    detected_npcs: list[str] = []

    try:
        # Claim any pending daily rating or rider level-up rewards first.
        claimed += runtime.ui.claim_visible_rewards(
            keywords=STAR_CLAIM + STAR_CLAIM_GUESS,
            max_clicks=3,
            forbid_keywords=STAR_FORBID + STAR_FORBID_GUESS,
        )

        # Ensure we are on 本星订单 tab by default (safer & zero StarSea travel required).
        if not include_universe:
            click_kw(runtime, STAR_LOCAL_TAB + STAR_LOCAL_TAB_GUESS, roi=(0, 0, 1280, 200), post_delay=0.6)

        frame = runtime.capture()
        hits = runtime.ocr(frame=frame)
        if any(kw_in(kw, h.text) for h in hits for kw in STAR_LIMIT[:2] + STAR_LIMIT_GUESS):
            return ModuleResult(tr("daily_t1.label_se"), "done", tr("daily_t1.se_limit"))

        for npc in STAR_EXPRESS_NPCS:
            if any(npc in h.text for h in hits):
                detected_npcs.append(npc)

        # Accept deliverable / available orders up to configured cap.
        for _ in range(max_orders):
            if runtime.stopped:
                break
            hit = click_kw(
                runtime,
                STAR_ACCEPT + STAR_ACCEPT_GUESS,
                roi=(120, 140, 1080, 540),
                post_delay=0.8,
            )
            if hit is None:
                break
            accepted += 1
            runtime.ui.dismiss_popups(max_attempts=2)
            # Re-check whether daily limit is reached.
            if find_kw(runtime, STAR_LIMIT[:1] + STAR_LIMIT[2:] + STAR_LIMIT_GUESS) is not None:
                break
    finally:
        runtime.ui.ensure_main_hud(max_escapes=4)

    npc_note = tr("daily_t1.se_npcs", npcs=tr('common.list_sep').join(detected_npcs[:4])) if detected_npcs else ""
    summary = tr("daily_t1.se_summary", claimed=claimed, accepted=accepted, npc_note=npc_note)
    return ModuleResult(tr("daily_t1.label_se"), "done", summary)


def run_crop_market(runtime: Runtime, config: dict[str, Any]) -> ModuleResult:
    """Inspect GeLian Crop Market prices (14 official crops) and sell only if ratio >= threshold."""
    min_ratio = int(config.get("crop_market_min_ratio", 0))
    now_hour = server_now().hour
    window_label = (
        tr("daily_t1.window_evening") if now_hour < DAILY_RESET_HOUR or now_hour >= CROP_MARKET_PRICE_RESET_HOURS[1]
        else tr("daily_t1.window_noon") if now_hour >= CROP_MARKET_PRICE_RESET_HOURS[0]
        else tr("daily_t1.window_morning")
    )
    mode_text = tr("daily_t1.mode_check_only") if min_ratio <= 0 else tr("daily_t1.mode_sell", min_ratio=min_ratio)
    runtime.log(tr("daily_t1.cm_start", window_label=window_label, mode_text=mode_text, limit=CROP_MARKET_DAILY_LIMIT))

    # Try opening GeLian Market directly if already nearby, otherwise teleport via Map.
    market_entry = CROP_MARKET_ENTRY + CROP_MARKET_ENTRY_GUESS
    opened = click_kw(runtime, market_entry, post_delay=0.8) is not None
    if not opened:
        if _try_map_teleport(runtime, CROP_MARKET_TELEPORT + CROP_MARKET_TELEPORT_GUESS):
            if find_kw(runtime, CROP_MARKET_TALK + CROP_MARKET_TALK_GUESS) is not None:
                runtime.press_key("interact", post_delay=0.9)
            opened = click_kw(runtime, market_entry, post_delay=0.8) is not None

    if not opened:
        return ModuleResult(
            tr("daily_t1.label_cm"),
            "skipped",
            tr("daily_t1.cm_not_in"),
        )

    observed_prices: list[str] = []
    sold_count = 0

    try:
        frame = runtime.capture()
        hits = runtime.ocr(frame=frame)
        if any(kw_in(kw, h.text) for h in hits for kw in CROP_MARKET_CAP + CROP_MARKET_CAP_GUESS):
            return ModuleResult(tr("daily_t1.label_cm"), "done", tr("daily_t1.cm_limit"))

        for crop_name in CROP_MARKET_CROPS:
            aliases = CROP_NAMES_GUESS.get(crop_name, ())
            ratio = _extract_ratio_near_crop(hits, crop_name, aliases)
            if ratio is None:
                continue
            observed_prices.append(f"{crop_name}:{ratio}%")
            if min_ratio > 0 and ratio >= min_ratio and not runtime.stopped:
                crop_hit = click_kw(runtime, (crop_name, *aliases), post_delay=0.6)
                if crop_hit is None:
                    continue
                if click_kw(runtime, CROP_SELL + CROP_SELL_GUESS, post_delay=0.7) is not None:
                    click_kw(runtime, CONFIRM + CONFIRM_GUESS, post_delay=0.6)
                    runtime.ui.dismiss_popups(max_attempts=2)
                    sold_count += 1
    finally:
        runtime.ui.ensure_main_hud(max_escapes=4)

    price_brief = tr('common.list_sep').join(observed_prices[:6]) if observed_prices else tr("daily_t1.cm_no_prices")
    runtime.log(tr("daily_t1.cm_prices", price_brief=price_brief), detail=True)
    summary = tr("daily_t1.cm_summary", window_label=window_label, count=len(observed_prices), sold_count=sold_count)
    return ModuleResult(tr("daily_t1.label_cm"), "done", summary)


def run_scarecrow_delegation(runtime: Runtime, config: dict[str, Any]) -> ModuleResult:
    """Use 守耕稻草人 / 作物园管理 to delegate YunGuo auto-watering and check harvest."""
    del config
    runtime.log(tr("daily_t1.sc_start"))

    opened = False
    if find_kw(runtime, SCARECROW_PROMPT + SCARECROW_PROMPT_GUESS) is not None:
        if click_kw(runtime, SCARECROW_PANEL + SCARECROW_PANEL_GUESS, post_delay=0.8) is not None:
            opened = True
        else:
            runtime.press_key("interact", post_delay=0.9)
            opened = True

    if not opened:
        return ModuleResult(
            tr("daily_t1.label_sc"),
            "skipped",
            tr("daily_t1.sc_missing"),
        )

    actions = 0
    try:
        # Delegate watering to YunGuo (云果) or claim harvest box.
        for target_kw in (
            SCARECROW_WATER + SCARECROW_WATER_GUESS,
            SCARECROW_ENABLE + SCARECROW_ENABLE_GUESS,
            SCARECROW_HARVEST + SCARECROW_HARVEST_GUESS,
        ):
            if runtime.stopped:
                break
            if click_kw(runtime, target_kw, post_delay=0.8) is not None:
                actions += 1
                click_kw(runtime, CONFIRM + CONFIRM_GUESS, post_delay=0.6)
                runtime.ui.dismiss_popups(max_attempts=2)
    finally:
        runtime.ui.ensure_main_hud(max_escapes=4)

    return ModuleResult(tr("daily_t1.label_sc"), "done", tr("daily_t1.sc_summary", actions=actions))


def run_galactic_bazaar(runtime: Runtime, config: dict[str, Any]) -> ModuleResult:
    """Teleport to 星空街市 (completes id=1), claim 每日交游 rewards, and optionally spin free wheel."""
    auto_chat = bool(config.get("bazaar_auto_chat", False))
    runtime.log(tr("daily_t1.gb_start"))

    arrived = find_kw(runtime, BAZAAR_ARRIVED + BAZAAR_ARRIVED_GUESS) is not None
    if not arrived:
        arrived = _try_map_teleport(runtime, BAZAAR_TELEPORT + BAZAAR_TELEPORT_GUESS)

    if not arrived:
        return ModuleResult(
            tr("daily_t1.label_gb"),
            "skipped",
            tr("daily_t1.gb_unreachable"),
        )

    actions = 1  # Arrival itself satisfies BMarketTaskCfg id=1 (抵达星空街市).
    claimed = 0

    try:
        runtime.ui.dismiss_popups(max_attempts=2)

        # Open 每日交游 bulletin if HUD button is visible & claim completed Jelly rewards.
        bulletin = BAZAAR_BULLETIN + BAZAAR_BULLETIN_GUESS
        if click_kw(runtime, bulletin, post_delay=0.8) is not None:
            claimed += runtime.ui.claim_visible_rewards(
                keywords=BAZAAR_CLAIM + BAZAAR_CLAIM_GUESS,
                max_clicks=6,
                forbid_keywords=("已领取", "前往", "购买") + FORBID_EN,
            )
            runtime.ui.close_page(1)

        # Chinese-only on purpose: the wheel is gacha-adjacent (keywords.BAZAAR_WHEEL has no English).
        # Check if XiWei's Fortune Wheel interaction is directly available.
        if runtime.click_text(BAZAAR_WHEEL, post_delay=0.9) is not None:
            if runtime.click_text(BAZAAR_WHEEL_START, post_delay=1.5) is not None:
                actions += 1
                runtime.ui.dismiss_popups(max_attempts=3)
            runtime.ui.close_page(1)

        # Optional: send one quick emote/chat line for id=304/305 if explicitly enabled.
        if auto_chat and not runtime.stopped:
            runtime.press_key("chat", post_delay=0.6)
            if runtime.click_text(BAZAAR_CHAT, post_delay=0.6) is not None:
                actions += 1
            runtime.ui.close_page(1)

        # Final sweep of 每日交游 rewards after actions.
        if click_kw(runtime, bulletin, post_delay=0.8) is not None:
            claimed += runtime.ui.claim_visible_rewards(max_clicks=6)
            runtime.ui.close_page(1)
    finally:
        runtime.ui.ensure_main_hud(max_escapes=4)

    summary = tr("daily_t1.gb_summary", actions=actions, claimed=claimed)
    return ModuleResult(tr("daily_t1.label_gb"), "done", summary)


def _perform_quick_photo(runtime: Runtime) -> bool:
    """Complete A-tier daily mission 摄影达人 (id=12073): open camera, take 1 photo, exit."""
    if not runtime.ui.open_phone_app("camera", extra_aliases=("相机", "Camera")):
        runtime.press_key("camera", post_delay=0.8)
    runtime.sleep(0.5)
    # Trigger shutter via OCR button or Space key.
    if click_kw(runtime, SHUTTER + SHUTTER_GUESS, post_delay=0.9) is None:
        runtime.press_key("skip", post_delay=0.9)
    runtime.ui.dismiss_popups(max_attempts=2)
    runtime.ui.ensure_main_hud(max_escapes=4)
    return True


def run_footprint_router(runtime: Runtime, config: dict[str, Any]) -> ModuleResult:
    """Inspect today's 4 rotating daily footprint missions, dispatch auto-completable ones, and claim."""
    del config
    runtime.log(tr("daily_t1.fr_start"))
    if not runtime.ui.open_phone_app("lemi_footprints", extra_aliases=FOOTPRINT_ALIASES):
        return ModuleResult(tr("daily_t1.label_fr"), "not_found", tr("daily_t1.fr_missing"))

    detected: list[tuple[str, str, str | None]] = []
    dispatched: list[str] = []
    skipped_d: list[str] = []

    try:
        hits = runtime.ocr()
        seen_titles: set[str] = set()
        for hit in hits:
            tier = classify_daily_mission(hit.text)
            if tier is None or hit.text in seen_titles:
                continue
            seen_titles.add(hit.text)
            route = route_for_daily_mission(hit.text)
            detected.append((hit.text, tier, route))
            if tier == "D":
                skipped_d.append(hit.text)
    finally:
        runtime.ui.ensure_main_hud(max_escapes=4)

    if detected:
        brief = tr('common.list_sep').join(f"{title}[{tier}]" for title, tier, _ in detected)
        runtime.log(tr("daily_t1.fr_detected", brief=brief))
    if skipped_d:
        runtime.log(tr("daily_t1.fr_skip_d", titles=tr('common.list_sep').join(skipped_d)), detail=True)

    # Execute immediate lightweight A-tier handlers discovered on today's board.
    for title, _tier, route in detected:
        if runtime.stopped:
            break
        if route == "quick_photo" and "quick_photo" not in dispatched:
            runtime.log(tr("daily_t1.fr_run_a", title=title))
            if _perform_quick_photo(runtime):
                dispatched.append("quick_photo")

    # Return to LeMiAchievePage to claim newly completed rewards & 1500/3500/5000 ring chests.
    claimed = 0
    if dispatched and runtime.ui.open_phone_app("lemi_footprints", extra_aliases=FOOTPRINT_ALIASES):
        try:
            claimed += runtime.ui.claim_visible_rewards(max_clicks=6)
        finally:
            runtime.ui.ensure_main_hud(max_escapes=4)

    summary = tr(
        "daily_t1.fr_summary",
        detected=len(detected),
        dispatched=len(dispatched),
        skipped=len(skipped_d),
        claimed=claimed,
    )
    return ModuleResult(tr("daily_t1.label_fr"), "done", summary)


def run_rebel_open_stone(runtime: Runtime, config: dict[str, Any]) -> ModuleResult:
    """Open up to 3 daily stones with 热贝尔 (requires friendship lv.4; skips unlimited guess-stone)."""
    del config
    runtime.log(tr("daily_t1.rb_start", limit=REBEL_OPEN_STONE_DAILY_LIMIT))

    near_rebel = find_kw(runtime, REBEL_PRESENT + REBEL_PRESENT_GUESS) is not None
    if not near_rebel:
        if _try_map_teleport(runtime, REBEL_TELEPORT + REBEL_TELEPORT_GUESS):
            runtime.press_key("interact", post_delay=0.9)
            near_rebel = find_kw(runtime, REBEL_AFTER_TALK + REBEL_AFTER_TALK_GUESS) is not None

    if not near_rebel:
        return ModuleResult(
            tr("daily_t1.label_rb"),
            "skipped",
            tr("daily_t1.rb_missing"),
        )

    opened_count = 0
    try:
        for _ in range(REBEL_OPEN_STONE_DAILY_LIMIT):
            if runtime.stopped:
                break
            if find_kw(runtime, REBEL_LIMIT + REBEL_LIMIT_GUESS) is not None:
                if find_kw(runtime, REBEL_LIMIT_ZERO + REBEL_LIMIT_ZERO_GUESS) is not None:
                    break
            if click_kw(runtime, REBEL_OPEN + REBEL_OPEN_GUESS, post_delay=0.9) is None:
                break
            # Confirm stone selection if a confirmation dialog appears.
            click_kw(runtime, REBEL_CONFIRM + REBEL_CONFIRM_GUESS, post_delay=1.0)
            runtime.ui.dismiss_popups(max_attempts=3)
            opened_count += 1
    finally:
        runtime.ui.ensure_main_hud(max_escapes=4)

    return ModuleResult(tr("daily_t1.label_rb"), "done", tr("daily_t1.rb_summary", opened_count=opened_count))


def run_npc_daily_social(runtime: Runtime, config: dict[str, Any]) -> ModuleResult:
    """Chat with nearby resident and optionally send a safe gift avoiding disliked tags."""
    allow_gift = bool(config.get("npc_gift_enabled", False))
    runtime.log(tr("daily_t1.ns_start"))

    frame = runtime.capture()
    hits = runtime.ocr(frame=frame)
    current_npc = next((name for name in NPC_GIFT_PREFERENCES if any(name in h.text for h in hits)), None)
    chat_available = any(
        any(kw_in(kw, h.text) for kw in NPC_CHAT_AVAILABLE + NPC_CHAT_AVAILABLE_GUESS) for h in hits
    )

    if not chat_available and current_npc is None:
        return ModuleResult(
            tr("daily_t1.label_ns"),
            "skipped",
            tr("daily_t1.ns_missing"),
        )

    actions = 0
    try:
        if click_kw(runtime, NPC_CHAT + NPC_CHAT_GUESS, post_delay=0.9) is not None:
            actions += 1
            runtime.ui.dismiss_popups(max_attempts=5)

        if allow_gift and not runtime.stopped:
            # Gifting stays Chinese-only until English neighbor names and gift tags are known.
            if runtime.click_text(NPC_GIFT_BUTTON, post_delay=0.8) is not None:
                if runtime.find_text(NPC_GIFT_LIMIT) is None:
                    prefs = NPC_GIFT_PREFERENCES.get(current_npc or "", {"like": (), "dislike": ()})
                    liked = prefs.get("like", ())
                    disliked = prefs.get("dislike", ())
                    chosen = runtime.click_text(liked, post_delay=0.6) if liked else None
                    if chosen is not None and not any(bad in chosen.text for bad in disliked):
                        if runtime.click_text(NPC_GIFT_SEND, post_delay=0.8) is not None:
                            actions += 1
                            runtime.ui.dismiss_popups(max_attempts=3)
    finally:
        runtime.ui.ensure_main_hud(max_escapes=4)

    who = current_npc or tr("daily_t1.ns_default_who")
    return ModuleResult(tr("daily_t1.label_ns"), "done", tr("daily_t1.ns_summary", who=who, actions=actions))


def run_luca_tree_check(runtime: Runtime, config: dict[str, Any]) -> ModuleResult:
    """Check if 露卡树 watering prompt is available and irrigate once."""
    del config
    runtime.log(tr("daily_t1.lt_start"))

    if find_kw(runtime, LUCA_PROMPT + LUCA_PROMPT_GUESS) is None:
        return ModuleResult(
            tr("daily_t1.label_lt"),
            "skipped",
            tr("daily_t1.lt_missing"),
        )

    actions = 0
    try:
        if click_kw(runtime, LUCA_WATER + LUCA_WATER_GUESS, post_delay=1.2) is None:
            runtime.press_key("interact", post_delay=1.2)
        if find_kw(runtime, LUCA_NOT_READY + LUCA_NOT_READY_GUESS) is not None:
            runtime.ui.dismiss_popups(max_attempts=2)
            return ModuleResult(tr("daily_t1.label_lt"), "done", tr("daily_t1.lt_not_full"))
        actions += 1
        runtime.ui.dismiss_popups(max_attempts=4)
    finally:
        runtime.ui.ensure_main_hud(max_escapes=4)

    return ModuleResult(tr("daily_t1.label_lt"), "done", tr("daily_t1.lt_summary", actions=actions))

