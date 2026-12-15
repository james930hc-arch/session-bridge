"""SessionBridge 中文友好交互菜单与命令行入口。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional

from . import __version__
from .loomy import merge_loomy_accounts, scan_loomy
from .paths import (
    default_backup_root,
    detect_loomy_dirs,
    detect_trae_dirs,
    detect_workbuddy_dirs,
)
from .safety import create_backup, is_process_running, list_backups, restore_backup
from .trae import install_project_handoff_rules, merge_trae_memories, scan_trae
from .workbuddy import (
    export_latest_jsonl_to_handoff,
    merge_workbuddy_accounts,
    scan_workbuddy,
)


def _print_header() -> None:
    print("=" * 56)
    print(f"  SessionBridge v{__version__} — 切号续命助手 (WorkBuddy + Trae CN + 讯飞 Loomy)")
    print("  纯本地操作 · 零反代风险 · 自动备份 · 随时一键回滚")
    print("=" * 56)


def _check_running_warning(keywords: list[str], app_name: str, force: bool = False) -> bool:
    running = is_process_running(keywords)
    if not running:
        return True
    print(f"\n[警告] 检测到 {app_name} 正在运行: {', '.join(running)}")
    print("请先彻底退出客户端（包括右下角系统托盘），避免数据库被占用或退出时覆写！")
    if force:
        print("已指定 --force，继续执行...")
        return True
    ans = input("确认已退出或仍要强制继续？(y/N): ").strip().lower()
    return ans == "y"


def cmd_merge_workbuddy(
    custom_dir: Optional[str] = None,
    target_uid: Optional[str] = None,
    dry_run: bool = False,
    backup_root: Optional[Path] = None,
    force: bool = False,
) -> int:
    dirs = detect_workbuddy_dirs(custom_dir)
    if not dirs:
        print("[提示] 未自动探测到 WorkBuddy 本地数据目录。")
        print("你可以用 --workbuddy-dir 手动指定路径（如 C:\\Users\\你的用户名\\.workbuddy）。")
        return 1

    root_dir = dirs[0]
    print(f"\n[探测] 使用 WorkBuddy 数据目录: {root_dir}")
    scan = scan_workbuddy(root_dir)

    if not scan.uid_counts and not scan.uid_dirs:
        print("[提示] 未在目录中发现多账号记录或 UID 隔离目录。")
        return 0

    print("\n发现以下账号 (user_id):")
    uids = sorted(scan.uid_counts.keys())
    for idx, uid in enumerate(uids, 1):
        tag = " (推荐: 最近活跃)" if uid == scan.recommended_target_uid else ""
        print(f"  {idx}. {uid}  [数据库记录: {scan.uid_counts[uid]} 条]{tag}")

    chosen_uid = target_uid or scan.recommended_target_uid
    if not target_uid and sys.stdin is not None and sys.stdin.isatty():
        raw = input(f"\n请输入要合并到的目标账号 UID（直接回车默认选 {chosen_uid}）: ").strip()
        if raw.isdigit() and 1 <= int(raw) <= len(uids):
            chosen_uid = uids[int(raw) - 1]
        elif raw:
            chosen_uid = raw

    if not chosen_uid:
        print("[错误] 未指定目标 UID。")
        return 1

    if not dry_run:
        if not _check_running_warning(["workbuddy", "codebuddy"], "WorkBuddy", force=force):
            print("已取消操作。")
            return 1
        b_root = backup_root or default_backup_root()
        record = create_backup("workbuddy", root_dir, b_root)
        print(f"[备份] 已自动创建安全备份: {record.backup_id}")

    report = merge_workbuddy_accounts(root_dir, target_uid=chosen_uid, dry_run=dry_run)
    prefix = "[预览模式 - 未做任何修改]" if dry_run else "[合并完成]"
    print(f"\n{prefix} 目标账号: {report.target_uid}")
    print(f"  - SQLite 记录迁移: {report.db_rows_updated} 条（冲突跳过: {report.db_rows_skipped_conflict} 条）")
    print(f"  - 会话/记忆文件补齐: {report.files_copied} 个（已存在跳过: {report.files_skipped_existing} 个）")
    print(f"  - JSON 配置键补充: {report.json_keys_merged} 项")
    for line in report.details:
        print(f"    * {line}")

    if not dry_run:
        print("\n现在可以重新打开 WorkBuddy，旧账号的会话和记忆已经全部合并到当前账号下了！")
    return 0


def cmd_trae_handoff(
    project_dir: Optional[str] = None,
    custom_trae_dir: Optional[str] = None,
    dry_run: bool = False,
    backup_root: Optional[Path] = None,
) -> int:
    trae_dirs = detect_trae_dirs(custom_trae_dir)
    if trae_dirs:
        scan = scan_trae(trae_dirs)
        print(f"\n[探测] 发现 Trae CN 目录: {', '.join(str(d) for d in trae_dirs)}")
        print(f"  - 本地记忆文件: {len(scan.memory_files)} 个")
        print(f"  - 工作区 state.vscdb: {len(scan.vscdb_files)} 个")
        if scan.memory_files:
            if not dry_run:
                b_root = backup_root or default_backup_root()
                mem_parent = scan.memory_files[0].parent
                record = create_backup("trae_memory", mem_parent, b_root)
                print(f"[备份] 已自动备份 Trae 记忆目录: {record.backup_id}")
            mem_report = merge_trae_memories(trae_dirs, dry_run=dry_run)
            if mem_report:
                tag = "[预览]" if dry_run else "[完成]"
                print(
                    f"{tag} 已合并 {mem_report.source_files_count} 个本地记忆文件 -> {mem_report.output_file}"
                )
    else:
        print("\n[提示] 未自动探测到 Trae CN 全局目录（不影响为当前项目安装无缝交接规则）。")

    target_proj = Path(project_dir) if project_dir else Path.cwd()
    if not dry_run:
        created = install_project_handoff_rules(target_proj)
        print(f"\n[项目交接规则已安装] 目录: {target_proj.resolve()}")
        for p in created:
            print(f"  + {p}")
        print("\n用法：切号前对 Trae CN 说「存档」，切到新号后直接说「读取 .ai-handoff.md 继续」即可无缝接手！")
    else:
        print(f"\n[预览] 将在 {target_proj.resolve()} 安装 .trae/rules/session_handoff.md 和 .ai-handoff.md")
    return 0


def cmd_merge_loomy(
    custom_dir: Optional[str] = None,
    target_uid: Optional[str] = None,
    dry_run: bool = False,
    backup_root: Optional[Path] = None,
    force: bool = False,
) -> int:
    dirs = detect_loomy_dirs(custom_dir)
    if not dirs:
        print("[提示] 未自动探测到讯飞 Loomy（星火）本地数据目录。")
        print("你可以用 --loomy-dir 手动指定路径（如 C:\\Users\\Public\\Loomy\\<UserHash>\\userData）。")
        return 1

    root_dir = dirs[0]
    print(f"\n[探测] 使用讯飞 Loomy 数据目录: {root_dir}")
    scan = scan_loomy(root_dir)
    if scan.current_phone:
        print(f"  - 当前登录手机号: {scan.current_phone} (userid: {scan.current_userid})")

    if not scan.uid_counts and not scan.uid_dirs:
        print("[提示] 未在目录中发现多账号记录或 UID 隔离目录。")
        return 0

    uids = sorted(scan.uid_counts.keys())
    print("\n发现以下 Loomy 账号 (userid):")
    for idx, uid in enumerate(uids, 1):
        tag = " (当前登录)" if uid == scan.current_userid else ""
        print(f"  {idx}. {uid}  [数据库记录: {scan.uid_counts[uid]} 条]{tag}")

    chosen_uid = target_uid or scan.current_userid
    if not target_uid and sys.stdin is not None and sys.stdin.isatty():
        raw = input(f"\n请输入要合并到的目标账号 userid（直接回车默认选 {chosen_uid}）: ").strip()
        if raw.isdigit() and 1 <= int(raw) <= len(uids):
            chosen_uid = uids[int(raw) - 1]
        elif raw:
            chosen_uid = raw

    if not chosen_uid:
        print("[错误] 未指定目标 userid。")
        return 1

    if not dry_run:
        if not _check_running_warning(["loomy", "astron"], "讯飞 Loomy", force=force):
            print("已取消操作。")
            return 1
        b_root = backup_root or default_backup_root()
        record = create_backup("loomy", root_dir, b_root)
        print(f"[备份] 已自动创建安全备份: {record.backup_id}")

    report = merge_loomy_accounts(root_dir, target_uid=chosen_uid, dry_run=dry_run)
    prefix = "[预览模式 - 未做任何修改]" if dry_run else "[合并完成]"
    print(f"\n{prefix} 目标账号: {report.target_uid}")
    print(f"  - SQLite 记录迁移: {report.db_rows_updated} 条（冲突跳过: {report.db_rows_skipped_conflict} 条）")
    print(f"  - 会话/记忆文件补齐: {report.files_copied} 个（已存在跳过: {report.files_skipped_existing} 个）")
    print(f"  - JSON 配置键补充: {report.json_keys_merged} 项")
    for line in report.details:
        print(f"    * {line}")
    return 0


def cmd_export_handoff(
    custom_dir: Optional[str] = None,
    output_file: str = "HANDOFF.md",
    max_turns: int = 20,
) -> int:
    dirs = detect_workbuddy_dirs(custom_dir)
    if not dirs:
        print("[提示] 未找到 WorkBuddy 数据目录。")
        return 1
    out = export_latest_jsonl_to_handoff(dirs[0], Path(output_file), max_turns=max_turns)
    if not out:
        print("[提示] 未在 WorkBuddy 目录中找到 .jsonl 会话文件。")
        return 1
    print(f"[完成] 已导出最近会话到: {out.resolve()}")
    print("你可以在任意 AI 客户端（Trae CN / WorkBuddy / Codex 等）里直接 @该文件 继续干活。")
    return 0


def cmd_rollback(backup_id: Optional[str] = None, backup_root: Optional[Path] = None) -> int:
    b_root = backup_root or default_backup_root()
    records = list_backups(b_root)
    if not records:
        print("[提示] 当前没有任何历史备份。")
        return 0

    print("\n历史备份列表:")
    for idx, rec in enumerate(records, 1):
        print(f"  {idx}. {rec.backup_id}  ({rec.created_at}) -> {rec.source_dir}")

    chosen = None
    if backup_id:
        for rec in records:
            if rec.backup_id == backup_id:
                chosen = rec
                break
    elif sys.stdin is not None and sys.stdin.isatty():
        raw = input("\n请输入要回滚的编号（回车取消）: ").strip()
        if raw.isdigit() and 1 <= int(raw) <= len(records):
            chosen = records[int(raw) - 1]

    if not chosen:
        print("已取消回滚。")
        return 0

    restore_backup(chosen)
    print(f"[回滚成功] 已将 {chosen.source_dir} 恢复到备份 {chosen.backup_id} 的状态。")
    return 0


def interactive_menu() -> int:
    _print_header()
    while True:
        print("\n请选择操作：")
        print("  1. [WorkBuddy]  一键合并所有历史账号会话与记忆到当前号")
        print("  2. [WorkBuddy]  仅预览合并效果（Dry-Run，不修改任何文件）")
        print("  3. [Trae CN]    合并本地记忆 + 为当前项目安装「切号无缝交接规则」")
        print("  4. [讯飞 Loomy] 一键合并星火 Loomy 所有历史账号会话与记忆")
        print("  5. [跨软件]     导出最近一次 WorkBuddy 会话为 HANDOFF.md")
        print("  6. [安全回滚]   查看并恢复历史自动备份")
        print("  0. 退出")

        choice = input("\n请输入数字 (0-6): ").strip()
        if choice == "1":
            cmd_merge_workbuddy(dry_run=False)
        elif choice == "2":
            cmd_merge_workbuddy(dry_run=True)
        elif choice == "3":
            proj = input(f"请输入项目路径（直接回车默认当前目录 {Path.cwd()}）: ").strip() or None
            cmd_trae_handoff(project_dir=proj, dry_run=False)
        elif choice == "4":
            cmd_merge_loomy(dry_run=False)
        elif choice == "5":
            out = input("导出文件名（直接回车默认 HANDOFF.md）: ").strip() or "HANDOFF.md"
            cmd_export_handoff(output_file=out)
        elif choice == "6":
            cmd_rollback()
        elif choice == "0":
            print("再见！")
            return 0
        else:
            print("无效选项，请输入 0-6。")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="session-bridge",
        description="WorkBuddy & Trae CN 多账号会话合并与切号续接助手",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command")

    p_wb = sub.add_parser("merge-workbuddy", help="合并 WorkBuddy 所有历史账号会话到目标账号")
    p_wb.add_argument("--workbuddy-dir", help="手动指定 WorkBuddy 数据目录")
    p_wb.add_argument("--target-uid", help="目标账号 user_id（默认自动选最近活跃账号）")
    p_wb.add_argument("--dry-run", action="store_true", help="仅预览，不修改文件")
    p_wb.add_argument("--backup-dir", help="自定义备份存放目录")
    p_wb.add_argument("--force", action="store_true", help="忽略运行中进程警告")

    p_trae = sub.add_parser("trae-handoff", help="合并 Trae CN 本地记忆并安装项目无缝交接规则")
    p_trae.add_argument("--project-dir", help="项目目录（默认当前目录）")
    p_trae.add_argument("--trae-dir", help="手动指定 Trae CN 目录")
    p_trae.add_argument("--dry-run", action="store_true", help="仅预览，不修改文件")
    p_trae.add_argument("--backup-dir", help="自定义备份存放目录")

    p_lm = sub.add_parser("merge-loomy", help="合并讯飞 Loomy（星火）所有历史账号会话到当前账号")
    p_lm.add_argument("--loomy-dir", help="手动指定 Loomy 数据目录")
    p_lm.add_argument("--target-uid", help="目标账号 userid（默认自动从 auth-session.json 读取）")
    p_lm.add_argument("--dry-run", action="store_true", help="仅预览，不修改文件")
    p_lm.add_argument("--backup-dir", help="自定义备份存放目录")
    p_lm.add_argument("--force", action="store_true", help="忽略运行中进程警告")

    p_exp = sub.add_parser("export-handoff", help="导出最近一次 WorkBuddy 会话为 HANDOFF.md")
    p_exp.add_argument("--workbuddy-dir", help="手动指定 WorkBuddy 数据目录")
    p_exp.add_argument("--output", default="HANDOFF.md", help="输出 Markdown 路径")
    p_exp.add_argument("--max-turns", type=int, default=20, help="最多导出最近多少条消息")

    p_rb = sub.add_parser("rollback", help="查看或恢复历史备份")
    p_rb.add_argument("--backup-id", help="指定要恢复的备份 ID")
    p_rb.add_argument("--backup-dir", help="自定义备份存放目录")

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.command:
        return interactive_menu()

    if args.command == "merge-workbuddy":
        return cmd_merge_workbuddy(
            custom_dir=args.workbuddy_dir,
            target_uid=args.target_uid,
            dry_run=args.dry_run,
            backup_root=Path(args.backup_dir) if args.backup_dir else None,
            force=args.force,
        )
    if args.command == "trae-handoff":
        return cmd_trae_handoff(
            project_dir=args.project_dir,
            custom_trae_dir=args.trae_dir,
            dry_run=args.dry_run,
            backup_root=Path(args.backup_dir) if args.backup_dir else None,
        )
    if args.command == "merge-loomy":
        return cmd_merge_loomy(
            custom_dir=args.loomy_dir,
            target_uid=args.target_uid,
            dry_run=args.dry_run,
            backup_root=Path(args.backup_dir) if args.backup_dir else None,
            force=args.force,
        )
    if args.command == "export-handoff":
        return cmd_export_handoff(
            custom_dir=args.workbuddy_dir,
            output_file=args.output,
            max_turns=args.max_turns,
        )
    if args.command == "rollback":
        return cmd_rollback(
            backup_id=args.backup_id,
            backup_root=Path(args.backup_dir) if args.backup_dir else None,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
