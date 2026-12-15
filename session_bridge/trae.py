"""Trae CN 本地记忆合并与项目级无感交接规则生成器。"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import List


@dataclass
class TraeScanResult:
    root_dirs: List[Path] = field(default_factory=list)
    memory_files: List[Path] = field(default_factory=list)
    vscdb_files: List[Path] = field(default_factory=list)


@dataclass
class TraeMemoryMergeReport:
    output_file: Path
    source_files_count: int
    lines_written: int
    dry_run: bool


HANDOFF_RULE_CONTENT = """# 多账号无缝交接规则 (SessionBridge)

为确保切换 Trae CN / WorkBuddy 账号后能无缝接着干活，请严格遵守以下规则：

1. **新会话启动时**：如果项目根目录存在 `.ai-handoff.md`，请先自动阅读它，了解当前任务目标、已修改文件和下一步计划。
2. **存档指令**：当用户输入「存档」「交接」「换号」或完成一个阶段性里程碑时，请主动更新项目根目录的 `.ai-handoff.md`，按以下结构覆写：
   - 当前目标
   - 已完成改动（列出具体文件路径）
   - 当前卡点 / 注意事项
   - 下一步待办清单
3. **精简准确**：`.ai-handoff.md` 保持精炼，只写对继续开发有用的事实，不要粘贴大段无关日志。
"""

HANDOFF_TEMPLATE_CONTENT = """# 项目工作交接单 (.ai-handoff.md)

> 切号前对 AI 说一句「存档」，切号后在新会话直接说「读取 .ai-handoff.md 继续」。

## 当前目标
- （待填写）

## 已完成改动
- （暂无）

## 当前卡点 / 注意事项
- （暂无）

## 下一步待办
- [ ] （待填写）
"""


def scan_trae(root_dirs: List[Path]) -> TraeScanResult:
    """扫描 Trae CN 配置与记忆目录。"""
    result = TraeScanResult(root_dirs=root_dirs)
    for root in root_dirs:
        if not root.exists():
            continue
        mem_dir = root / "memory"
        if mem_dir.is_dir():
            for f in sorted(mem_dir.rglob("*.md")):
                if f.name != "merged_memory.md":
                    result.memory_files.append(f)
        for db in root.rglob("state.vscdb"):
            if db.is_file():
                result.vscdb_files.append(db)
    return result


def merge_trae_memories(root_dirs: List[Path], dry_run: bool = False) -> TraeMemoryMergeReport | None:
    """将 Trae CN 本地所有记忆 Markdown 文件去重合并为统一记忆档案。"""
    scan = scan_trae(root_dirs)
    if not scan.memory_files:
        return None

    target_dir = scan.memory_files[0].parent
    output_file = target_dir / "merged_memory.md"

    seen_lines = set()
    merged_lines: List[str] = ["# Trae CN 合并记忆档案 (SessionBridge)", ""]
    for f in scan.memory_files:
        merged_lines.append(f"## 来源：{f.name}")
        for raw_line in f.read_text(encoding="utf-8", errors="ignore").splitlines():
            stripped = raw_line.strip()
            if not stripped:
                continue
            if stripped not in seen_lines:
                seen_lines.add(stripped)
                merged_lines.append(raw_line)
        merged_lines.append("")

    if not dry_run:
        output_file.write_text("\n".join(merged_lines), encoding="utf-8")

    return TraeMemoryMergeReport(
        output_file=output_file,
        source_files_count=len(scan.memory_files),
        lines_written=len(merged_lines),
        dry_run=dry_run,
    )


def install_project_handoff_rules(project_dir: Path) -> List[Path]:
    """在指定项目目录安装 Trae CN / WorkBuddy 通用的无缝交接规则与模板。"""
    project_dir = project_dir.expanduser().resolve()
    created: List[Path] = []

    rule_file = project_dir / ".trae" / "rules" / "session_handoff.md"
    rule_file.parent.mkdir(parents=True, exist_ok=True)
    rule_file.write_text(HANDOFF_RULE_CONTENT, encoding="utf-8")
    created.append(rule_file)

    handoff_file = project_dir / ".ai-handoff.md"
    if not handoff_file.exists():
        handoff_file.write_text(HANDOFF_TEMPLATE_CONTENT, encoding="utf-8")
        created.append(handoff_file)

    return created
