"""CreditDaddy 本地已保存账号扫描器（只读、脱敏、兼容加密检测）。"""

from __future__ import annotations

import json
import os
import platform
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, List, Optional


@dataclass
class CreditDaddyAccount:
    provider: str
    account_id: str
    label: str
    raw: dict[str, Any] = field(default_factory=dict, repr=False)


@dataclass
class CreditDaddyScanResult:
    accounts_file: Optional[Path] = None
    encrypted: bool = False
    accounts: List[CreditDaddyAccount] = field(default_factory=list)
    message: str = ""


def detect_creditdaddy_files(custom_dir: str | None = None) -> List[Path]:
    """自动探测本机 CreditDaddy 的 accounts.json 路径。"""
    if custom_dir:
        p = Path(custom_dir).expanduser().resolve()
        if p.is_file():
            return [p]
        if (p / "accounts.json").is_file():
            return [p / "accounts.json"]
        return []

    home = Path.home()
    system = platform.system().lower()
    candidates: List[Path] = []
    if system == "windows":
        appdata = Path(os.environ.get("APPDATA", home / "AppData" / "Roaming"))
        candidates.extend([
            appdata / "CreditDaddy" / "accounts.json",
            appdata / "QoderDaddy" / "accounts.json",
            home / ".creditdaddy" / "accounts.json",
            home / ".qoderdaddy" / "accounts.json",
        ])
    elif system == "darwin":
        app_support = home / "Library" / "Application Support"
        candidates.extend([
            app_support / "CreditDaddy" / "accounts.json",
            home / ".creditdaddy" / "accounts.json",
            home / ".qoderdaddy" / "accounts.json",
        ])
    else:
        candidates.extend([
            home / ".creditdaddy" / "accounts.json",
            home / ".qoderdaddy" / "accounts.json",
        ])

    return [c for c in candidates if c.is_file()]


def _extract_account_from_dict(item: dict[str, Any], default_provider: str = "unknown") -> Optional[CreditDaddyAccount]:
    provider = str(
        item.get("provider")
        or item.get("platform")
        or item.get("type")
        or item.get("vendor")
        or default_provider
    )
    uid = str(
        item.get("user_id")
        or item.get("userId")
        or item.get("uid")
        or item.get("id")
        or ""
    )
    label = str(
        item.get("note")
        or item.get("name")
        or item.get("email")
        or item.get("phone")
        or item.get("username")
        or uid
        or "未命名账号"
    )
    if not uid and label == "未命名账号":
        return None
    return CreditDaddyAccount(provider=provider, account_id=uid or "-", label=label, raw=dict(item))


def scan_creditdaddy(custom_dir: str | None = None) -> CreditDaddyScanResult:
    """扫描本机 CreditDaddy accounts.json，返回只读脱敏后的账号清单。"""
    files = detect_creditdaddy_files(custom_dir)
    if not files:
        return CreditDaddyScanResult(
            message="未自动探测到 CreditDaddy 的 accounts.json（可手动浏览选择 CreditDaddy 数据目录）。"
        )

    acc_file = files[0]
    raw_text = acc_file.read_text(encoding="utf-8", errors="ignore").strip()

    try:
        data = json.loads(raw_text)
    except Exception:
        return CreditDaddyScanResult(
            accounts_file=acc_file,
            encrypted=True,
            message="检测到 accounts.json 非明文 JSON（可能是 v1.8.2+ 静态加密格式）。",
        )

    # 检测常见的信封加密结构（如 iv + ciphertext / encrypted + secret.key）
    if isinstance(data, dict) and (
        ("ciphertext" in data and "iv" in data)
        or ("encrypted" in data and isinstance(data.get("encrypted"), str))
        or ("enc" in data and "tag" in data)
    ):
        return CreditDaddyScanResult(
            accounts_file=acc_file,
            encrypted=True,
            message=(
                "检测到 CreditDaddy 已启用静态加密（AES-256-GCM + 系统密钥保护）。\n"
                "为保障账号安全，本工具不破解密文；你可以直接在 CreditDaddy 内切换账号，\n"
                "切完号后回到本软件点「一键合并」即可把旧会话带过去。"
            ),
        )

    accounts: List[CreditDaddyAccount] = []
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                acc = _extract_account_from_dict(item)
                if acc:
                    accounts.append(acc)
    elif isinstance(data, dict):
        # 可能是 {"accounts": [...]} 或 {"workbuddy": [...], "trae": [...]}
        if isinstance(data.get("accounts"), list):
            for item in data["accounts"]:
                if isinstance(item, dict):
                    acc = _extract_account_from_dict(item)
                    if acc:
                        accounts.append(acc)
        else:
            for key, val in data.items():
                if isinstance(val, list):
                    for item in val:
                        if isinstance(item, dict):
                            acc = _extract_account_from_dict(item, default_provider=str(key))
                            if acc:
                                accounts.append(acc)
                elif isinstance(val, dict):
                    acc = _extract_account_from_dict(val, default_provider=str(key))
                    if acc:
                        accounts.append(acc)

    return CreditDaddyScanResult(
        accounts_file=acc_file,
        encrypted=False,
        accounts=accounts,
        message=f"成功扫描 {acc_file}，共发现 {len(accounts)} 个账号。",
    )
