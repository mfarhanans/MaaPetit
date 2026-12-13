from __future__ import annotations

from datetime import datetime
import re
from typing import Any

from maa.custom_action import CustomAction

from maapetit.agent.client_config import parse_custom_param
from maapetit.agent.daily.catalog import PHONE_APPS, classify_daily_mission
from maapetit.agent.daily.clock import (
    is_module_completed_today,
    next_daily_reset,
    record_module_result,
    server_day_key,
)
from maapetit.agent.daily.modules import DEFAULT_MODULE_ORDER, MODULE_REGISTRY
from maapetit.agent.daily.runtime import Executors
from maapetit.agent.diagnostics import save_image
from maapetit.agent.file_io import write_json
from maapetit.agent.i18n import tr
from maapetit.agent.registration import agent_action
from maapetit.agent.telemetry import emit_event, record_task_metrics
from maapetit.paths import app_root

ROOT = app_root()


def _selected_modules(params: dict[str, Any]) -> list[str]:
    explicit = params.get("modules")
    if isinstance(explicit, dict):
        return [mid for mid in DEFAULT_MODULE_ORDER if explicit.get(mid, False)]
    if isinstance(explicit, list):
        return [mid for mid in DEFAULT_MODULE_ORDER if mid in explicit]
    flag_map = {mid: params.get(f"enable_{mid}") for mid in DEFAULT_MODULE_ORDER}
    if any(value is not None for value in flag_map.values()):
        return [mid for mid in DEFAULT_MODULE_ORDER if bool(flag_map[mid])]
    return list(DEFAULT_MODULE_ORDER)


@agent_action("DailyRoutineAction", stop_on_failure=True)
class DailyRoutineAction(CustomAction):
    def run(self, context, argv):
        runtime = Executors(context)
        params = parse_custom_param(argv.custom_action_param)
        check_main_ui = bool(params.get("check_main_ui", True))
        skip_completed = bool(params.get("skip_completed_today", False))
        modules = _selected_modules(params)
        day_key = server_day_key()
        reset_at = next_daily_reset().strftime("%m-%d %H:%M")

        runtime.log(tr("daily.started", day_key=day_key, reset_at=reset_at))
        if not modules:
            runtime.log(tr("daily.no_modules"))
            return True

        if check_main_ui:
            if runtime.ui.ensure_main_hud():
                runtime.log(tr("daily.hud_ok"))
            else:
                runtime.log(tr("daily.hud_unsure"))

        done_count = 0
        skipped_count = 0
        warn_count = 0
        module_statuses: dict[str, str] = {}

        try:
            for module_id in modules:
                if runtime.stopped:
                    runtime.log(tr("daily.stop_requested"))
                    return False
                label, runner = MODULE_REGISTRY[module_id]
                if skip_completed and is_module_completed_today(module_id, day_key):
                    runtime.log(tr("daily.already_done", label=label, day_key=day_key))
                    skipped_count += 1
                    module_statuses[module_id] = "skipped"
                    continue
                try:
                    result = runner(runtime, params)
                except Exception as error:
                    runtime.diagnostic(f"daily_{module_id}", str(error))
                    runtime.log(tr("daily.module_error", label=label, error=error))
                    record_module_result(module_id, "failed", str(error), day_key=day_key)
                    warn_count += 1
                    module_statuses[module_id] = "failed"
                    continue

                module_statuses[module_id] = str(result.status)
                if result.status == "done":
                    done_count += 1
                    record_module_result(module_id, "done", result.summary, day_key=day_key)
                elif result.status == "skipped":
                    skipped_count += 1
                else:
                    warn_count += 1
                runtime.log(tr("daily.module_result", label=result.label, summary=result.summary))
        finally:
            record_task_metrics(done=done_count, skipped=skipped_count, warn=warn_count, total=len(modules))
            if module_statuses:
                emit_event(
                    "daily_summary",
                    {
                        "modules": module_statuses,
                        "done": done_count,
                        "skipped": skipped_count,
                        "warn": warn_count,
                    },
                )

        runtime.log(
            tr("daily.finished", done_count=done_count, skipped_count=skipped_count, warn_count=warn_count)
        )
        return True


@agent_action("maapetit.daily_module")
class DailyModuleAction(CustomAction):
    """Run a single named daily module independently."""

    def run(self, context, argv):
        runtime = Executors(context)
        params = parse_custom_param(argv.custom_action_param)
        module_id = str(params.get("module") or "")
        if module_id not in MODULE_REGISTRY:
            runtime.log(tr("daily.unknown_module", module_id=module_id))
            return False
        label, runner = MODULE_REGISTRY[module_id]
        day_key = server_day_key()
        runtime.log(tr("daily.single_started", label=label, day_key=day_key))
        result = runner(runtime, params)
        if result.status == "done":
            record_module_result(module_id, "done", result.summary, day_key=day_key)
        runtime.log(tr("daily.module_result", label=result.label, summary=result.summary))
        return result.status in {"done", "skipped"}


@agent_action("InspectUIAction")
class InspectUIAction(CustomAction):
    """Capture a 1280x720 UID-masked screenshot + full OCR box dump for Day-1 calibration."""

    def run(self, context, argv):
        runtime = Executors(context)
        params = parse_custom_param(argv.custom_action_param)
        save_snapshot = bool(params.get("save_snapshot", True))
        raw_tag = str(params.get("tag") or "screen").strip()
        tag = re.sub(r"[^a-zA-Z0-9_\u4e00-\u9fff-]", "_", raw_tag)[:32] or "screen"

        frame = runtime.capture()
        h, w = frame.shape[:2]
        hud = runtime.ui.is_main_hud(frame=frame)
        phone = runtime.ui.is_phone_open(frame=frame)
        hits = runtime.ocr(frame=frame)

        detected_apps = [
            app_id
            for app_id, labels in PHONE_APPS.items()
            if any(any(lbl in hit.text for lbl in labels) for hit in hits)
        ]
        detected_missions = [
            {"text": hit.text, "tier": tier, "box": list(hit.box)}
            for hit in hits
            if (tier := classify_daily_mission(hit.text)) is not None
        ]

        saved_note = ""
        if save_snapshot:
            now = datetime.now().astimezone()
            folder = ROOT / "debug" / "calibration"
            stem = f"{now.strftime('%Y%m%d-%H%M%S')}-{tag}"
            img_path = save_image(folder / f"{stem}.png", frame, full_frame=True)
            json_path = folder / f"{stem}.json"
            payload = {
                "captured_at": now.isoformat(timespec="seconds"),
                "tag": tag,
                "frame_size": [int(w), int(h)],
                "is_main_hud": hud,
                "is_phone_open": phone,
                "detected_phone_apps": detected_apps,
                "detected_daily_missions": detected_missions,
                "ocr_count": len(hits),
                "ocr_hits": [
                    {
                        "text": hit.text,
                        "box": list(hit.box),
                        "center": list(hit.center),
                        "score": round(float(hit.score), 4),
                    }
                    for hit in hits
                ],
            }
            write_json(json_path, payload)
            saved_note = tr("daily.saved_note", image=img_path.name, data=json_path.name)

        sample = " | ".join(hit.text for hit in hits[:20]) if hits else tr("daily.no_text")
        runtime.log(
            tr("daily.selfcheck", w=w, h=h, hud=hud, phone=phone, len=len(hits), saved_note=saved_note)
        )
        runtime.log(tr("daily.ocr_sample", sample=sample), detail=True)
        return True
