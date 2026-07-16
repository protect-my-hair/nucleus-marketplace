#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SessionStart 注入：把 using-nucleus 入口纪律正文注入会话上下文。

适配 Claude Code 插件 hook（hooks/hooks.json）。脚本相对自身定位插件根，
读取 skills/using-nucleus/SKILL.md 正文（剥离 frontmatter），包进强制前置块，
按 SessionStart hook 协议输出 hookSpecificOutput.additionalContext。

依赖：执行环境的 PATH 中需有 python3（与 Nucleus 其余 runtime 脚本一致）。
读取失败时输出一段降级提示，要求 agent 主动用 Skill 工具加载 using-nucleus，
不静默放过入口纪律。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def _force_utf8() -> None:
    # Windows 默认代码页非 UTF-8 时，中文正文经 stdin/stdout 会抛 UnicodeError。
    if not sys.platform.startswith("win"):
        return
    for name in ("stdin", "stdout", "stderr"):
        stream = getattr(sys, name, None)
        if stream is None:
            continue
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _plugin_root() -> Path:
    # hooks/session-start.py 与 skills/ 同在插件根之下。
    return Path(__file__).resolve().parents[1]


def _strip_frontmatter(text: str) -> str:
    # 剥离 SKILL.md 顶部的 YAML frontmatter（机器元数据，对会话注入是噪声）。
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            newline = text.find("\n", end + 1)
            if newline != -1:
                return text[newline + 1 :].lstrip("\n")
    return text


def _read_skill_body() -> tuple[str, bool]:
    skill_path = _plugin_root() / "skills" / "using-nucleus" / "SKILL.md"
    try:
        return _strip_frontmatter(skill_path.read_text(encoding="utf-8")), True
    except Exception:
        return "", False


def _build_context() -> str:
    body, ok = _read_skill_body()
    if ok:
        inner = (
            "Nucleus 已注入入口纪律。任何 Nucleus V2 任务（需求、设计、特性、"
            "缺陷、测试、交付、setup 或 PMS 协作）开始前，必须先按下面的 using-nucleus "
            "正文完成入口识别，再加载最具体的 Nucleus Skill 正文并执行其门禁。\n\n"
            "--- using-nucleus ---\n"
            f"{body}"
        )
    else:
        inner = (
            "Nucleus 入口纪律未能读取 using-nucleus 正文。开始任何 Nucleus V2 任务前，"
            "必须先用 Skill 工具加载 nucleus:using-nucleus 并读取其正文，再加载最具体的 "
            "Nucleus Skill；在完成入口识别前不得提问、写文件或运行 workflow runtime。"
        )
    return f"<NUCLEUS-ENTRY-DISCIPLINE>\n{inner}\n</NUCLEUS-ENTRY-DISCIPLINE>"


def main() -> int:
    _force_utf8()
    # 读取并忽略 stdin 上的 hook payload；本注入不依赖其内容。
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
