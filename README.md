# SessionBridge（切号续命助手）

> **A 账号没额度了 → 切到 B 账号 → 一键运行 → 接着干 A 账号的活。**
>
> 纯本地 Python 3 标准库实现（零第三方依赖），不走反代、零封号风险，内置进程检测、自动备份与一键回滚。

---

## 核心功能

1. **WorkBuddy 一键多账号会话合并**
   * 自动探测本机 WorkBuddy 数据目录（支持 Windows / macOS / Linux）。
   * 自动扫描 SQLite 数据库中所有历史 `user_id` 记录及 UID 隔离目录（会话 `.jsonl`、记忆、`mcp.json`）。
   * 采用**只增不覆盖 + 冲突跳过**策略，将所有旧账号的会话与记忆安全合并到当前活跃账号下。
   * 支持 **Dry-Run 预览模式**，先看效果再动手。
2. **Trae CN 记忆合并 + 项目级无感交接规则**
   * 自动去重合并 `~/.trae-cn/memory/` 下的本地 AI 记忆文件。
   * 一键在项目目录安装 `.trae/rules/session_handoff.md` 和 `.ai-handoff.md`：切号前说一句「存档」，切到新号后说「读取 `.ai-handoff.md` 继续」，100% 免疫客户端加密或云端隔离限制。
3. **讯飞 Loomy（星火桌面 AI 助理）一键合并**
   * 自动探测 `C:\Users\Public\Loomy\<UserHash>\userData` 及 `%APPDATA%\Loomy` 等目录。
   * 自动读取 `auth-session.json` 识别当前登录账号 `userid` / 手机号，并将所有历史账号的会话与记忆合并到当前账号。
4. **跨软件交接导出 (`HANDOFF.md`)**
   * 一键把最近一次 WorkBuddy 的 `.jsonl` 会话导出为干净的 Markdown 交接文档，可在 Trae CN / Codex / 其他客户端直接 `@HANDOFF.md` 接力。
4. **安全护栏（防翻车）**
   * 执行前自动检测客户端进程是否仍在运行。
   * 每次修改前自动完整备份到 `~/.session-bridge/backups/`，随时可在菜单里**一键回滚**。

---

## 快速使用（零门槛）

### Windows 用户
1. 先彻底退出 WorkBuddy / Trae CN（记得右键右下角托盘也退出）。
2. 直接双击 **`一键运行.bat`**，按中文菜单输入数字即可。

### macOS / Linux 用户
```bash
./run.sh
```

---

## 命令行用法（适合脚本/自动化）

```bash
# 1. 预览 WorkBuddy 合并效果（不改任何文件）
python3 -m session_bridge merge-workbuddy --dry-run

# 2. 执行 WorkBuddy 合并（自动备份 + 自动选最近活跃账号）
python3 -m session_bridge merge-workbuddy

# 3. 合并讯飞 Loomy（星火）所有历史账号会话
python3 -m session_bridge merge-loomy

# 4. 为指定项目安装 Trae CN 无缝交接规则 + 合并本地记忆
python3 -m session_bridge trae-handoff --project-dir /path/to/your/project

# 4. 导出最近一次 WorkBuddy 会话为 HANDOFF.md
python3 -m session_bridge export-handoff --output HANDOFF.md

# 5. 查看或一键回滚历史备份
python3 -m session_bridge rollback
```

---

## 运行测试

```bash
python3 -m unittest discover -s tests -v
```
