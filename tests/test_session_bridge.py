"""SessionBridge 自动化单元测试与端到端测试。"""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from session_bridge.cli import main
from session_bridge.creditdaddy import scan_creditdaddy
from session_bridge.loomy import merge_loomy_accounts, scan_loomy
from session_bridge.safety import create_backup, list_backups, restore_backup
from session_bridge.trae import install_project_handoff_rules, merge_trae_memories
from session_bridge.updater import parse_version
from session_bridge.workbuddy import (
    export_latest_jsonl_to_handoff,
    merge_workbuddy_accounts,
    scan_workbuddy,
)


def _create_mock_workbuddy(root: Path) -> None:
    """构造逼真的 WorkBuddy SQLite + UID 隔离目录 + JSONL 测试数据。"""
    root.mkdir(parents=True, exist_ok=True)
    db_path = root / "workbuddy.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE sessions (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            title TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            mem_key TEXT NOT NULL,
            content TEXT NOT NULL,
            UNIQUE(user_id, mem_key)
        )
        """
    )
    # 账号 A 的 2 条会话和 2 条记忆
    conn.execute("INSERT INTO sessions VALUES ('s1', 'uid_A', '修复登录接口')")
    conn.execute("INSERT INTO sessions VALUES ('s2', 'uid_A', '重构数据库')")
    conn.execute("INSERT INTO memories (user_id, mem_key, content) VALUES ('uid_A', 'lang', 'Python')")
    conn.execute("INSERT INTO memories (user_id, mem_key, content) VALUES ('uid_A', 'style', 'PEP8')")
    # 账号 B 的 1 条会话和 1 条冲突记忆 (mem_key='lang')
    conn.execute("INSERT INTO sessions VALUES ('s3', 'uid_B', '前端页面优化')")
    conn.execute("INSERT INTO memories (user_id, mem_key, content) VALUES ('uid_B', 'lang', 'TypeScript')")
    conn.commit()
    conn.close()

    # UID 隔离目录
    uid_a_dir = root / "Data" / "uid_A"
    (uid_a_dir / "sessions").mkdir(parents=True)
    (uid_a_dir / "sessions" / "s1.jsonl").write_text(
        json.dumps({"role": "user", "content": "帮我修一下登录 Bug"}, ensure_ascii=False)
        + "\n"
        + json.dumps({"role": "assistant", "content": "已修复 auth.py 的空指针问题"}, ensure_ascii=False)
        + "\n",
        encoding="utf-8",
    )
    (uid_a_dir / "mcp.json").write_text(
        json.dumps({"mcpServers": {"github": {"cmd": "npx"}, "sqlite": {"cmd": "uvx"}}}),
        encoding="utf-8",
    )

    uid_b_dir = root / "Data" / "uid_B"
    (uid_b_dir / "sessions").mkdir(parents=True)
    (uid_b_dir / "sessions" / "s3.jsonl").write_text(
        json.dumps({"role": "user", "content": "优化按钮样式"}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (uid_b_dir / "mcp.json").write_text(
        json.dumps({"mcpServers": {"github": {"cmd": "custom-npx"}}}),
        encoding="utf-8",
    )


class TestSessionBridge(unittest.TestCase):
    def test_workbuddy_scan_dryrun_merge_and_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            wb_root = tmp_path / ".workbuddy"
            backup_root = tmp_path / "backups"
            _create_mock_workbuddy(wb_root)

            # 1. 扫描验证
            scan = scan_workbuddy(wb_root)
            self.assertIn("uid_A", scan.uid_counts)
            self.assertIn("uid_B", scan.uid_counts)
            self.assertEqual(scan.uid_counts["uid_A"], 4)
            self.assertEqual(scan.uid_counts["uid_B"], 2)

            # 2. Dry-run 不应修改任何数据
            dry_report = merge_workbuddy_accounts(wb_root, target_uid="uid_B", dry_run=True)
            self.assertGreater(dry_report.db_rows_updated, 0)
            self.assertFalse((wb_root / "Data" / "uid_B" / "sessions" / "s1.jsonl").exists())

            # 3. 备份 + 实际合并
            rec = create_backup("workbuddy", wb_root, backup_root)
            report = merge_workbuddy_accounts(wb_root, target_uid="uid_B", dry_run=False)
            # sessions: 2条迁移; memories: 1条迁移(style), 1条冲突跳过(lang)
            self.assertEqual(report.db_rows_updated, 3)
            self.assertEqual(report.db_rows_skipped_conflict, 1)
            self.assertEqual(report.files_copied, 1)
            self.assertEqual(report.json_keys_merged, 1)

            # 验证文件已复制且 JSON 非破坏性合并（保留 B 的 github，补充 A 的 sqlite）
            self.assertTrue((wb_root / "Data" / "uid_B" / "sessions" / "s1.jsonl").exists())
            mcp = json.loads((wb_root / "Data" / "uid_B" / "mcp.json").read_text(encoding="utf-8"))
            self.assertEqual(mcp["mcpServers"]["github"]["cmd"], "custom-npx")
            self.assertEqual(mcp["mcpServers"]["sqlite"]["cmd"], "uvx")

            # 验证 SQLite 中 uid_B 拥有全部 3 条会话
            conn = sqlite3.connect(str(wb_root / "workbuddy.db"))
            cnt = conn.execute("SELECT COUNT(*) FROM sessions WHERE user_id='uid_B'").fetchone()[0]
            lang = conn.execute(
                "SELECT content FROM memories WHERE user_id='uid_B' AND mem_key='lang'"
            ).fetchone()[0]
            conn.close()
            self.assertEqual(cnt, 3)
            self.assertEqual(lang, "TypeScript")  # 冲突时保留目标账号数据

            # 4. 验证一键回滚
            backups = list_backups(backup_root)
            self.assertEqual(len(backups), 1)
            restore_backup(rec)
            self.assertFalse((wb_root / "Data" / "uid_B" / "sessions" / "s1.jsonl").exists())

    def test_export_handoff_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            wb_root = tmp_path / ".workbuddy"
            _create_mock_workbuddy(wb_root)
            out = export_latest_jsonl_to_handoff(wb_root, tmp_path / "HANDOFF.md")
            self.assertIsNotNone(out)
            content = out.read_text(encoding="utf-8")
            self.assertIn("SessionBridge Handoff", content)

    def test_trae_memory_merge_and_project_rules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            trae_root = tmp_path / ".trae-cn"
            mem_dir = trae_root / "memory"
            mem_dir.mkdir(parents=True)
            (mem_dir / "account_a.md").write_text("- 偏好 Python\n- 使用 pytest\n", encoding="utf-8")
            (mem_dir / "account_b.md").write_text("- 偏好 Python\n- 使用 Docker\n", encoding="utf-8")

            report = merge_trae_memories([trae_root], dry_run=False)
            self.assertIsNotNone(report)
            merged_text = report.output_file.read_text(encoding="utf-8")
            self.assertEqual(merged_text.count("偏好 Python"), 1)
            self.assertIn("使用 pytest", merged_text)
            self.assertIn("使用 Docker", merged_text)

            proj_dir = tmp_path / "my_project"
            proj_dir.mkdir()
            created = install_project_handoff_rules(proj_dir)
            self.assertEqual(len(created), 2)
            self.assertTrue((proj_dir / ".trae" / "rules" / "session_handoff.md").exists())
            self.assertTrue((proj_dir / ".ai-handoff.md").exists())

    def test_cli_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            wb_root = tmp_path / ".workbuddy"
            backup_root = tmp_path / "backups"
            _create_mock_workbuddy(wb_root)

            rc = main([
                "merge-workbuddy",
                "--workbuddy-dir", str(wb_root),
                "--target-uid", "uid_B",
                "--backup-dir", str(backup_root),
                "--force",
            ])
            self.assertEqual(rc, 0)
            self.assertTrue((wb_root / "Data" / "uid_B" / "sessions" / "s1.jsonl").exists())

            rc_exp = main([
                "export-handoff",
                "--workbuddy-dir", str(wb_root),
                "--output", str(tmp_path / "out.md"),
            ])
            self.assertEqual(rc_exp, 0)
            self.assertTrue((tmp_path / "out.md").exists())

    def test_loomy_scan_and_merge(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            loomy_root = tmp_path / "Loomy" / "userData"
            _create_mock_workbuddy(loomy_root)
            (loomy_root / "auth-session.json").write_text(
                json.dumps({"userid": "uid_B", "phone": "13800001234", "session": "tok"}),
                encoding="utf-8",
            )

            scan = scan_loomy(loomy_root)
            self.assertEqual(scan.current_userid, "uid_B")
            self.assertEqual(scan.current_phone, "13800001234")

            report = merge_loomy_accounts(loomy_root, dry_run=False)
            self.assertEqual(report.target_uid, "uid_B")
            self.assertEqual(report.db_rows_updated, 3)
            self.assertTrue((loomy_root / "Data" / "uid_B" / "sessions" / "s1.jsonl").exists())

            rc = main([
                "merge-loomy",
                "--loomy-dir", str(loomy_root),
                "--target-uid", "uid_B",
                "--dry-run",
            ])
            self.assertEqual(rc, 0)

    def test_creditdaddy_scanner_and_version_compare(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            # 1. 明文 accounts.json
            cd_dir = tmp_path / "CreditDaddy"
            cd_dir.mkdir()
            (cd_dir / "accounts.json").write_text(
                json.dumps({
                    "workbuddy": [{"user_id": "wb_1", "note": "主力号"}],
                    "trae": [{"uid": "tr_1", "email": "a@example.com"}],
                }, ensure_ascii=False),
                encoding="utf-8",
            )
            res = scan_creditdaddy(str(cd_dir))
            self.assertFalse(res.encrypted)
            self.assertEqual(len(res.accounts), 2)

            # 2. 静态加密 accounts.json 检测
            enc_dir = tmp_path / "CreditDaddyEnc"
            enc_dir.mkdir()
            (enc_dir / "accounts.json").write_text(
                json.dumps({"iv": "abc", "ciphertext": "xyz"}),
                encoding="utf-8",
            )
            res_enc = scan_creditdaddy(str(enc_dir))
            self.assertTrue(res_enc.encrypted)

        # 3. 版本比较
        self.assertTrue(parse_version("v1.2.0") > parse_version("1.1.0"))
        self.assertFalse(parse_version("1.2.0") > parse_version("v1.2.0"))


if __name__ == "__main__":
    unittest.main()
