"""SessionBridge 图形化桌面界面 (基于 Python 内置 Tkinter，零第三方依赖)。"""

from __future__ import annotations

import contextlib
import io
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk
from typing import Callable

from . import __version__
from .cli import (
    cmd_export_handoff,
    cmd_merge_loomy,
    cmd_merge_workbuddy,
    cmd_trae_handoff,
)
from .creditdaddy import CreditDaddyAccount, scan_creditdaddy
from .paths import default_backup_root
from .safety import list_backups, restore_backup
from .switcher import switch_and_merge_account
from .updater import check_for_updates, download_and_apply_windows_update


class _TextRedirector(io.TextIOBase):
    def __init__(self, write_cb: Callable[[str], None]) -> None:
        self._write_cb = write_cb

    def write(self, s: str) -> int:
        if s:
            self._write_cb(s)
        return len(s)


class SessionBridgeApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"SessionBridge v{__version__} — 切号续命助手")
        self.geometry("760x580")
        self.minsize(680, 520)

        self.dry_run_var = tk.BooleanVar(value=False)
        self.wb_dir_var = tk.StringVar(value="")
        self.loomy_dir_var = tk.StringVar(value="")
        self.cd_dir_var = tk.StringVar(value="")
        self.project_dir_var = tk.StringVar(value=str(Path.cwd()))
        self._cd_accounts: list[CreditDaddyAccount] = []
        self._busy = False

        self._build_ui()

    def _build_ui(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("vista" if self.tk.call("tk", "windowingsystem") == "win32" else "clam")
        except Exception:
            pass

        # 顶部标题栏
        header = ttk.Frame(self, padding=(14, 12, 14, 6))
        header.pack(fill=tk.X)
        title_row = ttk.Frame(header)
        title_row.pack(fill=tk.X)
        ttk.Label(
            title_row,
            text=f"SessionBridge v{__version__} — 多账号切号续命助手",
            font=("Microsoft YaHei UI", 14, "bold"),
        ).pack(side=tk.LEFT)
        ttk.Button(
            title_row,
            text="检查更新 / 一键升级",
            command=self._on_check_update,
        ).pack(side=tk.RIGHT)
        ttk.Label(
            header,
            text="A 号没额度 → 切到 B 号 → 退出客户端 → 点下面一键合并，接着干 A 号的活（纯本地 · 自动备份 · 随时回滚）",
            foreground="#555555",
        ).pack(anchor=tk.W, pady=(2, 0))

        # 全局选项
        opt_frame = ttk.Frame(self, padding=(14, 4))
        opt_frame.pack(fill=tk.X)
        ttk.Checkbutton(
            opt_frame,
            text="仅预览模式（Dry-Run，只扫描不修改任何文件，首次推荐勾选）",
            variable=self.dry_run_var,
        ).pack(side=tk.LEFT)

        # 主操作区
        notebook = ttk.Notebook(self, padding=(12, 6))
        notebook.pack(fill=tk.X, padx=12)

        # Tab 1: WorkBuddy
        tab_wb = ttk.Frame(notebook, padding=12)
        notebook.add(tab_wb, text="  WorkBuddy (腾讯)  ")
        self._build_dir_row(tab_wb, "自定义数据目录（留空自动探测）：", self.wb_dir_var)
        btn_wb_row = ttk.Frame(tab_wb)
        btn_wb_row.pack(fill=tk.X, pady=(10, 0))
        ttk.Button(
            btn_wb_row,
            text="一键合并 WorkBuddy 所有账号会话与记忆",
            command=self._on_merge_workbuddy,
        ).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(
            btn_wb_row,
            text="导出最近会话为 HANDOFF.md",
            command=self._on_export_handoff,
        ).pack(side=tk.LEFT)

        # Tab 2: 讯飞 Loomy
        tab_lm = ttk.Frame(notebook, padding=12)
        notebook.add(tab_lm, text="  讯飞 Loomy (星火)  ")
        self._build_dir_row(tab_lm, "自定义数据目录（留空自动探测）：", self.loomy_dir_var)
        btn_lm_row = ttk.Frame(tab_lm)
        btn_lm_row.pack(fill=tk.X, pady=(10, 0))
        ttk.Button(
            btn_lm_row,
            text="一键合并讯飞 Loomy 所有账号会话与记忆",
            command=self._on_merge_loomy,
        ).pack(side=tk.LEFT)

        # Tab 3: Trae CN
        tab_tr = ttk.Frame(notebook, padding=12)
        notebook.add(tab_tr, text="  Trae CN (字节)  ")
        self._build_dir_row(tab_tr, "目标项目目录：", self.project_dir_var)
        btn_tr_row = ttk.Frame(tab_tr)
        btn_tr_row.pack(fill=tk.X, pady=(10, 0))
        ttk.Button(
            btn_tr_row,
            text="合并本地记忆 + 安装项目「切号无缝交接规则」",
            command=self._on_trae_handoff,
        ).pack(side=tk.LEFT)

        # Tab 4: 一键切号 + 合并（联动 CreditDaddy）
        tab_cd = ttk.Frame(notebook, padding=12)
        notebook.add(tab_cd, text="  一键切号 (CreditDaddy)  ")
        self._build_dir_row(tab_cd, "CreditDaddy 目录（留空自动探测）：", self.cd_dir_var)
        btn_cd_row = ttk.Frame(tab_cd)
        btn_cd_row.pack(fill=tk.X, pady=(8, 6))
        ttk.Button(
            btn_cd_row,
            text="1. 扫描本地已保存账号",
            command=self._on_scan_creditdaddy,
        ).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(
            btn_cd_row,
            text="2. 切换到选中账号 + 自动合并会话",
            command=self._on_switch_selected_account,
        ).pack(side=tk.LEFT)
        self.cd_listbox = tk.Listbox(tab_cd, height=5, font=("Consolas", 9))
        self.cd_listbox.pack(fill=tk.X)

        # Tab 5: 备份与回滚
        tab_rb = ttk.Frame(notebook, padding=12)
        notebook.add(tab_rb, text="  安全备份与回滚  ")
        ttk.Label(
            tab_rb,
            text=f"备份存放目录：{default_backup_root()}",
            foreground="#555555",
        ).pack(anchor=tk.W, pady=(0, 8))
        ttk.Button(
            tab_rb,
            text="打开备份列表并一键回滚",
            command=self._on_open_rollback_dialog,
        ).pack(anchor=tk.W)

        # 日志区域
        log_header = ttk.Frame(self, padding=(14, 8, 14, 2))
        log_header.pack(fill=tk.X)
        ttk.Label(log_header, text="执行日志", font=("Microsoft YaHei UI", 10, "bold")).pack(side=tk.LEFT)
        ttk.Button(log_header, text="清空日志", command=self._clear_log).pack(side=tk.RIGHT)

        self.log_box = scrolledtext.ScrolledText(
            self,
            wrap=tk.WORD,
            font=("Consolas", 10),
            state=tk.DISABLED,
            height=14,
        )
        self.log_box.pack(fill=tk.BOTH, expand=True, padx=14, pady=(0, 12))
        self._append_log("就绪。请先彻底退出对应的 AI 客户端（含托盘图标），再点击上方按钮操作。\n")

    def _build_dir_row(self, parent: ttk.Frame, label_text: str, var: tk.StringVar) -> None:
        row = ttk.Frame(parent)
        row.pack(fill=tk.X)
        ttk.Label(row, text=label_text).pack(side=tk.LEFT)
        ttk.Entry(row, textvariable=var).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6)
        ttk.Button(
            row,
            text="浏览...",
            command=lambda: self._pick_dir(var),
        ).pack(side=tk.LEFT)

    def _pick_dir(self, var: tk.StringVar) -> None:
        chosen = filedialog.askdirectory()
        if chosen:
            var.set(chosen)

    def _append_log(self, text: str) -> None:
        def _do() -> None:
            self.log_box.configure(state=tk.NORMAL)
            self.log_box.insert(tk.END, text)
            self.log_box.see(tk.END)
            self.log_box.configure(state=tk.DISABLED)

        self.after(0, _do)

    def _clear_log(self) -> None:
        self.log_box.configure(state=tk.NORMAL)
        self.log_box.delete("1.0", tk.END)
        self.log_box.configure(state=tk.DISABLED)

    def _run_bg(self, title: str, fn: Callable[[], int]) -> None:
        if self._busy:
            messagebox.showinfo("提示", "当前有任务正在执行，请稍候...")
            return
        self._busy = True
        self._append_log(f"\n{'=' * 48}\n>>> 开始：{title}\n")

        def _worker() -> None:
            redirector = _TextRedirector(self._append_log)
            try:
                with contextlib.redirect_stdout(redirector), contextlib.redirect_stderr(redirector):
                    rc = fn()
                self._append_log(f"\n>>> 结束（返回码: {rc}）\n")
            except Exception as exc:
                self._append_log(f"\n[错误] {exc}\n")
            finally:
                self._busy = False

        threading.Thread(target=_worker, daemon=True).start()

    def _on_merge_workbuddy(self) -> None:
        custom = self.wb_dir_var.get().strip() or None
        dry = self.dry_run_var.get()
        self._run_bg(
            "WorkBuddy 会话合并" + (" (预览)" if dry else ""),
            lambda: cmd_merge_workbuddy(custom_dir=custom, dry_run=dry, force=True),
        )

    def _on_merge_loomy(self) -> None:
        custom = self.loomy_dir_var.get().strip() or None
        dry = self.dry_run_var.get()
        self._run_bg(
            "讯飞 Loomy 会话合并" + (" (预览)" if dry else ""),
            lambda: cmd_merge_loomy(custom_dir=custom, dry_run=dry, force=True),
        )

    def _on_trae_handoff(self) -> None:
        proj = self.project_dir_var.get().strip() or None
        dry = self.dry_run_var.get()
        self._run_bg(
            "Trae CN 记忆合并与项目交接规则安装" + (" (预览)" if dry else ""),
            lambda: cmd_trae_handoff(project_dir=proj, dry_run=dry),
        )

    def _on_export_handoff(self) -> None:
        save_path = filedialog.asksaveasfilename(
            title="保存 HANDOFF.md",
            defaultextension=".md",
            initialfile="HANDOFF.md",
            filetypes=[("Markdown", "*.md"), ("All Files", "*.*")],
        )
        if not save_path:
            return
        custom = self.wb_dir_var.get().strip() or None
        self._run_bg(
            "导出最近会话为 HANDOFF.md",
            lambda: cmd_export_handoff(custom_dir=custom, output_file=save_path),
        )

    def _on_open_rollback_dialog(self) -> None:
        records = list_backups(default_backup_root())
        if not records:
            messagebox.showinfo("安全回滚", "当前还没有任何历史备份记录。")
            return

        win = tk.Toplevel(self)
        win.title("选择要回滚的备份")
        win.geometry("560x320")
        win.transient(self)
        win.grab_set()

        ttk.Label(win, text="双击或选中后点击「立即回滚」：", padding=(10, 8)).pack(anchor=tk.W)
        lb = tk.Listbox(win, font=("Consolas", 10))
        lb.pack(fill=tk.BOTH, expand=True, padx=10, pady=4)
        for rec in records:
            lb.insert(tk.END, f"{rec.backup_id}  ({rec.created_at}) -> {rec.source_dir}")

        def _do_restore() -> None:
            sel = lb.curselection()
            if not sel:
                messagebox.showwarning("提示", "请先选中一条备份记录。", parent=win)
                return
            chosen = records[sel[0]]
            if not messagebox.askyesno(
                "确认回滚",
                f"确定将 {chosen.source_dir}\n恢复到备份 {chosen.backup_id} 吗？",
                parent=win,
            ):
                return
            try:
                restore_backup(chosen)
                self._append_log(f"\n[回滚成功] 已将 {chosen.source_dir} 恢复到 {chosen.backup_id}\n")
                messagebox.showinfo("成功", "回滚完成！", parent=win)
                win.destroy()
            except Exception as exc:
                messagebox.showerror("回滚失败", str(exc), parent=win)

        ttk.Button(win, text="立即回滚选中备份", command=_do_restore).pack(pady=10)

    def _on_scan_creditdaddy(self) -> None:
        custom = self.cd_dir_var.get().strip() or None

        def _task() -> int:
            res = scan_creditdaddy(custom)
            print(res.message)
            self._cd_accounts = list(res.accounts)

            def _refresh_list() -> None:
                self.cd_listbox.delete(0, tk.END)
                for idx, acc in enumerate(self._cd_accounts, 1):
                    self.cd_listbox.insert(
                        tk.END, f"{idx}. [{acc.provider}] {acc.label}  (UID: {acc.account_id})"
                    )

            self.after(0, _refresh_list)
            if res.accounts:
                print("\n已扫描到的账号列表（在上方列表中点选后，点「切换到选中账号 + 自动合并会话」）：")
                for idx, acc in enumerate(res.accounts, 1):
                    print(f"  {idx}. [{acc.provider}] {acc.label}  (UID: {acc.account_id})")
            return 0

        self._run_bg("扫描 CreditDaddy 本地账号", _task)

    def _on_switch_selected_account(self) -> None:
        sel = self.cd_listbox.curselection()
        if not sel or sel[0] >= len(self._cd_accounts):
            messagebox.showwarning("提示", "请先点击「1. 扫描本地已保存账号」，并在列表中选中要切换的账号。")
            return
        account = self._cd_accounts[sel[0]]
        dry = self.dry_run_var.get()
        wb_dir = self.wb_dir_var.get().strip() or None
        lm_dir = self.loomy_dir_var.get().strip() or None
        self._run_bg(
            f"切号并合并: [{account.provider}] {account.label}" + (" (预览)" if dry else ""),
            lambda: switch_and_merge_account(
                account,
                dry_run=dry,
                custom_wb_dir=wb_dir,
                custom_loomy_dir=lm_dir,
            ),
        )

    def _on_check_update(self) -> None:
        def _worker() -> None:
            self._append_log("\n>>> 正在检查 GitHub 最新版本...\n")
            try:
                info = check_for_updates()
            except Exception as exc:
                self._append_log(f"[更新检查失败] {exc}\n")
                self.after(0, lambda: messagebox.showerror("检查更新失败", f"无法连接 GitHub：\n{exc}"))
                return

            if not info.has_update:
                self._append_log(f"[已是最新] 当前版本 v{info.current_version}（最新 v{info.latest_version}）\n")
                self.after(0, lambda: messagebox.showinfo("检查更新", f"当前已是最新版本 v{info.current_version}！"))
                return

            self._append_log(f"[发现新版本] v{info.current_version} -> v{info.latest_version}\n")

            def _ask_and_upgrade() -> None:
                msg = f"发现新版本 v{info.latest_version}（当前 v{info.current_version}）！\n是否立即下载并自动更新重启？"
                if not messagebox.askyesno("发现新版本", msg):
                    return
                if not getattr(sys, "frozen", False) or not info.exe_download_url:
                    webbrowser.open(info.release_url)
                    return

                def _do_download() -> None:
                    self._append_log(f">>> 正在下载新版 SessionBridge.exe ({info.latest_version})...\n")
                    try:
                        download_and_apply_windows_update(info.exe_download_url)
                        self._append_log("[下载完成] 正在退出并自动替换重启...\n")
                        self.after(300, self.destroy)
                    except Exception as exc:
                        self._append_log(f"[升级失败] {exc}\n")
                        self.after(0, lambda: messagebox.showerror("升级失败", str(exc)))

                threading.Thread(target=_do_download, daemon=True).start()

            self.after(0, _ask_and_upgrade)

        threading.Thread(target=_worker, daemon=True).start()


def launch_gui() -> int:
    app = SessionBridgeApp()
    app.mainloop()
    return 0
