"""Standalone auto-cooking task for 《星布谷地》(Petit Planet).

Starts from the in-game cooking screen after the user has selected a recipe.
When `auto_max_batch` is enabled (default), each round first raises the cooking
quantity to the maximum available (up to 5x) by clicking the active `+` button
until it dims, handling cases where the game resets the quantity back to 1
(e.g. recipes using purple-quality ingredients) while still continuing cleanly
when fewer than 5 portions remain.

Configurable ingredient quality cap (`white` / `blue` / `purple` / `gold`, default `blue`):
1. Pre-click slot background verification: scans all visible right-column
   ingredient slots and requires two consecutive settled frames where every
   slot's outer ring falls within the selected quality range (`normal` only,
   `normal`/`blue`, up to `purple`, or up to `gold`, fail-closed on
   unknown/missing slots). When `auto_max_batch` adjusts the quantity, slots
   are re-verified after maximizing before clicking `开始烹饪`.
2. Post-click confirmation modal handling: watches for the game's
   `本次烹饪会使用高品质的食材，是否确认？` dialog. Under `white`/`blue`,
   immediately clicks `取消` and stops (also catching mixed stacks). Under
   `purple` or `gold`, automatically clicks `开始烹饪` inside the modal to
   continue cooking.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from maa.custom_action import CustomAction

from maapetit.agent.client_config import parse_custom_param
from maapetit.agent.cooking_vision import (
    CookStartButton,
    CookingSkipController,
    CookingVision,
    DEFAULT_COOK_MAX_QUALITY,
    HighQualityWarningHit,
    SAFE_CONTINUE_CLICK,
    normalize_cook_max_quality,
)
from maapetit.agent.daily.runtime import Runtime
from maapetit.agent.diagnostics import save_image
from maapetit.agent.i18n import tr
from maapetit.agent.img_types import Frame
from maapetit.agent.registration import agent_action
from maapetit.agent.task_control import task_time
from maapetit.paths import app_root

VK_ESCAPE = 27

POST_RETURN_SETTLE_SEC = 0.35
DOUBLE_CHECK_INTERVAL_SEC = 0.14
POST_CLICK_POLL_INTERVAL_SEC = 0.10
STAGE2_POLL_INTERVAL_SEC = 0.05
POST_CLICK_MODAL_WAIT_SEC = 4.5
POST_CLICK_RETRY_AFTER_SEC = 1.8
POST_CLICK_INSUFFICIENT_CONFIRM_FRAMES = 2
POST_CLICK_DISABLED_CONFIRM_FRAMES = 3
POST_CLICK_DISABLED_CONFIRM_SEC = 0.80
HQ_CONFIRM_RETRY_SEC = 0.50
HQ_CONFIRM_MAX_ATTEMPTS = 2
ROUND_CLEAR_TIMEOUT_SEC = 22.0
START_UI_WAIT_TIMEOUT_SEC = 3.0
SKIP_COOLDOWN_SEC = 0.18
REWARD_COOLDOWN_SEC = 0.40
STAGE2_COOLDOWN_SEC = 0.06
MIRACLE_FEAST_PAUSE_SEC = 1.5
QUANTITY_MAX_PLUS_CLICKS = 6
QUANTITY_PLUS_CLICK_DELAY_SEC = 0.12
DEFAULT_MIRACLE_FEAST_SCREENSHOT_DIR = Path("config/cooking_screenshots/miracle_feast")

# Catalog keys (see agent.i18n) of the quality scope names shown in the log.
_QUALITY_SHORT_KEY: dict[str, str] = {
    "white": "cooking.scope_short_white",
    "blue": "cooking.scope_short_blue",
    "purple": "cooking.scope_short_purple",
    "gold": "cooking.scope_short_gold",
}

_QUALITY_DETAIL_KEY: dict[str, str] = {
    "white": "cooking.scope_detail_white",
    "blue": "cooking.scope_detail_blue",
    "purple": "cooking.scope_detail_purple",
    "gold": "cooking.scope_detail_gold",
}

_QUALITY_DESC_KEY: dict[str, str] = {
    "white": "cooking.quality_white",
    "blue": "cooking.quality_blue",
    "purple": "cooking.quality_purple",
    "gold": "cooking.quality_gold",
}


@dataclass(frozen=True)
class AutoCookResult:
    succeeded: bool
    rounds: int
    stop_reason: str
    hq_cancels: int
    esc_presses: int
    hq_confirms: int = 0
    quantity_clicks: int = 0


def _slot_block_message(reason: str, max_quality: str = DEFAULT_COOK_MAX_QUALITY) -> str:
    tier = normalize_cook_max_quality(max_quality)
    scope_short = tr(_QUALITY_SHORT_KEY[tier])
    scope_detail = tr(_QUALITY_DETAIL_KEY[tier])
    messages = {
        "blue_slot": tr("cooking.slot_blue", scope=scope_short),
        "purple_slot": tr("cooking.slot_purple", scope=scope_short),
        "gold_slot": tr("cooking.slot_gold", scope=scope_short),
        "no_slots": tr("cooking.slot_none"),
        "unknown_slot": tr("cooking.slot_unknown", scope=scope_detail),
    }
    return messages.get(reason) or tr("cooking.slot_rejected", scope=scope_short)


def _dismiss_hq_warning(
    runtime: Runtime,
    vision: CookingVision,
    cancel_point: tuple[int, int],
) -> None:
    """Click `取消` on the high-quality ingredient warning modal and verify dismissal."""
    runtime.click(cancel_point[0], cancel_point[1], post_delay=0.35)
    if runtime.stopped:
        return
    check_frame = runtime.capture()
    still_open = vision.detect_high_quality_warning(check_frame, allow_structural_fallback=True)
    if still_open is not None and not runtime.stopped:
        runtime.click(still_open.cancel_point[0], still_open.cancel_point[1], post_delay=0.35)


def _maximize_batch_quantity(
    runtime: Runtime,
    vision: CookingVision,
    frame: Frame,
    cook_btn: CookStartButton,
    *,
    max_clicks: int = QUANTITY_MAX_PLUS_CLICKS,
    click_delay_sec: float = QUANTITY_PLUS_CLICK_DELAY_SEC,
) -> tuple[Frame, CookStartButton | None, int, HighQualityWarningHit | None]:
    """Click the active quantity `+` button until disabled (5x MAX / max craftable) or cap reached."""
    cur_frame = frame
    cur_btn: CookStartButton | None = cook_btn
    clicks_done = 0
    for _ in range(max(0, max_clicks)):
        if runtime.stopped or cur_btn is None or not cur_btn.enabled:
            break
        plus_btn = vision.detect_quantity_plus_button(cur_frame, cur_btn)
        if plus_btn is None:
            break
        runtime.click(
            plus_btn.click_point[0],
            plus_btn.click_point[1],
            post_delay=max(0.0, click_delay_sec),
        )
        clicks_done += 1
        if runtime.stopped:
            break
        cur_frame = runtime.capture()
        hq = vision.detect_high_quality_warning(cur_frame, allow_structural_fallback=False)
        if hq is not None:
            return (cur_frame, None, clicks_done, hq)
        cur_btn = vision.detect_cook_button(cur_frame)
    return (cur_frame, cur_btn, clicks_done, None)


@dataclass
class _MiracleFeastScreenshot:
    directory: Path | None
    mask_uid: bool = True
    handled: bool = False

    def try_capture(self, runtime: Runtime, frame: Frame) -> bool:
        """Hold on the result screen once, before the next continue click."""
        if self.directory is None or self.handled or runtime.stopped:
            return False
        try:
            hit = runtime.find_text(r"奇\s*[迹跡蹟]\s*的\s*盛\s*宴", frame=frame, regex=True)
        except Exception as exc:
            self.handled = True
            runtime.log(tr("cooking.feast_ocr_unavailable", error_type=type(exc).__name__))
            return False
        if hit is None or runtime.stopped:
            return False
        self.handled = True
        runtime.sleep(MIRACLE_FEAST_PAUSE_SEC)
        if runtime.stopped:
            return True
        screenshot = runtime.capture()
        if runtime.stopped:
            return True
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        path = self.directory / f"{stamp}-{uuid4().hex[:8]}.png"
        try:
            save_image(path, screenshot, full_frame=self.mask_uid)
        except Exception as exc:
            runtime.log(tr("cooking.feast_save_failed", error_type=type(exc).__name__))
        else:
            runtime.log(tr("cooking.feast_saved", name=path.name))
        return True


def run_auto_cook_loop(
    runtime: Runtime,
    vision: CookingVision,
    *,
    max_rounds: int = 0,
    max_quality: str = DEFAULT_COOK_MAX_QUALITY,
    auto_max_batch: bool = True,
    miracle_feast_screenshot_dir: Path | None = None,
    miracle_feast_screenshot_mask_uid: bool = True,
    settle_sec: float = POST_RETURN_SETTLE_SEC,
    double_check_sec: float = DOUBLE_CHECK_INTERVAL_SEC,
    poll_sec: float = POST_CLICK_POLL_INTERVAL_SEC,
    start_wait_sec: float = START_UI_WAIT_TIMEOUT_SEC,
    post_click_timeout_sec: float = POST_CLICK_MODAL_WAIT_SEC,
    retry_after_sec: float = POST_CLICK_RETRY_AFTER_SEC,
    disabled_confirm_sec: float = POST_CLICK_DISABLED_CONFIRM_SEC,
    hq_confirm_retry_sec: float = HQ_CONFIRM_RETRY_SEC,
    round_clear_timeout_sec: float = ROUND_CLEAR_TIMEOUT_SEC,
    quantity_click_delay_sec: float = QUANTITY_PLUS_CLICK_DELAY_SEC,
) -> AutoCookResult:
    """Execute the auto-cooking state machine on an active `Runtime`."""
    if not vision.auto_cook_ready:
        runtime.log(tr("cooking.missing_templates"))
        return AutoCookResult(False, 0, "missing_templates", 0, 0)

    tier = normalize_cook_max_quality(max_quality)
    allow_hq_modal = tier in ("purple", "gold")

    rounds = 0
    hq_cancels = 0
    hq_confirms = 0
    esc_presses = 0
    quantity_clicks = 0
    stop_reason = ""
    limit_desc = tr("cooking.limit_rounds", max_rounds=max_rounds) if max_rounds > 0 else tr("cooking.limit_unlimited")
    batch_desc = tr("cooking.batch_max") if auto_max_batch else tr("cooking.batch_keep")
    quality_desc = tr(_QUALITY_DESC_KEY[tier])
    runtime.log(tr("cooking.started", limit_desc=limit_desc, batch_desc=batch_desc, quality_desc=quality_desc))

    # Wait briefly for the cooking screen (or clear a leftover cutscene/reward if started mid-cook).
    start_deadline = task_time.monotonic() + max(0.2, start_wait_sec)
    preflight_ctrl = CookingSkipController(
        vision,
        require_menu_gate=False,
        skip_cooldown=SKIP_COOLDOWN_SEC,
        stage2_cooldown=STAGE2_COOLDOWN_SEC,
        reward_cooldown=REWARD_COOLDOWN_SEC,
    )
    next_esc_at = 0.0
    preflight_screenshot = _MiracleFeastScreenshot(miracle_feast_screenshot_dir, mask_uid=miracle_feast_screenshot_mask_uid)
    while not runtime.stopped:
        frame = runtime.capture()
        hq = vision.detect_high_quality_warning(frame, allow_structural_fallback=False)
        if hq is not None:
            hq_cancels += 1
            runtime.log(tr("cooking.hq_prompt_cancel"))
            _dismiss_hq_warning(runtime, vision, hq.cancel_point)
            return AutoCookResult(True, rounds, "hq_warning_modal", hq_cancels, esc_presses)

        btn = vision.detect_cook_button(frame)
        if btn is not None:
            break

        now = task_time.monotonic()
        decision = preflight_ctrl.step(
            frame,
            now,
            tab_visible=False,
            foreground=True,
            allow_standalone_reward=True,
            check_menu_guards=False,
        )
        if decision.action == "esc":
            if now >= next_esc_at:
                if decision.kind == "stage2" and preflight_screenshot.try_capture(runtime, frame):
                    start_deadline = max(start_deadline, task_time.monotonic() + 4.0)
                    continue
                if decision.kind == "skip":
                    runtime.press_key(VK_ESCAPE, post_delay=0.08)
                else:
                    post_delay = 0.02 if decision.kind == "stage2" else 0.08
                    runtime.click(SAFE_CONTINUE_CLICK[0], SAFE_CONTINUE_CLICK[1], post_delay=post_delay)
                esc_presses += 1
                now_done = task_time.monotonic()
                preflight_ctrl.on_acted(decision, now_done)
                next_esc_at = now_done + decision.cooldown
                if decision.kind != "stage2":
                    start_deadline = max(start_deadline, now_done + 4.0)
            runtime.sleep(min(poll_sec, STAGE2_POLL_INTERVAL_SEC) if preflight_ctrl.phase == "stage2" else poll_sec)
            continue
        if decision.kind in ("reward_fade", "reward_closing"):
            runtime.sleep(min(poll_sec, STAGE2_POLL_INTERVAL_SEC) if decision.kind == "reward_fade" else poll_sec)
            continue

        if now >= start_deadline:
            runtime.log(tr("cooking.no_cook_ui"))
            return AutoCookResult(False, rounds, "cooking_ui_not_found", hq_cancels, esc_presses)
        runtime.sleep(poll_sec)

    while not runtime.stopped:
        if max_rounds > 0 and rounds >= max_rounds:
            stop_reason = "max_rounds_reached"
            runtime.log(tr("cooking.rounds_done", rounds=rounds))
            break

        # ---- Layer 1: Two-frame settled normal-only slot check ----
        frame1 = runtime.capture()
        hq1 = vision.detect_high_quality_warning(frame1, allow_structural_fallback=False)
        if hq1 is not None:
            hq_cancels += 1
            runtime.log(tr("cooking.hq_dialog_cancel"))
            _dismiss_hq_warning(runtime, vision, hq1.cancel_point)
            stop_reason = "hq_warning_modal"
            break

        btn1 = vision.detect_cook_button(frame1)
        if btn1 is None:
            # Brief single retry in case the cooking menu is still finishing a redraw.
            if double_check_sec > 0:
                runtime.sleep(double_check_sec)
                if runtime.stopped:
                    break
            frame1 = runtime.capture()
            hq1_retry = vision.detect_high_quality_warning(frame1, allow_structural_fallback=False)
            if hq1_retry is not None:
                hq_cancels += 1
                runtime.log(tr("cooking.hq_dialog_cancel"))
                _dismiss_hq_warning(runtime, vision, hq1_retry.cancel_point)
                stop_reason = "hq_warning_modal"
                break
            btn1 = vision.detect_cook_button(frame1)
        if btn1 is None:
            stop_reason = "cooking_ui_closed"
            runtime.log(tr("cooking.ui_closed", rounds=rounds))
            break
        if not btn1.enabled and btn1.dimmed:
            # Allow one brief settle retry in case the previous reward overlay is still fading out.
            if double_check_sec > 0:
                runtime.sleep(double_check_sec)
                if runtime.stopped:
                    break
            frame1 = runtime.capture()
            hq1_dim = vision.detect_high_quality_warning(frame1, allow_structural_fallback=False)
            if hq1_dim is not None:
                hq_cancels += 1
                runtime.log(tr("cooking.hq_dialog_cancel"))
                _dismiss_hq_warning(runtime, vision, hq1_dim.cancel_point)
                stop_reason = "hq_warning_modal"
                break
            btn1 = vision.detect_cook_button(frame1)
            if btn1 is None:
                stop_reason = "cooking_ui_closed"
                runtime.log(tr("cooking.ui_closed", rounds=rounds))
                break
        if not btn1.enabled:
            stop_reason = "ingredients_exhausted"
            runtime.log(tr("cooking.button_disabled_materials", rounds=rounds))
            break

        report1 = vision.inspect_slots(frame1, max_quality=tier)
        if not report1.allowed:
            if report1.blocked_reason == "no_slots":
                # Allow one brief settle retry in case slots were still fading in.
                runtime.sleep(double_check_sec)
                if runtime.stopped:
                    break
                frame1 = runtime.capture()
                report1 = vision.inspect_slots(frame1, max_quality=tier)
            if not report1.allowed:
                stop_reason = report1.blocked_reason
                runtime.log(tr(
                    "cooking.slot_blocked",
                    slot_block_message=_slot_block_message(report1.blocked_reason, tier),
                    rounds=rounds,
                ))
                break

        if auto_max_batch:
            frame1, btn1, round_qty_clicks, hq_qty = _maximize_batch_quantity(
                runtime,
                vision,
                frame1,
                btn1,
                click_delay_sec=quantity_click_delay_sec,
            )
            quantity_clicks += round_qty_clicks
            if runtime.stopped:
                break
            if hq_qty is not None:
                hq_cancels += 1
                runtime.log(tr("cooking.hq_dialog_on_quantity"))
                _dismiss_hq_warning(runtime, vision, hq_qty.cancel_point)
                stop_reason = "hq_warning_modal"
                break
            if btn1 is None:
                stop_reason = "cooking_ui_closed"
                runtime.log(tr("cooking.ui_closed", rounds=rounds))
                break
            if not btn1.enabled:
                stop_reason = "ingredients_exhausted"
                runtime.log(tr("cooking.button_disabled_materials", rounds=rounds))
                break
            if round_qty_clicks > 0:
                runtime.log(tr("cooking.qty_maxed", round_qty_clicks=round_qty_clicks), detail=True)
                report1 = vision.inspect_slots(frame1, max_quality=tier)
                if not report1.allowed and report1.blocked_reason == "no_slots":
                    if double_check_sec > 0:
                        runtime.sleep(double_check_sec)
                        if runtime.stopped:
                            break
                    frame1 = runtime.capture()
                    report1 = vision.inspect_slots(frame1, max_quality=tier)
                if not report1.allowed:
                    stop_reason = report1.blocked_reason
                    runtime.log(tr(
                        "cooking.slot_blocked",
                        slot_block_message=_slot_block_message(report1.blocked_reason, tier),
                        rounds=rounds,
                    ))
                    break

        # Confirm with a second settled frame so we never click during a post-deduction slot swap.
        if double_check_sec > 0:
            runtime.sleep(double_check_sec)
            if runtime.stopped:
                break
        frame2 = runtime.capture()
        hq2 = vision.detect_high_quality_warning(frame2, allow_structural_fallback=False)
        if hq2 is not None:
            hq_cancels += 1
            runtime.log(tr("cooking.hq_dialog_cancel"))
            _dismiss_hq_warning(runtime, vision, hq2.cancel_point)
            stop_reason = "hq_warning_modal"
            break

        btn2 = vision.detect_cook_button(frame2)
        if btn2 is None or not btn2.enabled:
            stop_reason = "ingredients_exhausted" if btn2 is not None else "cooking_ui_closed"
            runtime.log(tr("cooking.confirm_frame_unavailable", rounds=rounds))
            break

        report2 = vision.inspect_slots(frame2, max_quality=tier)
        if not report2.allowed:
            stop_reason = report2.blocked_reason
            runtime.log(tr(
                "cooking.slot_blocked",
                slot_block_message=_slot_block_message(report2.blocked_reason, tier),
                rounds=rounds,
            ))
            break

        # ---- Click `开始烹饪` ----
        click_pt = btn2.click_point
        runtime.click(click_pt[0], click_pt[1], post_delay=0.18)

        # ---- Layer 2: Post-click HQ warning modal handling & round progression ----
        click_started = task_time.monotonic()
        round_deadline = click_started + max(post_click_timeout_sec, round_clear_timeout_sec)
        click_retries = 0
        hq_confirm_attempts = 0
        next_hq_confirm_at = 0.0
        disabled_streak = 0
        disabled_since: float | None = None
        left_main_screen = False
        seen_cook_overlay = False
        skip_ctrl = CookingSkipController(
            vision,
            require_menu_gate=True,
            skip_cooldown=SKIP_COOLDOWN_SEC,
            stage2_cooldown=STAGE2_COOLDOWN_SEC,
            reward_cooldown=REWARD_COOLDOWN_SEC,
        )
        skip_ctrl.arm_from_cook_menu(click_started)
        next_esc_at = 0.0
        round_screenshot = _MiracleFeastScreenshot(miracle_feast_screenshot_dir, mask_uid=miracle_feast_screenshot_mask_uid)
        round_finished = False
        aborted = False

        while not runtime.stopped:
            now = task_time.monotonic()
            frame = runtime.capture()

            # Priority 1: Always handle the high-quality confirmation popup before anything else.
            hq = vision.detect_high_quality_warning(frame, allow_structural_fallback=True)
            if hq is not None:
                disabled_streak = 0
                disabled_since = None
                if not allow_hq_modal:
                    hq_cancels += 1
                    runtime.log(
                        tr("cooking.hq_intercepted", rounds=rounds)
                    )
                    _dismiss_hq_warning(runtime, vision, hq.cancel_point)
                    stop_reason = "hq_warning_modal"
                    aborted = True
                    break
                if now < next_hq_confirm_at:
                    runtime.sleep(poll_sec)
                    continue
                if hq_confirm_attempts < HQ_CONFIRM_MAX_ATTEMPTS:
                    hq_confirm_attempts += 1
                    hq_confirms += 1
                    runtime.log(
                        tr("cooking.hq_confirmed"),
                        detail=(hq_confirms > 1),
                    )
                    runtime.click(hq.confirm_point[0], hq.confirm_point[1], post_delay=0.25)
                    now_done = task_time.monotonic()
                    click_started = now_done
                    round_deadline = max(
                        round_deadline,
                        now_done + max(post_click_timeout_sec, round_clear_timeout_sec),
                    )
                    skip_ctrl.arm_from_cook_menu(now_done)
                    next_hq_confirm_at = now_done + max(0.0, hq_confirm_retry_sec)
                    continue
                hq_cancels += 1
                runtime.log(
                    tr("cooking.hq_start_failed", rounds=rounds)
                )
                _dismiss_hq_warning(runtime, vision, hq.cancel_point)
                stop_reason = "hq_confirm_no_response"
                aborted = True
                break

            btn = vision.detect_cook_button(frame)

            # Returned to main cooking screen after leaving it -> this round completed!
            if btn is not None and (left_main_screen or seen_cook_overlay):
                rounds += 1
                runtime.log(tr("cooking.round_done", rounds=rounds), detail=(rounds > 1 and rounds % 5 != 0))
                if settle_sec > 0:
                    runtime.sleep(settle_sec)
                round_finished = True
                break

            # Stage 1 Esc skip -> Stage 2 rapid clicks -> Stage 3 reward dismissal.
            if btn is None:
                disabled_streak = 0
                disabled_since = None
                left_main_screen = True
                decision = skip_ctrl.step(
                    frame,
                    now,
                    tab_visible=False,
                    foreground=True,
                    allow_standalone_reward=True,
                    check_menu_guards=False,
                )
                if decision.action == "esc":
                    seen_cook_overlay = True
                    if now >= next_esc_at:
                        if decision.kind == "stage2" and round_screenshot.try_capture(runtime, frame):
                            round_deadline = max(round_deadline, task_time.monotonic() + 10.0)
                            continue
                        if decision.kind == "skip":
                            runtime.press_key(VK_ESCAPE, post_delay=0.08)
                        else:
                            post_delay = 0.02 if decision.kind == "stage2" else 0.08
                            runtime.click(
                                SAFE_CONTINUE_CLICK[0],
                                SAFE_CONTINUE_CLICK[1],
                                post_delay=post_delay,
                            )
                        esc_presses += 1
                        now_done = task_time.monotonic()
                        skip_ctrl.on_acted(decision, now_done)
                        next_esc_at = now_done + decision.cooldown
                        if decision.kind != "stage2":
                            round_deadline = max(round_deadline, now_done + 10.0)
                    step_sleep = (
                        min(poll_sec, STAGE2_POLL_INTERVAL_SEC)
                        if skip_ctrl.phase == "stage2"
                        else poll_sec
                    )
                    runtime.sleep(step_sleep)
                    continue
                if decision.kind in ("reward_fade", "reward_closing"):
                    seen_cook_overlay = True
                    step_sleep = (
                        min(poll_sec, STAGE2_POLL_INTERVAL_SEC)
                        if decision.kind == "reward_fade"
                        else poll_sec
                    )
                    runtime.sleep(step_sleep)
                    continue
            else:
                # Still sitting on the main screen without leaving.
                if not btn.enabled:
                    if btn.dimmed:
                        # Active yellow `开始烹饪` button darkened by a modal backdrop scrim
                        # (e.g., HQ warning fading in/out) or cutscene transition fade.
                        # Never abort as `ingredients_exhausted` while dimmed; let Priority 1
                        # HQ detection or cutscene entry resolve within `post_click_timeout_sec`.
                        disabled_streak = 0
                        disabled_since = None
                    else:
                        disabled_streak += 1
                        if disabled_since is None:
                            disabled_since = now
                        need_frames = (
                            POST_CLICK_INSUFFICIENT_CONFIRM_FRAMES
                            if btn.kind == "insufficient"
                            else POST_CLICK_DISABLED_CONFIRM_FRAMES
                        )
                        need_sec = 0.0 if btn.kind == "insufficient" else max(0.0, disabled_confirm_sec)
                        if disabled_streak >= need_frames and (now - disabled_since) >= need_sec:
                            stop_reason = "ingredients_exhausted"
                            runtime.log(tr("cooking.button_disabled", rounds=rounds))
                            aborted = True
                            break
                else:
                    disabled_streak = 0
                    disabled_since = None
                    if now - click_started >= retry_after_sec:
                        if click_retries < 1:
                            # Re-verify slots are still within `max_quality` before retrying the click!
                            recheck = vision.inspect_slots(frame, max_quality=tier)
                            if not recheck.allowed:
                                stop_reason = recheck.blocked_reason
                                runtime.log(tr(
                                    "cooking.slot_blocked",
                                    slot_block_message=_slot_block_message(recheck.blocked_reason, tier),
                                    rounds=rounds,
                                ))
                                aborted = True
                                break
                            click_retries += 1
                            click_started = now
                            runtime.click(btn.click_point[0], btn.click_point[1], post_delay=0.18)
                            continue
                        stop_reason = "cook_start_no_response"
                        runtime.log(
                            tr("cooking.not_started", rounds=rounds)
                        )
                        aborted = True
                        break

            if now >= round_deadline:
                stop_reason = "round_timeout"
                runtime.log(tr("cooking.settle_timeout", rounds=rounds))
                aborted = True
                break

            if not left_main_screen and now - click_started >= post_click_timeout_sec:
                stop_reason = "cook_start_no_response"
                runtime.log(tr("cooking.enter_timeout", rounds=rounds))
                aborted = True
                break

            runtime.sleep(poll_sec)

        if aborted or not round_finished:
            break

    if runtime.stopped and not stop_reason:
        stop_reason = "manual_stop"
        runtime.log(tr("cooking.stopped_manually", rounds=rounds))

    return AutoCookResult(
        succeeded=True,
        rounds=rounds,
        stop_reason=stop_reason,
        hq_cancels=hq_cancels,
        esc_presses=esc_presses,
        hq_confirms=hq_confirms,
        quantity_clicks=quantity_clicks,
    )


@agent_action("maapetit.auto_cook")
class AutoCookAction(CustomAction):
    """Standalone auto-cooking loop for 《星布谷地》."""

    def run(self, context, argv):
        params = parse_custom_param(argv.custom_action_param, "自动做菜参数")
        max_rounds = max(0, int(params.get("max_rounds", 0) or 0))
        max_quality = normalize_cook_max_quality(params.get("max_quality", DEFAULT_COOK_MAX_QUALITY))
        auto_max_batch = params.get("auto_max_batch") is not False
        runtime = Runtime(context)
        screenshot_dir = None
        if params.get("auto_miracle_feast_screenshot") is True:
            raw = params.get("miracle_feast_screenshot_dir")
            configured = raw.strip() if isinstance(raw, str) else ""
            try:
                directory = Path(configured).expanduser() if configured else DEFAULT_MIRACLE_FEAST_SCREENSHOT_DIR
                screenshot_dir = directory if directory.is_absolute() else app_root() / directory
            except (ValueError, RuntimeError) as exc:
                runtime.log(tr("cooking.feast_dir_invalid", error_type=type(exc).__name__))
        vision = CookingVision()
        result = run_auto_cook_loop(
            runtime,
            vision,
            max_rounds=max_rounds,
            max_quality=max_quality,
            auto_max_batch=auto_max_batch,
            miracle_feast_screenshot_dir=screenshot_dir,
            miracle_feast_screenshot_mask_uid=params.get("miracle_feast_screenshot_mask_uid") is not False,
        )

        from maapetit.agent.telemetry import record_task_metrics

        record_task_metrics(
            rounds=result.rounds,
            stop_reason=result.stop_reason,
            hq_cancels=result.hq_cancels,
            hq_confirms=result.hq_confirms,
            esc_presses=result.esc_presses,
            quantity_clicks=result.quantity_clicks,
            max_rounds=max_rounds,
            max_quality=max_quality,
            auto_max_batch=auto_max_batch,
        )
        return result.succeeded
