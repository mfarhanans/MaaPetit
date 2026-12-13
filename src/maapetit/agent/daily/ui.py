"""Reusable UI state guards, phone navigation, and reward-claim helpers."""
from __future__ import annotations

from typing import Sequence

from maapetit.agent.claim_assist import load_resource_bgr
from maapetit.agent.img_types import Frame
from .catalog import PHONE_APPS
from .keywords import kw_in
from .runtime import FULL_ROI, OCRHit, Runtime

# English strings follow the Chinese ones. ASCII keywords match as whole words, case-insensitively.
EXIT_DIALOG_KEYWORDS = (
    "退出游戏", "返回登录", "确定退出", "离开游戏",
    "Exit Game", "Quit Game", "Leave Game", "Return to Login",
)
CANCEL_KEYWORDS = ("取消", "继续游戏", "返回", "Cancel", "Continue Game")
NETWORK_ERROR_KEYWORDS = (
    "重新连接", "网络异常", "网络波动", "请重新登录",
    "Reconnect", "Network Error", "Connection Lost", "Log in again",
)
POPUP_DISMISS_KEYWORDS = (
    "点击任意处领取奖励",
    "点击任意位置领取奖励",
    "点击任意区域领取奖励",
    "点击空白处领取奖励",
    "点击屏幕领取奖励",
    "点击任意处领取",
    "点击任意位置领取",
    "点击任意区域领取",
    "点击空白处领取",
    "点击屏幕领取",
    "点击空白处继续",
    "点击任意位置继续",
    "点击任意处继续",
    "点击任意区域继续",
    "点击屏幕继续",
    "点击继续",
    "我知道了",
    "知道了",
    "确定",
    "确认",
    "跳过",
    "关闭",
    "Tap anywhere to claim",
    "Tap anywhere to continue",
    "Tap anywhere to close",
    "Tap to continue",
    "Got it",
    "Confirm",
    "OK",
    "Skip",
    "Close",
)
REWARD_CLAIM_KEYWORDS = (
    "一键领取",
    "全部领取",
    "立即领取",
    "免费领取",
    "领取奖励",
    "领取",
    "签到",
    "Claim All",
    "Claim Rewards",
    "Claim",
    "Check In",
)
# Spend, redirect and make-up sign-in buttons that must never be clicked as a claim or dismiss.
DANGER_KEYWORDS = (
    "补签", "购买", "充值", "支付", "续费", "退出",
    "Make-up", "Makeup", "Buy", "Purchase", "Top Up", "Recharge", "Pay", "Renew",
    "Unlock", "Redeem", "Draw",
)
CLAIM_FORBID_KEYWORDS = (
    "补签", "已领取", "已签到", "购买", "前往", "充值",
    "Make-up", "Makeup", "Claimed", "Checked In", "Buy", "Purchase", "Go to", "Top Up", "Recharge",
    "Go", "Unlock", "Redeem", "Draw", "Sold Out", "Purchased",
)
# Popup keywords that mean "click empty space", not "click the button text".
TAP_ANYWHERE_KEYWORDS = (
    "点击任意处领取奖励", "点击任意位置领取奖励", "点击任意区域领取奖励", "点击空白处领取奖励",
    "点击屏幕领取奖励", "点击任意处领取", "点击任意位置领取", "点击任意区域领取", "点击空白处领取",
    "点击屏幕领取", "点击空白处继续", "点击任意位置继续", "点击任意处继续", "点击任意区域继续",
    "点击屏幕继续", "点击继续",
    "Tap anywhere to claim", "Tap anywhere to continue", "Tap anywhere to close", "Tap to continue",
)
SAFE_EMPTY_POINT = (640, 680)

# Language-independent cues (templates shipped with the resource pack).
HUD_TOOL_TAB_ROI = (1175, 570, 90, 60)
PHONE_DOCK_ROI = (100, 570, 390, 90)
PHONE_PANEL_ROI = (60, 178, 460, 500)
PHONE_DOCK_TEMPLATES = ("ui/phone_mail.png", "ui/phone_settings.png")


def find_kw(
    runtime: Runtime,
    keywords: str | Sequence[str],
    *,
    roi: Sequence[int] = FULL_ROI,
    frame: Frame | None = None,
) -> OCRHit | None:
    """First OCR hit matching a keyword (keyword order first), using `kw_in` matching rules."""
    keyword_list = (keywords,) if isinstance(keywords, str) else tuple(keywords)
    if not keyword_list:
        return None
    hits = runtime.ocr(roi=roi, frame=frame)
    for kw in keyword_list:
        for hit in hits:
            if kw_in(kw, hit.text):
                return hit
    return None


def click_kw(
    runtime: Runtime,
    keywords: str | Sequence[str],
    *,
    roi: Sequence[int] = FULL_ROI,
    post_delay: float = 0.65,
    frame: Frame | None = None,
) -> OCRHit | None:
    hit = find_kw(runtime, keywords, roi=roi, frame=frame)
    if hit is None:
        return None
    return hit if runtime.click_box(hit.box, post_delay=post_delay) else None


def _template_hit(frame: Frame | None, rel_path: str, roi: tuple[int, int, int, int], threshold: float) -> bool:
    import cv2

    template = load_resource_bgr(rel_path)
    if frame is None or template is None or frame.ndim != 3:
        return False
    x, y, w, h = roi
    crop = frame[y : y + h, x : x + w]
    if crop.shape[0] < template.shape[0] or crop.shape[1] < template.shape[1]:
        return False
    _, max_val, _, _ = cv2.minMaxLoc(cv2.matchTemplate(crop, template, cv2.TM_CCOEFF_NORMED))
    return float(max_val) >= threshold


class GameUI:
    def __init__(self, runtime: Runtime):
        self.runtime = runtime

    def is_main_hud(self, frame: Frame | None = None) -> bool:
        image = self.runtime.capture() if frame is None else frame
        if _template_hit(image, "fishing/tool_tab.png", HUD_TOOL_TAB_ROI, 0.75):
            return True
        detail = self.runtime.context.run_recognition("MaaPetit_MainDetected", image)
        return bool(detail and detail.hit)

    def is_phone_open(self, frame: Frame | None = None) -> bool:
        image = self.runtime.capture() if frame is None else frame
        if any(_template_hit(image, tpl, PHONE_DOCK_ROI, 0.78) for tpl in PHONE_DOCK_TEMPLATES):
            return True
        # The English HUD lists shortcut labels (Event Center, Starcove, Footprints...) on the right side, so only
        # count app labels inside the phone panel area.
        hits = self.runtime.ocr(frame=image, roi=PHONE_PANEL_ROI)
        matched_apps = set()
        for app_id, labels in PHONE_APPS.items():
            for hit in hits:
                if any(kw_in(label, hit.text) for label in labels):
                    matched_apps.add(app_id)
                    break
        # Phone desktop shows multiple App labels simultaneously.
        return len(matched_apps) >= 3

    def _dismiss_exit_dialog(self, hits: Sequence[OCRHit]) -> bool:
        joined = "".join(hit.text for hit in hits)
        if any(kw_in(kw, joined) or kw_in(kw, " ".join(h.text for h in hits)) for kw in NETWORK_ERROR_KEYWORDS):
            return False
        if any(any(kw_in(kw, hit.text) for kw in EXIT_DIALOG_KEYWORDS) for hit in hits):
            for kw in CANCEL_KEYWORDS:
                for hit in hits:
                    if kw_in(kw, hit.text):
                        self.runtime.click_box(hit.box, post_delay=0.5)
                        return True
            self.runtime.press_key("menu", post_delay=0.5)
            return True
        return False

    def dismiss_popups(self, *, max_attempts: int = 5, allow_claim: bool = False) -> int:
        """Dismiss modal popups / reward confirmation overlays without exiting the game."""
        dismissed = 0
        keywords = (
            ("领取", *POPUP_DISMISS_KEYWORDS) if allow_claim else POPUP_DISMISS_KEYWORDS
        )
        for _ in range(max_attempts):
            if self.runtime.stopped:
                break
            frame = self.runtime.capture()
            hits = self.runtime.ocr(frame=frame)
            if self._dismiss_exit_dialog(hits):
                dismissed += 1
                continue
            clicked = False
            for kw in keywords:
                for hit in hits:
                    if kw_in(kw, hit.text):
                        # Avoid clicking makeup sign-in or destructive buttons.
                        if any(kw_in(danger, hit.text) for danger in DANGER_KEYWORDS):
                            continue
                        if kw in TAP_ANYWHERE_KEYWORDS:
                            self.runtime.click(*SAFE_EMPTY_POINT, post_delay=0.55)
                        else:
                            self.runtime.click_box(hit.box, post_delay=0.55)
                        dismissed += 1
                        clicked = True
                        break
                if clicked:
                    break
            if not clicked:
                break
        return dismissed

    def ensure_main_hud(self, *, max_escapes: int = 6) -> bool:
        """Attempt to return safely to the overworld main HUD."""
        if self.is_main_hud():
            return True
        self.dismiss_popups(max_attempts=3, allow_claim=False)
        for _ in range(max_escapes):
            if self.runtime.stopped:
                return False
            frame = self.runtime.capture()
            if self.is_main_hud(frame=frame):
                return True
            hits = self.runtime.ocr(frame=frame)
            if self._dismiss_exit_dialog(hits):
                continue
            self.runtime.press_key("menu", post_delay=0.65)
            frame_after = self.runtime.capture()
            hits_after = self.runtime.ocr(frame=frame_after)
            if self._dismiss_exit_dialog(hits_after):
                # Esc opened the exit confirmation dialog: we are already on main HUD.
                return self.is_main_hud()
            if self.is_main_hud(frame=frame_after):
                return True
        return self.is_main_hud()

    def open_phone(self, *, timeout: float = 4.0) -> bool:
        """Open the in-game mobile phone menu via configured shortcut or HUD OCR."""
        if self.is_phone_open():
            return True
        # Try configured phone shortcut first.
        self.runtime.press_key("phone", post_delay=0.7)
        if self.is_phone_open():
            return True
        # Fallback: click HUD text "手机" if visible.
        if self.runtime.click_text(("手机", "Phone"), post_delay=0.8) is not None:
            if self.is_phone_open():
                return True
        # Wait briefly in case of animation delay.
        deadline_checks = max(1, int(timeout / 0.5))
        for _ in range(deadline_checks):
            if self.runtime.stopped:
                return False
            if self.is_phone_open():
                return True
            self.runtime.sleep(0.5)
        return False

    def _click_label(self, labels: Sequence[str], *, post_delay: float) -> bool:
        """Click a phone label. OCR may merge neighbouring English labels into one line
        ("Emporium Starsea Call Event Center Fo"), so click at the label's share of the box, not its centre."""
        hits = self.runtime.ocr()
        for label in labels:
            for hit in hits:
                idx = hit.text.find(label)
                if idx < 0:
                    continue
                x, y, w, h = hit.box
                span = max(1, len(hit.text))
                cx = x + int(w * (idx + len(label) / 2) / span)
                return self.runtime.click(cx, y + h // 2, post_delay=post_delay)
        return False

    def open_phone_app(
        self,
        app_id: str,
        *,
        extra_aliases: Sequence[str] = (),
        post_delay: float = 0.9,
    ) -> bool:
        """Open a phone App by its canonical catalog ID."""
        labels = tuple(PHONE_APPS.get(app_id, ())) + tuple(extra_aliases)
        if not labels:
            raise ValueError(f"未知手机应用标识：{app_id}")
        # Check if already on HUD shortcut before opening phone (some apps have direct HUD icons).
        if not self.is_phone_open():
            if self._click_label(labels, post_delay=post_delay):
                return True
            if not self.open_phone():
                return False
        if self._click_label(labels, post_delay=post_delay):
            return True
        # The phone grid scrolls vertically (Map, Camera, Album... sit below the first screen).
        self.runtime.swipe(290, 540, 290, 250, duration_ms=350, end_hold_ms=0, post_delay=0.8)
        return self._click_label(labels, post_delay=post_delay)

    def close_page(self, steps: int = 1) -> None:
        for _ in range(max(1, steps)):
            if self.runtime.stopped:
                break
            self.runtime.press_key("menu", post_delay=0.55)
            frame = self.runtime.capture()
            hits = self.runtime.ocr(frame=frame)
            if self._dismiss_exit_dialog(hits):
                break

    def claim_visible_rewards(
        self,
        *,
        keywords: Sequence[str] = REWARD_CLAIM_KEYWORDS,
        roi: Sequence[int] = FULL_ROI,
        max_clicks: int = 8,
        forbid_keywords: Sequence[str] = CLAIM_FORBID_KEYWORDS,
    ) -> int:
        """Repeatedly click visible claim/sign-in buttons and clear reward popups."""
        claimed = 0
        for _ in range(max_clicks):
            if self.runtime.stopped:
                break
            frame = self.runtime.capture()
            hits = self.runtime.ocr(roi=roi, frame=frame)
            target: OCRHit | None = None
            for kw in keywords:
                for hit in hits:
                    if not kw_in(kw, hit.text):
                        continue
                    if any(kw_in(bad, hit.text) for bad in forbid_keywords):
                        continue
                    target = hit
                    break
                if target is not None:
                    break
            if target is None:
                break
            self.runtime.click_box(target.box, post_delay=0.75)
            claimed += 1
            self.dismiss_popups(max_attempts=2, allow_claim=False)
        return claimed
