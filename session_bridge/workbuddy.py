"""WorkBuddy / CodeBuddy 本地多账号会话、记忆与配置合并引擎。"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

USER_ID_COLUMNS = ("user_id", "userId", "uid")
DB_EXTENSIONS = (".db", ".sqlite", ".sqlite3")
SKIP_DIR_NAMES = {
    "connectors-marketplace-sources",
    "node_modules",
    ".git",
    "cache",
    "caches",
    "code cache",
    "gpucache",
    "logs",
    "tmp",
    "temp",
    "backups",
}


@dataclass
class WorkBuddyScanResult:
    root_dir: Path
    db_files: List[Path] = field(default_factory=list)
    uid_counts: Dict[str, int] = field(default_factory=dict)
    uid_dirs: Dict[str, Path] = field(default_factory=dict)
    jsonl_files: List[Path] = field(default_factory=list)
    recommended_target_uid: Optional[str] = None


@dataclass
class WorkBuddyMergeReport:
    target_uid: str
    dry_run: bool
    db_rows_updated: int = 0
    db_rows_skipped_conflict: int = 0
    files_copied: int = 0
    files_skipped_existing: int = 0
    json_keys_merged: int = 0
    details: List[str] = field(default_factory=list)


def _find_user_id_column(conn: sqlite3.Connection, table: str) -> Optional[str]:
    cur = conn.execute(f'PRAGMA table_info("{table}")')
    cols = [row[1] for row in cur.fetchall()]
    for candidate in USER_ID_COLUMNS:
        if candidate in cols:
            return candidate
    return None


def _is_uid_like_dir(path: Path) -> bool:
    """判断目录是否像账号 UID 隔离目录（包含 sessions/history/memory/jsonl/mcp.json）。"""
    if not path.is_dir():
        return False
    name = path.name
    if name.startswith(".") or name.lower() in {"backups", "logs", "cache", "tmp", "temp", "node_modules"}:
        return False
    markers = ("sessions", "history", "memory", "mcp.json", "conversations")
    for m in markers:
        if (path / m).exists():
            return True
    if any(path.glob("*.jsonl")):
        return True
    return False


def scan_workbuddy(root_dir: Path) -> WorkBuddyScanResult:
    """扫描 WorkBuddy 数据目录，发现所有 SQLite 库、UID 目录与会话文件。"""
    result = WorkBuddyScanResult(root_dir=root_dir)
    if not root_dir.exists():
        return result

    # 1. 安全遍历目录（跳过插件市场/缓存等超长路径目录，避免 Windows MAX_PATH 报错）
    for dirpath, dirnames, filenames in os.walk(root_dir, onerror=lambda _e: None):
        dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIR_NAMES]
        base_p = Path(dirpath)
        for fname in filenames:
            low = fname.lower()
            if low.endswith(DB_EXTENSIONS):
                result.db_files.append(base_p / fname)
            elif low.endswith(".jsonl"):
                result.jsonl_files.append(base_p / fname)

    latest_uid: Optional[str] = None
    latest_mtime = -1.0

    for db_path in result.db_files:
        try:
            conn = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
            tables = [
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                ).fetchall()
            ]
            for tbl in tables:
                uid_col = _find_user_id_column(conn, tbl)
                if not uid_col:
                    continue
                rows = conn.execute(
                    f'SELECT "{uid_col}", COUNT(*) FROM "{tbl}" '
                    f'WHERE "{uid_col}" IS NOT NULL AND "{uid_col}" != "" '
                    f'GROUP BY "{uid_col}"'
                ).fetchall()
                for uid, cnt in rows:
                    uid_str = str(uid)
                    result.uid_counts[uid_str] = result.uid_counts.get(uid_str, 0) + int(cnt)
                # 猜测最近活跃的账号（按最后一条 rowid）
                last_row = conn.execute(
                    f'SELECT "{uid_col}" FROM "{tbl}" '
                    f'WHERE "{uid_col}" IS NOT NULL AND "{uid_col}" != "" '
                    f'ORDER BY rowid DESC LIMIT 1'
                ).fetchone()
                if last_row:
                    mtime = db_path.stat().st_mtime
                    if mtime >= latest_mtime:
                        latest_mtime = mtime
                        latest_uid = str(last_row[0])
            conn.close()
        except Exception:
            continue

    # 2. 扫描 UID 隔离目录（检查 root_dir 及其 Data/users 子目录）
    search_bases = [root_dir]
    for sub in ("Data", "data", "users", "accounts"):
        if (root_dir / sub).is_dir():
            search_bases.append(root_dir / sub)

    for base in search_bases:
        for child in base.iterdir():
            if _is_uid_like_dir(child):
                uid_str = child.name
                result.uid_dirs[uid_str] = child
                result.uid_counts.setdefault(uid_str, 0)
                mtime = child.stat().st_mtime
                if latest_uid is None or mtime > latest_mtime:
                    latest_mtime = mtime
                    latest_uid = uid_str

    result.jsonl_files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    result.recommended_target_uid = latest_uid
    return result


def _merge_json_dict_file(src: Path, dst: Path, dry_run: bool) -> int:
    """非破坏性合并 JSON 对象文件：保留目标已有键，补充源文件中缺失的键。"""
    try:
        src_data = json.loads(src.read_text(encoding="utf-8"))
        dst_data = json.loads(dst.read_text(encoding="utf-8"))
    except Exception:
        return 0

    if not isinstance(src_data, dict) or not isinstance(dst_data, dict):
        return 0

    added = 0
    for k, v in src_data.items():
        if k not in dst_data:
            dst_data[k] = v
            added += 1
        elif isinstance(v, dict) and isinstance(dst_data[k], dict):
            for sk, sv in v.items():
                if sk not in dst_data[k]:
                    dst_data[k][sk] = sv
                    added += 1

    if added > 0 and not dry_run:
        dst.write_text(json.dumps(dst_data, ensure_ascii=False, indent=2), encoding="utf-8")
    return added


def merge_workbuddy_accounts(
    root_dir: Path,
    target_uid: str,
    dry_run: bool = False,
) -> WorkBuddyMergeReport:
    """将 WorkBuddy 下所有历史账号的会话、记忆和配置安全合并到 target_uid。"""
    scan = scan_workbuddy(root_dir)
    report = WorkBuddyMergeReport(target_uid=target_uid, dry_run=dry_run)

    # 1. SQLite user_id 合并
    for db_path in scan.db_files:
        try:
            conn = sqlite3.connect(str(db_path))
            tables = [
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                ).fetchall()
            ]
            db_updated = 0
            db_skipped = 0
            for tbl in tables:
                uid_col = _find_user_id_column(conn, tbl)
                if not uid_col:
                    continue
                rows = conn.execute(
                    f'SELECT rowid, "{uid_col}" FROM "{tbl}" '
                    f'WHERE "{uid_col}" IS NOT NULL AND "{uid_col}" != "" AND "{uid_col}" != ?',
                    (target_uid,),
                ).fetchall()
                if not rows:
                    continue

                if dry_run:
                    db_updated += len(rows)
                    report.details.append(
                        f"[预览] {db_path.name} -> 表 {tbl}: 将迁移 {len(rows)} 条记录到 {target_uid}"
                    )
                    continue

                for rowid, _old_uid in rows:
                    try:
                        conn.execute(
                            f'UPDATE "{tbl}" SET "{uid_col}" = ? WHERE rowid = ?',
                            (target_uid, rowid),
                        )
                        db_updated += 1
                    except sqlite3.IntegrityError:
                        # 遇到唯一约束冲突时跳过，保留目标账号已有数据
                        db_skipped += 1

            if not dry_run and db_updated > 0:
                conn.commit()
                report.details.append(
                    f"[SQLite] {db_path.name}: 已合并 {db_updated} 条记录（跳过冲突 {db_skipped} 条）"
                )
            report.db_rows_updated += db_updated
            report.db_rows_skipped_conflict += db_skipped
            conn.close()
        except Exception as exc:
            report.details.append(f"[警告] 处理数据库 {db_path.name} 失败: {exc}")

    # 2. UID 隔离目录只增不覆盖合并
    if scan.uid_dirs:
        if target_uid in scan.uid_dirs:
            target_dir = scan.uid_dirs[target_uid]
        else:
            # 找一个同级父目录创建目标 UID 目录
            sample_parent = next(iter(scan.uid_dirs.values())).parent
            target_dir = sample_parent / target_uid
            if not dry_run:
                target_dir.mkdir(parents=True, exist_ok=True)

        for uid, src_dir in scan.uid_dirs.items():
            if uid == target_uid:
                continue
            for src_file in src_dir.rglob("*"):
                if not src_file.is_file():
                    continue
                rel = src_file.relative_to(src_dir)
                dst_file = target_dir / rel
                if not dst_file.exists():
                    report.files_copied += 1
                    if not dry_run:
                        dst_file.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(src_file, dst_file)
                elif src_file.suffix.lower() == ".json":
                    merged_keys = _merge_json_dict_file(src_file, dst_file, dry_run=dry_run)
                    if merged_keys > 0:
                        report.json_keys_merged += merged_keys
                    else:
                        report.files_skipped_existing += 1
                else:
                    report.files_skipped_existing += 1
            report.details.append(f"[目录合并] {uid} -> {target_uid}")

    return report


def export_latest_jsonl_to_handoff(
    root_dir: Path,
    output_path: Path,
    max_turns: int = 20,
) -> Optional[Path]:
    """将最近一次 WorkBuddy JSONL 会话导出为干净的 HANDOFF.md 交接文档。"""
    scan = scan_workbuddy(root_dir)
    if not scan.jsonl_files:
        return None

    latest = scan.jsonl_files[0]
    messages: List[Tuple[str, str]] = []
    for line in latest.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        role = str(obj.get("role") or obj.get("sender") or obj.get("type") or "unknown")
        content = obj.get("content") or obj.get("text") or obj.get("message") or ""
        if isinstance(content, list):
            parts = []
            for item in content:
                if isinstance(item, dict) and "text" in item:
                    parts.append(str(item["text"]))
                else:
                    parts.append(str(item))
            content = "\n".join(parts)
        content_str = str(content).strip()
        if content_str:
            messages.append((role, content_str))

    recent = messages[-max_turns:]
    lines = [
        "# AI 会话交接文档 (SessionBridge Handoff)",
        "",
        f"- 来源文件：`{latest}`",
        f"- 导出时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"- 包含最近轮次：{len(recent)} 条消息",
        "",
        "请阅读以下历史上下文，接着上次未完成的工作继续推进：",
        "",
    ]
    for idx, (role, text) in enumerate(recent, 1):
        lines.append(f"## [{idx}] {role}")
        lines.append("")
        lines.append(text)
        lines.append("")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines), encoding="utf-8")
    return output_path
