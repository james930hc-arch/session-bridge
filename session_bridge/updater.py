"""GitHub Releases 一键检查更新与 Windows EXE 自动替换升级。"""

from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple

from . import __version__

GITHUB_REPO = "james930hc-arch/session-bridge"
LATEST_RELEASE_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"


@dataclass
class UpdateInfo:
    current_version: str
    latest_version: str
    has_update: bool
    release_url: str
    exe_download_url: Optional[str] = None
    notes: str = ""


def parse_version(v: str) -> Tuple[int, ...]:
    cleaned = v.strip().lstrip("vV")
    parts = []
    for seg in cleaned.split("."):
        digits = "".join(ch for ch in seg if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def check_for_updates(timeout: int = 10) -> UpdateInfo:
    """查询 GitHub 最新 Release 版本信息。"""
    req = urllib.request.Request(
        LATEST_RELEASE_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"SessionBridge/{__version__}",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    latest_tag = str(data.get("tag_name") or __version__).lstrip("vV")
    release_url = str(data.get("html_url") or f"https://github.com/{GITHUB_REPO}/releases")
    notes = str(data.get("body") or "").strip()

    exe_url: Optional[str] = None
    for asset in data.get("assets", []):
        name = str(asset.get("name") or "")
        if name.lower().endswith(".exe"):
            exe_url = str(asset.get("browser_download_url") or "")
            break

    has_update = parse_version(latest_tag) > parse_version(__version__)
    return UpdateInfo(
        current_version=__version__,
        latest_version=latest_tag,
        has_update=has_update,
        release_url=release_url,
        exe_download_url=exe_url,
        notes=notes,
    )


def download_and_apply_windows_update(download_url: str) -> Path:
    """下载新版 EXE 并通过临时批处理脚本在当前进程退出后自动替换并重启。"""
    if not getattr(sys, "frozen", False) or platform.system().lower() != "windows":
        raise RuntimeError("自动替换仅支持 Windows 打包版 SessionBridge.exe。")

    current_exe = Path(sys.executable).resolve()
    new_exe = current_exe.with_suffix(".exe.new")

    req = urllib.request.Request(
        download_url,
        headers={"User-Agent": f"SessionBridge/{__version__}"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp, open(new_exe, "wb") as f:
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            f.write(chunk)

    bat_path = Path(tempfile.gettempdir()) / "session_bridge_self_update.bat"
    bat_content = (
        "@echo off\r\n"
        "setlocal\r\n"
        "set /a tries=0\r\n"
        ":retry\r\n"
        "ping 127.0.0.1 -n 2 >nul\r\n"
        f'move /y "{new_exe}" "{current_exe}" >nul 2>&1\r\n'
        "if errorlevel 1 (\r\n"
        "  set /a tries+=1\r\n"
        "  if %tries% lss 15 goto retry\r\n"
        ")\r\n"
        f'start "" /D "{current_exe.parent}" "{current_exe}"\r\n'
        'del "%~f0"\r\n'
    )
    bat_path.write_text(bat_content, encoding="utf-8")

    subprocess.Popen(
        ["cmd", "/c", str(bat_path)],
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        close_fds=True,
    )
    return new_exe
