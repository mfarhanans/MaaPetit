"""Modular T0/T1 daily routines and unified module registry for 《星布谷地》."""
from __future__ import annotations

from typing import Any, Callable

from .catalog import (
    ACTIVITY_DAILY_TABS,
    ModuleResult,
    STAR_ANCHOR_DAILY_LIMIT,
    classify_daily_mission,
)
from .runtime import Runtime
from maapetit.agent.i18n import tr


def run_vip_card(runtime: Runtime, config: dict[str, Any]) -> ModuleResult:
    """Claim daily 种星月卡 reward popup or clear startup modals."""
    del config
    runtime.log(tr("daily_mod.vip_start"))
    actions = 0
    frame = runtime.capture()
    hits = runtime.ocr(frame=frame)
    vip_visible = any(
        any(kw in hit.text for kw in ("种星月卡", "月卡", "露芽", "每日福利"))
        for hit in hits
    )
    if vip_visible:
        actions += runtime.ui.claim_visible_rewards(
            keywords=("领取", "立即领取", "确定", "确认"),
            max_clicks=3,
        )
        runtime.ui.dismiss_popups(max_attempts=3)
        return ModuleResult(tr("daily_mod.label_vip"), "done", tr("daily_mod.vip_handled", actions=actions))

    dismissed = runtime.ui.dismiss_popups(max_attempts=3)
    if dismissed > 0:
        return ModuleResult(tr("daily_mod.label_vip"), "done", tr("daily_mod.vip_cleared", dismissed=dismissed))
    return ModuleResult(tr("daily_mod.label_vip"), "done", tr("daily_mod.vip_none"))


def run_activity_center(runtime: Runtime, config: dict[str, Any]) -> ModuleResult:
    """Open 活动中心 and claim daily sign-in / milestone rewards (never spends 络米 on 补签)."""
    allow_makeup = bool(config.get("allow_makeup_signin", False))
    runtime.log(tr("daily_mod.ac_start"))
    if not runtime.ui.open_phone_app("activity_center", extra_aliases=("活动中心", "活动")):
        runtime.diagnostic("activity_center_entry", tr("daily_mod.ac_diag"))
        return ModuleResult(tr("daily_mod.label_ac"), "not_found", tr("daily_mod.ac_missing"))

    forbid = ("已领取", "已签到", "购买", "前往", "充值") if allow_makeup else ("补签", "已领取", "已签到", "购买", "前往", "充值")
    total_claimed = 0
    visited_tabs: list[str] = []

    try:
        total_claimed += runtime.ui.claim_visible_rewards(max_clicks=4, forbid_keywords=forbid)
        left_roi = (0, 60, 420, 620)
        for _scroll in range(2):
            if runtime.stopped:
                break
            tab_hits = runtime.ocr(roi=left_roi)
            for tab_name in ACTIVITY_DAILY_TABS:
                if tab_name in visited_tabs or runtime.stopped:
                    continue
                match = next((h for h in tab_hits if tab_name[:4] in h.text or h.text in tab_name), None)
                if match is None:
                    continue
                visited_tabs.append(tab_name)
                runtime.click_box(match.box, post_delay=0.75)
                claimed_here = runtime.ui.claim_visible_rewards(
                    keywords=("一键领取", "全部领取", "签到", "领取", "立即领取", "免费领取", "刮奖"),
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
    if not runtime.ui.open_phone_app("lemi_footprints", extra_aliases=("络米足迹", "足迹", "每日足迹")):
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

        for tab_label in ("每日足迹", "限时", "奇季", "成就", "络米成就"):
            if runtime.stopped:
                break
            tab_hit = runtime.click_text((tab_label,), roi=(0, 0, 1280, 200), post_delay=0.7)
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
    if not runtime.ui.open_phone_app("little_corner", extra_aliases=("小街角",)):
        runtime.diagnostic("little_corner_entry", tr("daily_mod.lc_diag"))
        return ModuleResult(tr("daily_mod.label_lc"), "not_found", tr("daily_mod.lc_missing"))

    browsed = 0
    liked = 0
    claimed = 0

    try:
        for _ in range(browse_count):
            if runtime.stopped:
                break
            like_hit = runtime.click_text(("点赞", "赞", "收藏"), roi=(120, 120, 1040, 540), post_delay=0.45)
            if like_hit is not None:
                liked += 1
            runtime.swipe(640, 560, 640, 200, duration_ms=380, post_delay=0.6)
            browsed += 1

        if runtime.click_text(("奖励", "等级", "任务"), roi=(0, 0, 1280, 180), post_delay=0.7) is not None:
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

    if not runtime.ui.open_phone_app("curio_shop", extra_aliases=("奇物商城", "商城")):
        runtime.diagnostic("curio_shop_entry", tr("daily_mod.shop_diag"))
        return ModuleResult(tr("daily_mod.label_shop"), "not_found", tr("daily_mod.shop_missing"))

    claimed = 0
    anchors_bought = 0
    try:
        for tab in ("每日", "推荐", "礼包", "特惠", "兑换"):
            if runtime.stopped:
                break
            runtime.click_text((tab,), roi=(0, 0, 1280, 220), post_delay=0.6)
            claimed += runtime.ui.claim_visible_rewards(
                keywords=("免费领取", "免费", "0元", "礼帽魔术大转盘券"),
                max_clicks=4,
                forbid_keywords=("已领取", "已售罄", "已购买", "充值", "¥", "￥"),
            )

        if buy_anchors > 0 and not runtime.stopped:
            if runtime.click_text(("星锚", "流光电池"), post_delay=0.7) is not None:
                for _ in range(buy_anchors):
                    if runtime.stopped:
                        break
                    if runtime.find_text(("今日购买次数已用完", "已售罄", "已达上限")) is not None:
                        break
                    if runtime.click_text(("兑换", "购买", "确认", "确定"), post_delay=0.7) is None:
                        break
                    runtime.click_text(("确认", "确定"), post_delay=0.6)
                    runtime.ui.dismiss_popups(max_attempts=2)
                    anchors_bought += 1
    finally:
        runtime.ui.ensure_main_hud(max_escapes=4)

    anchor_summary = tr("daily_mod.anchor_bought", anchors_bought=anchors_bought) if buy_anchors > 0 else ""
    return ModuleResult(tr("daily_mod.label_shop"), "done", tr("daily_mod.shop_summary", claimed=claimed, anchor_summary=anchor_summary))


def run_letter_box(runtime: Runtime, config: dict[str, Any]) -> ModuleResult:
    """Claim all attachments in 飞件箱 (【一键领取】) and optionally 【删除已读】."""
    delete_read = bool(config.get("delete_read_mail", False))
    runtime.log(tr("daily_mod.lb_start"))

    opened = False
    if runtime.click_text(("飞件箱", "飞件", "邮箱"), post_delay=0.8) is not None:
        opened = True
    elif runtime.find_text(("查看飞件箱", "打开飞件箱", "飞件箱")) is not None:
        runtime.press_key("interact", post_delay=0.9)
        opened = True

    if not opened:
        return ModuleResult(
            tr("daily_mod.label_lb"),
            "skipped",
            tr("daily_mod.lb_missing"),
        )

    actions = 0
    try:
        if runtime.click_text(("一键领取", "全部领取"), post_delay=0.9) is not None:
            actions += 1
            runtime.ui.dismiss_popups(max_attempts=3)
        if delete_read:
            if runtime.click_text(("删除已读",), post_delay=0.7) is not None:
                actions += 1
                runtime.click_text(("确认", "确定"), post_delay=0.6)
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
