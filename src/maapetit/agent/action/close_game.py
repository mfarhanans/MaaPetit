"""Cleanly close the connected 《星布谷地》(Petit Planet) game client."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import re
import time as wall_time

from maa.custom_action import CustomAction

from maapetit.agent.client_config import parse_custom_param
from maapetit.agent.daily.runtime import Runtime
from maapetit.agent.i18n import tr
from maapetit.agent.registration import agent_action
from maapetit.agent.task_control import TaskStopped


WM_CLOSE = 0x0010
PROCESS_TERMINATE = 0x0001
PROCESS_SYNCHRONIZE = 0x00100000
WAIT_OBJECT_0 = 0x00000000

ALLOWED_CLASSES = {"UnityWndClass", "UnrealWindow"}
TITLE_PATTERN = re.compile(r"\s*(Petit\s*Planet|星布谷地)\s*")


def _is_process_alive(kernel32: ctypes.WinDLL, pid: int) -> bool:
    handle = kernel32.OpenProcess(PROCESS_SYNCHRONIZE, False, pid)
    if not handle:
        return False
    try:
        return bool(kernel32.WaitForSingleObject(handle, 0) != WAIT_OBJECT_0)
    finally:
        kernel32.CloseHandle(handle)


def _terminate_process(kernel32: ctypes.WinDLL, pid: int) -> bool:
    handle = kernel32.OpenProcess(PROCESS_TERMINATE | PROCESS_SYNCHRONIZE, False, pid)
    if not handle:
        return False
    try:
        if not kernel32.TerminateProcess(handle, 0):
            return False
        kernel32.WaitForSingleObject(handle, 3000)
        return True
    finally:
        kernel32.CloseHandle(handle)


def _sleep_stoppable(runtime: Runtime, seconds: float) -> None:
    deadline = wall_time.monotonic() + max(0.0, float(seconds))
    while True:
        if runtime.stopped:
            raise TaskStopped("任务已停止。")
        remaining = deadline - wall_time.monotonic()
        if remaining <= 0:
            return
        wall_time.sleep(min(0.05, remaining))


@agent_action("maapetit.close_game")
class CloseGameAction(CustomAction):
    """Gracefully close the connected 《星布谷地》 window, with optional force-exit fallback."""

    def run(self, context, argv):
        runtime = Runtime(context, allow_background=True)
        params = parse_custom_param(argv.custom_action_param)
        force_kill = bool(params.get("force_kill", True))
        graceful_wait = max(1.0, min(20.0, float(params.get("graceful_wait", 6.0))))

        if os.name != "nt":
            runtime.log(tr("close_game.linux_unsupported"))
            return False

        try:
            info = runtime.controller.info
        except Exception as exc:
            runtime.log(tr("close_game.window_info_failed", exc=exc))
            return False

        from maapetit.agent.navigation.controller import is_win32_controller_info

        if not is_win32_controller_info(info):
            runtime.log(tr("close_game.no_window"))
            return True
        hwnd = info["hwnd"]

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        user32.IsWindow.argtypes = [wintypes.HWND]
        user32.IsWindow.restype = wintypes.BOOL
        user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetClassNameW.restype = ctypes.c_int
        user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        user32.GetWindowTextLengthW.restype = ctypes.c_int
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetWindowTextW.restype = ctypes.c_int
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.PostMessageW.restype = wintypes.BOOL

        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
        kernel32.TerminateProcess.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        if not user32.IsWindow(hwnd):
            runtime.log(tr("close_game.window_closed"))
            return True

        cls_buf = ctypes.create_unicode_buffer(257)
        user32.GetClassNameW(hwnd, cls_buf, len(cls_buf))
        title_len = user32.GetWindowTextLengthW(hwnd)
        title_buf = ctypes.create_unicode_buffer(max(1, title_len + 1))
        if title_len > 0:
            user32.GetWindowTextW(hwnd, title_buf, len(title_buf))

        if cls_buf.value not in ALLOWED_CLASSES or not TITLE_PATTERN.fullmatch(title_buf.value):
            runtime.log(tr("close_game.wrong_window"))
            return False

        pid_val = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid_val))
        pid = int(pid_val.value)

        if runtime.stopped:
            raise TaskStopped("任务已停止。")

        runtime.log(tr("close_game.closing"))
        user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)

        deadline = wall_time.monotonic() + graceful_wait
        while wall_time.monotonic() < deadline:
            if not user32.IsWindow(hwnd) and (pid <= 0 or not _is_process_alive(kernel32, pid)):
                runtime.log(tr("close_game.closed_graceful"))
                return True
            _sleep_stoppable(runtime, 0.25)

        if force_kill and pid > 0 and _is_process_alive(kernel32, pid):
            runtime.log(tr("close_game.force_killing"), detail=True)
            if _terminate_process(kernel32, pid):
                runtime.log(tr("close_game.closed_forced"))
                return True
            runtime.log(tr("close_game.kill_failed"))
            return False

        if not user32.IsWindow(hwnd):
            runtime.log(tr("close_game.closed_window"))
            return True

        runtime.log(tr("close_game.still_running"))
        return True
