#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Codex 项目级 SessionStart hook 模板：注入 Nucleus 入口纪律。

由 host-tool-setup 的 Codex 入口 hook 引导（references/codex-entry-hook.md）在
host-tool-plan-review.subagentPreReview 确认材料可提交人工审查、用户确认后，
复制到目标仓库 `.codex/hooks/session-start.py`。

自包含设计：读取目标仓库内固定路径 `.codex/nucleus/using-nucleus.md`（由引导从插件的
using-nucleus/SKILL.md 正文快照而来），不依赖 Codex 插件安装位置——项目级 hook 看不到插件根。

输出 Codex hook 协议：
  stdout JSON → {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "..."}}

读取失败时输出降级提示，要求 agent 主动加载 using-nucleus，不静默放过入口纪律。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def _force_utf8() -> None:
    if not sys.platform.startswith("win"):
        return
    for name in ("stdin", "stdout", "stderr"):
        stream = getattr(sys, name, None)
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _repo_root() -> Path:
    # .codex/hooks/session-start.py → 仓库根是 parents[2]。
    return Path(__file__).resolve().parents[2]


def _strip_frontmatter(text: str) -> str:
    # 剥离快照顶部的 YAML frontmatter（机器元数据，对会话注入是噪声）。
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            newline = text.find("\n", end + 1)
            if newline != -1:
                return text[newline + 1 :].lstrip("\n")
    return text


def _read_snapshot() -> tuple[str, bool]:
    snapshot = _repo_root() / ".codex" / "Nucleus" / "using-nucleus.md"
    try:
        return _strip_frontmatter(snapshot.read_text(encoding="utf-8")), True
    except Exception:
        return "", False


def _build_context() -> str:
    body, ok = _read_snapshot()
    if ok:
        inner = (
            "Nucleus 已注入入口纪律。任何 Nucleus V2 任务（需求、设计、特性、缺陷、测试、"
            "交付、setup 或 PMS 协作）开始前，必须先按下面的 using-nucleus 正文完成入口识别，"
            "再加载最具体的 Nucleus Skill 正文并执行其门禁。\n\n"
            "--- using-nucleus（项目快照）---\n"
            f"{body}"
        )
    else:
        inner = (
            "Nucleus 入口纪律快照缺失（.codex/nucleus/using-nucleus.md）。开始任何 Nucleus "
            "V2 任务前，必须先加载 nucleus:using-nucleus Skill 并读取其正文，再加载最具体的 "
            "Nucleus Skill；完成入口识别前不得提问、写文件或运行 workflow runtime。"
        )
    return f"<NUCLEUS-ENTRY-DISCIPLINE>\n{inner}\n</NUCLEUS-ENTRY-DISCIPLINE>"


def main() -> int:
    _force_utf8()
    try:
        sys.stdin.read()
    except Exception:
        pass
    payload = {
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": _build_context(),
        }
    }
    sys.stdout.write(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
