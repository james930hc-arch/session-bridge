"""讯飞 Loomy（星火桌面 AI 助理）多账号凭据探测与会话合并引擎。"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from .workbuddy import (
    WorkBuddyMergeReport,
    merge_workbuddy_accounts,
    scan_workbuddy,
)


@dataclass
class LoomyScanResult:
    root_dir: Path
    current_userid: Optional[str] = None
    current_phone: Optional[str] = None
    auth_files: List[Path] = field(default_factory=list)
    uid_counts: Dict[str, int] = field(default_factory=dict)
    uid_dirs: Dict[str, Path] = field(default_factory=dict)


def scan_loomy(root_dir: Path) -> LoomyScanResult:
    """扫描讯飞 Loomy 数据目录：读取 auth-session.json 并发现所有历史账号会话。"""
    result = LoomyScanResult(root_dir=root_dir)
    if not root_dir.exists():
        return result

    # 1. 读取 auth-session.json 获取当前登录的 userid / phone
    for auth_file in sorted(root_dir.rglob("auth-session.json")):
        result.auth_files.append(auth_file)
        try:
            data = json.loads(auth_file.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                uid = data.get("userid") or data.get("user_id") or data.get("uid")
                phone = data.get("phone") or data.get("mobile")
                if uid and not result.current_userid:
                    result.current_userid = str(uid)
                if phone and not result.current_phone:
                    result.current_phone = str(phone)
        except Exception:
            continue

    # 2. 复用通用的 SQLite + UID 目录扫描逻辑
    wb_scan = scan_workbuddy(root_dir)
    result.uid_counts = dict(wb_scan.uid_counts)
    result.uid_dirs = dict(wb_scan.uid_dirs)
    if result.current_userid:
        result.uid_counts.setdefault(result.current_userid, 0)
    elif wb_scan.recommended_target_uid:
        result.current_userid = wb_scan.recommended_target_uid

    return result


def merge_loomy_accounts(
    root_dir: Path,
    target_uid: Optional[str] = None,
    dry_run: bool = False,
) -> WorkBuddyMergeReport:
    """将讯飞 Loomy 本地所有历史账号的会话/记忆安全合并到当前账号。"""
    scan = scan_loomy(root_dir)
    resolved_uid = target_uid or scan.current_userid
    if not resolved_uid:
        raise ValueError("未能自动识别 Loomy 当前账号 userid，请使用 --target-uid 手动指定。")
    return merge_workbuddy_accounts(root_dir, target_uid=resolved_uid, dry_run=dry_run)
