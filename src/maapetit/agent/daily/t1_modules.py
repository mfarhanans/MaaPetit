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
    runtime.log(f"【星订单】打开星订单，检查配送评价与本星可接订单（上限 {max_orders} 单）……")

    if not runtime.ui.open_phone_app("star_express", extra_aliases=("星订单", "StarDash")):
        runtime.diagnostic("star_express_entry", "未能打开星订单 App")
        return ModuleResult("星订单接单", "not_found", "未识别到「星订单」入口")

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
            return ModuleResult("星订单接单", "done", "今日星订单已达接单上限或全部送达")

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

    npc_note = f"，涉及友邻：{'、'.join(detected_npcs[:4])}" if detected_npcs else ""
    summary = f"领取评价/奖励 {claimed} 次，接取星订单 {accepted} 单{npc_note}"
    return ModuleResult("星订单接单", "done", summary)


def run_crop_market(runtime: Runtime, config: dict[str, Any]) -> ModuleResult:
    """Inspect GeLian Crop Market prices (14 official crops) and sell only if ratio >= threshold."""
    min_ratio = int(config.get("crop_market_min_ratio", 0))
    now_hour = server_now().hour
    window_label = (
        "晚市(20:00后)" if now_hour < DAILY_RESET_HOUR or now_hour >= CROP_MARKET_PRICE_RESET_HOURS[1]
        else "午市(12:00后)" if now_hour >= CROP_MARKET_PRICE_RESET_HOURS[0]
        else "早市(06:00后)"
    )
    mode_text = "仅查价不卖出" if min_ratio <= 0 else f"涨价 ≥ {min_ratio}% 时出货"
    runtime.log(f"【格连菜市】当前时段 {window_label}，策略：{mode_text}（每日上限 {CROP_MARKET_DAILY_LIMIT}）……")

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
            "格连菜市查价/出货",
            "skipped",
            "未能进入格连菜市界面（请先位于格连商店附近或开服后补充传送点模板）",
        )

    observed_prices: list[str] = []
    sold_count = 0

    try:
        frame = runtime.capture()
        hits = runtime.ocr(frame=frame)
        if any(kw_in(kw, h.text) for h in hits for kw in CROP_MARKET_CAP + CROP_MARKET_CAP_GUESS):
            return ModuleResult("格连菜市查价/出货", "done", "今日格连菜市收购次数已达上限")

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

    price_brief = "、".join(observed_prices[:6]) if observed_prices else "未识别到具体涨跌幅数字"
    runtime.log(f"【格连菜市】价格采样：{price_brief}", detail=True)
    summary = f"{window_label}识别 {len(observed_prices)} 种作物报价，阈值出货 {sold_count} 次"
    return ModuleResult("格连菜市查价/出货", "done", summary)


def run_scarecrow_delegation(runtime: Runtime, config: dict[str, Any]) -> ModuleResult:
    """Use 守耕稻草人 / 作物园管理 to delegate YunGuo auto-watering and check harvest."""
    del config
    runtime.log("【守耕稻草人】检查稻草人田地管理面板与云果委托浇水……")

    opened = False
    if find_kw(runtime, SCARECROW_PROMPT + SCARECROW_PROMPT_GUESS) is not None:
        if click_kw(runtime, SCARECROW_PANEL + SCARECROW_PANEL_GUESS, post_delay=0.8) is not None:
            opened = True
        else:
            runtime.press_key("interact", post_delay=0.9)
            opened = True

    if not opened:
        return ModuleResult(
            "守耕稻草人委托浇水",
            "skipped",
            "当前画面未检测到守耕稻草人交互提示（请站在田边稻草人附近或开服后补充家园定位）",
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

    return ModuleResult("守耕稻草人委托浇水", "done", f"稻草人面板处理完成（操作 {actions} 次）")


def run_galactic_bazaar(runtime: Runtime, config: dict[str, Any]) -> ModuleResult:
    """Teleport to 星空街市 (completes id=1), claim 每日交游 rewards, and optionally spin free wheel."""
    auto_chat = bool(config.get("bazaar_auto_chat", False))
    runtime.log("【星空街市】前往星空街市，完成落地签到与每日交游检查……")

    arrived = find_kw(runtime, BAZAAR_ARRIVED + BAZAAR_ARRIVED_GUESS) is not None
    if not arrived:
        arrived = _try_map_teleport(runtime, BAZAAR_TELEPORT + BAZAAR_TELEPORT_GUESS)

    if not arrived:
        return ModuleResult(
            "星空街市每日交游",
            "skipped",
            "未能通过地图传送至星空街市（请确认地图已解锁星空街市或检查地图键位）",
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

    summary = f"已抵达星空街市并执行交游检查（动作 {actions} 次，领取街乐果冻奖励 {claimed} 次）"
    return ModuleResult("星空街市每日交游", "done", summary)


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
    runtime.log("【络米足迹路由】扫描今日 4 个每日足迹轮替任务并自动分发可执行项……")
    if not runtime.ui.open_phone_app("lemi_footprints", extra_aliases=FOOTPRINT_ALIASES):
        return ModuleResult("每日足迹智能路由", "not_found", "未识别到「络米足迹」入口")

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
        brief = "、".join(f"{title}[{tier}]" for title, tier, _ in detected)
        runtime.log(f"【络米足迹路由】今日识别到任务：{brief}")
    if skipped_d:
        runtime.log(f"【络米足迹路由】D 级开放大世界随机任务已跳过（建议手动或后续 M4 处理）：{'、'.join(skipped_d)}", detail=True)

    # Execute immediate lightweight A-tier handlers discovered on today's board.
    for title, _tier, route in detected:
        if runtime.stopped:
            break
        if route == "quick_photo" and "quick_photo" not in dispatched:
            runtime.log(f"【络米足迹路由】自动执行 A 级任务「{title}」……")
            if _perform_quick_photo(runtime):
                dispatched.append("quick_photo")

    # Return to LeMiAchievePage to claim newly completed rewards & 1500/3500/5000 ring chests.
    claimed = 0
    if dispatched and runtime.ui.open_phone_app("lemi_footprints", extra_aliases=FOOTPRINT_ALIASES):
        try:
            claimed += runtime.ui.claim_visible_rewards(max_clicks=6)
        finally:
            runtime.ui.ensure_main_hud(max_escapes=4)

    summary = f"识别任务 {len(detected)} 项，自动分发 {len(dispatched)} 项，跳过 D 级 {len(skipped_d)} 项，补领奖励 {claimed} 次"
    return ModuleResult("每日足迹智能路由", "done", summary)


def run_rebel_open_stone(runtime: Runtime, config: dict[str, Any]) -> ModuleResult:
    """Open up to 3 daily stones with 热贝尔 (requires friendship lv.4; skips unlimited guess-stone)."""
    del config
    runtime.log(f"【热贝尔开石】尝试前往热贝尔处执行每日开石（每日上限 {REBEL_OPEN_STONE_DAILY_LIMIT} 块）……")

    near_rebel = find_kw(runtime, REBEL_PRESENT + REBEL_PRESENT_GUESS) is not None
    if not near_rebel:
        if _try_map_teleport(runtime, REBEL_TELEPORT + REBEL_TELEPORT_GUESS):
            runtime.press_key("interact", post_delay=0.9)
            near_rebel = find_kw(runtime, REBEL_AFTER_TALK + REBEL_AFTER_TALK_GUESS) is not None

    if not near_rebel:
        return ModuleResult(
            "热贝尔每日开石",
            "skipped",
            "未检测到热贝尔交互界面（请靠近热贝尔或在地图解锁热贝尔家后再试）",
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

    return ModuleResult("热贝尔每日开石", "done", f"完成热贝尔开石 {opened_count} 次")


def run_npc_daily_social(runtime: Runtime, config: dict[str, Any]) -> ModuleResult:
    """Chat with nearby resident and optionally send a safe gift avoiding disliked tags."""
    allow_gift = bool(config.get("npc_gift_enabled", False))
    runtime.log("【友邻日常】检查附近友邻闲聊与避雷送礼……")

    frame = runtime.capture()
    hits = runtime.ocr(frame=frame)
    current_npc = next((name for name in NPC_GIFT_PREFERENCES if any(name in h.text for h in hits)), None)
    chat_available = any(
        any(kw_in(kw, h.text) for kw in NPC_CHAT_AVAILABLE + NPC_CHAT_AVAILABLE_GUESS) for h in hits
    )

    if not chat_available and current_npc is None:
        return ModuleResult(
            "友邻日常互动",
            "skipped",
            "当前画面未处于友邻交互界面（可靠近友邻后运行或开服后补充友邻巡游路线）",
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

    who = current_npc or "当前友邻"
    return ModuleResult("友邻日常互动", "done", f"已完成与「{who}」的日常互动（操作 {actions} 次）")


def run_luca_tree_check(runtime: Runtime, config: dict[str, Any]) -> ModuleResult:
    """Check if 露卡树 watering prompt is available and irrigate once."""
    del config
    runtime.log("【露卡树】检查露卡瓶与露卡树浇灌提示……")

    if find_kw(runtime, LUCA_PROMPT + LUCA_PROMPT_GUESS) is None:
        return ModuleResult(
            "露卡树浇灌检查",
            "skipped",
            "当前画面未检测到露卡树浇灌提示（可站在星球中心露卡树附近或开服后补充定点传送）",
        )

    actions = 0
    try:
        if click_kw(runtime, LUCA_WATER + LUCA_WATER_GUESS, post_delay=1.2) is None:
            runtime.press_key("interact", post_delay=1.2)
        if find_kw(runtime, LUCA_NOT_READY + LUCA_NOT_READY_GUESS) is not None:
            runtime.ui.dismiss_popups(max_attempts=2)
            return ModuleResult("露卡树浇灌检查", "done", "露卡瓶尚未攒满，本次无需浇灌")
        actions += 1
        runtime.ui.dismiss_popups(max_attempts=4)
    finally:
        runtime.ui.ensure_main_hud(max_escapes=4)

    return ModuleResult("露卡树浇灌检查", "done", f"已尝试浇灌露卡树（操作 {actions} 次）")

