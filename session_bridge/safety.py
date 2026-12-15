"""安全护栏：进程检测、自动备份与一键回滚。"""

from __future__ import annotations

import json
import platform
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, List


@dataclass
class BackupRecord:
    backup_id: str
    app: str
    source_dir: Path
    backup_dir: Path
    created_at: str


def is_process_running(keywords: List[str]) -> List[str]:
    """检查是否有匹配的客户端进程正在运行，返回命中的进程名列表。"""
    system = platform.system().lower()
    matched: List[str] = []
    try:
        if system == "windows":
            out = subprocess.check_output(
                ["tasklist", "/FO", "CSV", "/NH"],
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=5,
            )
            lines = out.splitlines()
        else:
            out = subprocess.check_output(
                ["ps", "-eo", "comm="],
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=5,
            )
            lines = out.splitlines()

        lower_keywords = [k.lower() for k in keywords]
        for line in lines:
            low = line.lower()
            for kw in lower_keywords:
                if kw in low:
                    name = line.strip().strip('"').split('","')[0]
                    if name and name not in matched:
                        matched.append(name)
    except Exception:
        # 无法检测进程时不阻断，交由用户确认
        return []
    return matched


def create_backup(app: str, source_dir: Path, backup_root: Path) -> BackupRecord:
    """将源目录完整备份到 backup_root/<app>_<timestamp>/data。"""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    backup_id = f"{app}_{ts}"
    backup_dir = backup_root / backup_id
    data_dst = backup_dir / "data"
    backup_dir.mkdir(parents=True, exist_ok=True)

    ignore_fn = shutil.ignore_patterns(
        "connectors-marketplace-sources",
        "node_modules",
        "Cache",
        "cache",
        "Code Cache",
        "GPUCache",
        "logs",
    )
    shutil.copytree(source_dir, data_dst, dirs_exist_ok=True, ignore=ignore_fn)

    manifest = {
        "backup_id": backup_id,
        "app": app,
        "source_dir": str(source_dir.resolve()),
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    (backup_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return BackupRecord(
        backup_id=backup_id,
        app=app,
        source_dir=source_dir.resolve(),
        backup_dir=backup_dir,
        created_at=manifest["created_at"],
    )


def list_backups(backup_root: Path) -> List[BackupRecord]:
    """列出所有历史备份（按时间倒序）。"""
    if not backup_root.exists():
        return []
    records: List[BackupRecord] = []
    for manifest_path in sorted(backup_root.glob("*/manifest.json"), reverse=True):
        try:
            data: Dict[str, str] = json.loads(manifest_path.read_text(encoding="utf-8"))
            records.append(
                BackupRecord(
                    backup_id=data["backup_id"],
                    app=data["app"],
                    source_dir=Path(data["source_dir"]),
                    backup_dir=manifest_path.parent,
                    created_at=data["created_at"],
                )
            )
        except Exception:
            continue
    return records


def restore_backup(record: BackupRecord) -> None:
    """将备份完整还原到原目录。"""
    data_src = record.backup_dir / "data"
    if not data_src.exists():
        raise FileNotFoundError(f"备份数据目录不存在: {data_src}")

    target = record.source_dir
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(data_src, target)
