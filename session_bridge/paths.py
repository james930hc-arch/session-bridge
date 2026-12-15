"""跨平台客户端本地数据路径探测。"""

from __future__ import annotations

import hashlib
import os
import platform
from pathlib import Path
from typing import List


def get_os_name() -> str:
    return platform.system().lower()


def detect_workbuddy_dirs(custom_dir: str | None = None) -> List[Path]:
    """自动探测本机 WorkBuddy / CodeBuddy 数据目录。"""
    if custom_dir:
        p = Path(custom_dir).expanduser().resolve()
        return [p] if p.exists() else []

    home = Path.home()
    system = get_os_name()
    candidates: List[Path] = []

    if system == "windows":
        appdata = Path(os.environ.get("APPDATA", home / "AppData" / "Roaming"))
        localappdata = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
        candidates.extend([
            home / ".workbuddy",
            appdata / "WorkBuddy",
            localappdata / "WorkBuddy",
            localappdata / "CodeBuddyExtension" / "Data",
            appdata / "CodeBuddy",
        ])
    elif system == "darwin":
        app_support = home / "Library" / "Application Support"
        candidates.extend([
            home / ".workbuddy",
            app_support / "WorkBuddy",
            app_support / "CodeBuddy",
        ])
    else:
        xdg = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config"))
        candidates.extend([
            home / ".workbuddy",
            xdg / "WorkBuddy",
            xdg / "CodeBuddy",
        ])

    seen = set()
    existing: List[Path] = []
    for c in candidates:
        resolved = c.expanduser()
        if resolved.exists() and str(resolved) not in seen:
            seen.add(str(resolved))
            existing.append(resolved)
    return existing


def detect_trae_dirs(custom_dir: str | None = None) -> List[Path]:
    """自动探测本机 Trae CN 配置与记忆目录。"""
    if custom_dir:
        p = Path(custom_dir).expanduser().resolve()
        return [p] if p.exists() else []

    home = Path.home()
    system = get_os_name()
    candidates: List[Path] = []

    if system == "windows":
        appdata = Path(os.environ.get("APPDATA", home / "AppData" / "Roaming"))
        candidates.extend([
            appdata / "Trae CN",
            home / ".trae-cn",
            appdata / "Trae",
            home / ".trae",
        ])
    elif system == "darwin":
        app_support = home / "Library" / "Application Support"
        candidates.extend([
            app_support / "Trae CN",
            home / ".trae-cn",
            app_support / "Trae",
            home / ".trae",
        ])
    else:
        xdg = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config"))
        candidates.extend([
            xdg / "Trae CN",
            home / ".trae-cn",
            xdg / "Trae",
            home / ".trae",
        ])

    seen = set()
    existing: List[Path] = []
    for c in candidates:
        resolved = c.expanduser()
        if resolved.exists() and str(resolved) not in seen:
            seen.add(str(resolved))
            existing.append(resolved)
    return existing


def detect_loomy_dirs(custom_dir: str | None = None) -> List[Path]:
    """自动探测本机 讯飞 Loomy（星火桌面 AI 助理）数据目录。"""
    if custom_dir:
        p = Path(custom_dir).expanduser().resolve()
        return [p] if p.exists() else []

    home = Path.home()
    system = get_os_name()
    candidates: List[Path] = []

    if system == "windows":
        appdata = Path(os.environ.get("APPDATA", home / "AppData" / "Roaming"))
        username = os.environ.get("USERNAME", home.name)
        user_hash = hashlib.sha256(username.encode("utf-8")).hexdigest()[:12]
        candidates.extend([
            Path(r"C:\Users\Public\Loomy") / user_hash / "userData",
            Path(r"C:\Users\Public\Loomy"),
            appdata / "Loomy",
            appdata / "loomy",
            appdata / "loomy-opencode",
            home / ".loomy",
        ])
    elif system == "darwin":
        app_support = home / "Library" / "Application Support"
        candidates.extend([
            app_support / "Loomy",
            app_support / "loomy",
            home / ".loomy",
        ])
    else:
        xdg = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config"))
        candidates.extend([
            xdg / "Loomy",
            xdg / "loomy",
            home / ".loomy",
        ])

    seen = set()
    existing: List[Path] = []
    for c in candidates:
        resolved = c.expanduser()
        if resolved.exists() and str(resolved) not in seen:
            seen.add(str(resolved))
            existing.append(resolved)
    return existing


def default_backup_root() -> Path:
    """默认备份存放目录。"""
    return Path.home() / ".session-bridge" / "backups"
