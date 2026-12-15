"""基于 CreditDaddy 账号库的一键切号 + 自动合并会话引擎。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from .creditdaddy import CreditDaddyAccount
from .loomy import merge_loomy_accounts
from .paths import default_backup_root, detect_loomy_dirs, detect_trae_dirs, detect_workbuddy_dirs
from .safety import create_backup
from .trae import merge_trae_memories
from .workbuddy import merge_workbuddy_accounts


def _extract_session_token(raw: dict) -> Optional[str]:
    """从 CreditDaddy 账号字典中安全提取 session/token 字段（绝不打印到日志）。"""
    for key in ("session", "access_token", "accessToken", "token", "cookie", "cookies"):
        val = raw.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    creds = raw.get("credentials") or raw.get("auth")
    if isinstance(creds, dict):
        for key in ("session", "access_token", "accessToken", "token"):
            val = creds.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    return None


def switch_and_merge_account(
    account: CreditDaddyAccount,
    dry_run: bool = False,
    custom_wb_dir: Optional[str] = None,
    custom_loomy_dir: Optional[str] = None,
    backup_root: Optional[Path] = None,
) -> int:
    """根据 CreditDaddy 中选中的账号，执行切号（写入本地登录态）+ 自动合并所有历史会话。"""
    provider = account.provider.lower()
    uid = account.account_id
    b_root = backup_root or default_backup_root()

    print(f"[目标账号] [{account.provider}] {account.label} (UID: {uid})")

    # 1. 讯飞 Loomy：直接写入 auth-session.json 切号 + 合并所有历史会话
    if "loomy" in provider:
        dirs = detect_loomy_dirs(custom_loomy_dir)
        if not dirs:
            print("[提示] 未找到本机 Loomy 数据目录，请先在「讯飞 Loomy」标签页指定目录。")
            return 1
        root_dir = dirs[0]
        auth_files = list(root_dir.rglob("auth-session.json"))
        auth_path = auth_files[0] if auth_files else (root_dir / "auth-session.json")

        token = _extract_session_token(account.raw)
        if not dry_run:
            rec = create_backup("loomy_switch", root_dir, b_root)
            print(f"[备份] 切号前已自动备份: {rec.backup_id}")

            existing = {}
            if auth_path.is_file():
                try:
                    existing = json.loads(auth_path.read_text(encoding="utf-8"))
                except Exception:
                    existing = {}
            if uid and uid != "-":
                existing["userid"] = uid
            if token:
                existing["session"] = token
            phone = account.raw.get("phone") or account.raw.get("mobile")
            if phone:
                existing["phone"] = str(phone)
            auth_path.parent.mkdir(parents=True, exist_ok=True)
            auth_path.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"[切号成功] 已将登录态写入 {auth_path}")
        else:
            print(f"[预览] 将把账号 {account.label} 的登录态写入 {auth_path}")

        report = merge_loomy_accounts(root_dir, target_uid=uid, dry_run=dry_run)
        print(
            f"[会话合并] SQLite 迁移 {report.db_rows_updated} 条，"
            f"文件补齐 {report.files_copied} 个，JSON 合并 {report.json_keys_merged} 项。"
        )
        if not dry_run:
            print("现在可以直接打开讯飞 Loomy，已是新账号且保留所有历史会话！")
        return 0

    # 2. WorkBuddy：自动将所有历史会话合并到目标 UID
    if "workbuddy" in provider or "codebuddy" in provider:
        dirs = detect_workbuddy_dirs(custom_wb_dir)
        if not dirs:
            print("[提示] 未找到本机 WorkBuddy 数据目录。")
            return 1
        root_dir = dirs[0]
        if not dry_run:
            rec = create_backup("workbuddy_switch", root_dir, b_root)
            print(f"[备份] 合并前已自动备份: {rec.backup_id}")
        report = merge_workbuddy_accounts(root_dir, target_uid=uid, dry_run=dry_run)
        print(
            f"[会话合并] 已将所有历史账号会话合并到 {account.label} ({uid})："
            f"SQLite {report.db_rows_updated} 条，文件 {report.files_copied} 个。"
        )
        print("[提示] 请在 WorkBuddy 客户端或 CreditDaddy 中切换到该账号，打开即可直接继续之前的对话。")
        return 0

    # 3. Trae CN：合并本地记忆
    if "trae" in provider:
        trae_dirs = detect_trae_dirs()
        if trae_dirs:
            mem_report = merge_trae_memories(trae_dirs, dry_run=dry_run)
            if mem_report:
                print(f"[Trae CN] 已合并 {mem_report.source_files_count} 个本地记忆文件 -> {mem_report.output_file}")
        print("[提示] 请在 Trae CN 或 CreditDaddy 中切换到该账号，并配合项目的 .ai-handoff.md 无缝接力。")
        return 0

    print(f"[提示] 平台 [{account.provider}] 暂不支持自动写入客户端登录态，请先在 CreditDaddy 中切换。")
    return 0
