#!/usr/bin/env python3
"""Knowledge Index / llm-wiki approved-write verify runtime for packaged Nucleus Skills."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any


SKILLS_ROOT = Path(__file__).resolve().parents[2]
SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILLS_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILLS_ROOT))

from _shared.nucleus_runtime import context as context_helpers, result, schemas  # noqa: E402
from _shared.nucleus_runtime.blockers import RunnerError, make_blocker  # noqa: E402


EVIDENCE_SCHEMA = SKILL_ROOT / "assets" / "Nucleus-code-facts-evidence.schema.json"
CANDIDATE_SCHEMA = SKILL_ROOT / "assets" / "Nucleus-knowledge-index-candidate.schema.json"
VERIFY_REPORT_SCHEMA = SKILL_ROOT / "assets" / "Nucleus-knowledge-verify-report.schema.json"

LEGACY_PREFIXES = (".autocode/", ".claude/notepads/", "docs/bugfix/")
ALLOWED_FEATURE_SOURCES = {"human-reviewed", "tool-generated", "candidate"}
ALLOWED_TOOL_SOURCES = {"gitnexus", "serena", "yog", "static-analyzer"}
TEST_ATTRIBUTION_PREFIXES = ("nucleus.featurePath:", "featurePath:", "@featurePath")
FRONTMATTER_BLOCKED_TOKENS = ("&", "*", "!", "---", "[", "]", "{", "}")


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def blocker(code: str, message: str, evidence: list[str], owner_role: str = "developer") -> dict[str, Any]:
    return make_blocker(
        code=code,
        message=message,
        impact="Knowledge Index verify 证据不可信，workflow 必须阻塞；若进入人工 review，必须先完成 subagentPreReview 并确认材料可提交人工审查。",
        evidence=evidence,
        recovery="修复 feature frontmatter、路径、测试归属、code-facts 工具证据或 plannedWrites 后重新运行。",
        owner_role=owner_role,
    )


def stdout_blocked_payload(code: str, message: str, evidence: list[str]) -> int:
    payload = {
        "schemaVersion": "nucleus.blocked.v1",
        "status": "FAILED_BLOCKED",
        "errorPolicy": "ALERT_AND_BLOCK",
        "blockers": [blocker(code, message, evidence)],
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2


def safe_repo_root(value: str) -> Path:
    repo_root = Path(value).expanduser().resolve()
    if not repo_root.is_dir():
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"repo root 不存在或不是目录: {value}")
    if not (repo_root / "AGENTS.md").is_file():
        raise RunnerError("SCHEMA_VALIDATION_FAILED", f"repo root 缺少 AGENTS.md: {repo_root}")
    return repo_root


def canonical_relative(path_value: str) -> str:
    relative = PurePosixPath(path_value.removeprefix("./"))
    if relative.is_absolute() or ".." in relative.parts:
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"路径必须是安全相对路径: {path_value}")
    text = PurePosixPath(*relative.parts).as_posix()
    if any(text == prefix.rstrip("/") or text.startswith(prefix) for prefix in LEGACY_PREFIXES):
        raise RunnerError("LEGACY_PATH_RISK", f"路径命中 legacy risk path: {text}")
    return text


def repo_relative(repo_root: Path, path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"路径不在 repo root 内: {path}") from None


def resolve_input_path(repo_root: Path, path_value: str) -> tuple[str, Path]:
    text = canonical_relative(path_value)
    path = repo_root.joinpath(*PurePosixPath(text).parts)
    if not path.resolve().is_relative_to(repo_root.resolve()):
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"路径解析后越界 repo root: {text}")
    return text, path


def resolve_cli_path(repo_root: Path, value: str) -> tuple[str, Path]:
    path = Path(value)
    if path.is_absolute():
        return repo_relative(repo_root, path), path
    return resolve_input_path(repo_root, value)


def ensure_run_write_boundaries(repo_root: Path, workflow_run_id: str) -> None:
    checks = [
        (repo_root / ".nucleus", ".nucleus"),
        (repo_root / ".nucleus" / "runs", ".nucleus/runs"),
        (repo_root / ".nucleus" / "runs" / workflow_run_id, f".nucleus/runs/{workflow_run_id}"),
        (repo_root / ".nucleus" / "runs" / workflow_run_id / "knowledge", f".nucleus/runs/{workflow_run_id}/knowledge"),
    ]
    for path, label in checks:
        if path.is_symlink():
            raise RunnerError("RUNNER_WRITE_BOUNDARY_VIOLATION", f"{label} 不能是 symlink")


def knowledge_write_path(repo_root: Path, workflow_run_id: str, filename: str) -> tuple[str, Path]:
    rel = f".nucleus/runs/{workflow_run_id}/knowledge/{filename}"
    path = repo_root.joinpath(*PurePosixPath(rel).parts)
    if not path.resolve().is_relative_to(repo_root.resolve()):
        raise RunnerError("RUNNER_WRITE_BOUNDARY_VIOLATION", f"输出路径越界: {rel}")
    return rel, path


def result_path(repo_root: Path, workflow_run_id: str) -> tuple[str, Path]:
    rel = f".nucleus/runs/{workflow_run_id}/result.json"
    path = repo_root.joinpath(*PurePosixPath(rel).parts)
    if not path.resolve().is_relative_to(repo_root.resolve()):
        raise RunnerError("RUNNER_WRITE_BOUNDARY_VIOLATION", f"result 路径越界: {rel}")
    return rel, path


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_scalar(value: str) -> Any:
    text = value.strip()
    if not text:
        return ""
    if text in {"true", "false"}:
        return text == "true"
    if (text.startswith('"') and text.endswith('"')) or (text.startswith("'") and text.endswith("'")):
        return text[1:-1]
    if any(token in text for token in FRONTMATTER_BLOCKED_TOKENS):
        raise RunnerError("SCHEMA_VALIDATION_FAILED", f"frontmatter 使用了不支持的 YAML 子集: {text}")
    return text


def parse_frontmatter(text: str, label: str) -> dict[str, Any]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise RunnerError("SCHEMA_VALIDATION_FAILED", f"{label} 缺少 frontmatter")
    end = None
    for index, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            end = index
            break
    if end is None:
        raise RunnerError("SCHEMA_VALIDATION_FAILED", f"{label} frontmatter 未闭合")

    root: dict[str, Any] = {}
    stack: list[tuple[int, dict[str, Any], str | None]] = [(-1, root, None)]
    for raw in lines[1:end]:
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if raw.startswith("\t"):
            raise RunnerError("SCHEMA_VALIDATION_FAILED", f"{label} frontmatter 不允许 tab 缩进")
        indent = len(raw) - len(raw.lstrip(" "))
        stripped = raw.strip()
        while stack and indent <= stack[-1][0]:
            stack.pop()
        if not stack:
            raise RunnerError("SCHEMA_VALIDATION_FAILED", f"{label} frontmatter 缩进非法")
        parent = stack[-1][1]
        if stripped.startswith("- "):
            key = stack[-1][2]
            if not key:
                raise RunnerError("SCHEMA_VALIDATION_FAILED", f"{label} list item 缺少父 key")
            current = parent.get(key)
            if not isinstance(current, list):
                raise RunnerError("SCHEMA_VALIDATION_FAILED", f"{label} list 父 key 类型非法: {key}")
            current.append(parse_scalar(stripped[2:]))
            continue
        if ":" not in stripped:
            raise RunnerError("SCHEMA_VALIDATION_FAILED", f"{label} frontmatter 行缺少冒号: {stripped}")
        key, value = stripped.split(":", 1)
        key = key.strip()
        if not key:
            raise RunnerError("SCHEMA_VALIDATION_FAILED", f"{label} frontmatter key 为空")
        if value.strip():
            parent[key] = parse_scalar(value)
            stack.append((indent, parent, key))
        else:
            next_is_list = False
            parent[key] = []
            stack.append((indent, parent, key))
            for later in lines[lines.index(raw) + 1 : end]:
                if not later.strip() or later.lstrip().startswith("#"):
                    continue
                next_is_list = later.strip().startswith("- ")
                break
            if not next_is_list:
                parent[key] = {}
                stack[-1] = (indent, parent[key], None)
    return root


def parse_feature_frontmatter(path_text: str, path: Path) -> dict[str, Any]:
    data = parse_frontmatter(path.read_text(encoding="utf-8"), path_text)
    Nucleus = data.get("Nucleus")
    if not isinstance(Nucleus, dict):
        raise RunnerError("SCHEMA_VALIDATION_FAILED", f"{path_text} 缺少 Nucleus mapping")
    if Nucleus.get("kind") != "feature":
        raise RunnerError("SCHEMA_VALIDATION_FAILED", f"{path_text} Nucleus.kind 必须是 feature")
    if Nucleus.get("featurePath") != path_text:
        raise RunnerError("SCHEMA_VALIDATION_FAILED", f"{path_text} featurePath 必须等于 canonical 文件路径")
    if Nucleus.get("source") not in ALLOWED_FEATURE_SOURCES:
        raise RunnerError("SCHEMA_VALIDATION_FAILED", f"{path_text} source 不在允许枚举内")
    for key in ("relatedTests", "docIndexLinks"):
        if not isinstance(Nucleus.get(key), list):
            raise RunnerError("SCHEMA_VALIDATION_FAILED", f"{path_text} Nucleus.{key} 必须是 list")
    return Nucleus


def parse_code_facts_metadata(path_text: str, path: Path) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    try:
        data = parse_frontmatter(path.read_text(encoding="utf-8"), path_text)
    except RunnerError:
        return None, {}
    source = data.get("toolSource")
    Nucleus = data.get("Nucleus") if isinstance(data.get("Nucleus"), dict) else {}
    if not isinstance(source, dict):
        source = Nucleus.get("toolSource") if isinstance(Nucleus.get("toolSource"), dict) else None
    return source if isinstance(source, dict) else None, Nucleus


def validate_code_facts_tool_source(
    repo_root: Path,
    workflow_run_id: str,
    feature_path: str,
    code_facts_path: str,
    source: dict[str, Any],
) -> list[dict[str, Any]]:
    source_blockers: list[dict[str, Any]] = []
    if source.get("name") not in ALLOWED_TOOL_SOURCES:
        source_blockers.append(blocker("CODE_FACTS_TOOL_SOURCE_MISSING", "code-facts toolSource.name 必须来自已登记代码事实工具", [code_facts_path]))
    for key in ("adapter", "version"):
        if not source.get(key):
            source_blockers.append(blocker("CODE_FACTS_TOOL_SOURCE_MISSING", f"code-facts toolSource.{key} 必填", [code_facts_path]))
    if source.get("capabilityStatus") != "verified-in-run":
        source_blockers.append(blocker("TOOL_READINESS_GAP", "code-facts toolSource.capabilityStatus 必须是 verified-in-run", [code_facts_path]))
    for key in ("commandOrQuery", "executedAt", "reportPath", "reportSha256"):
        if not source.get(key):
            source_blockers.append(blocker("CODE_FACTS_TOOL_SOURCE_MISSING", f"code-facts toolSource.{key} 必填", [code_facts_path]))
    report_path_text = str(source.get("reportPath", ""))
    if report_path_text and not report_path_text.startswith(f".nucleus/runs/{workflow_run_id}/knowledge/tool-evidence/"):
        source_blockers.append(blocker("COMMAND_POLICY_VIOLATION", "code-facts toolSource.reportPath 必须位于当前 run 的 tool-evidence/**", [code_facts_path, report_path_text]))
    report_sha = str(source.get("reportSha256", ""))
    if report_sha and len(report_sha) != 64:
        source_blockers.append(blocker("CODE_FACTS_TOOL_SOURCE_MISSING", "code-facts toolSource.reportSha256 必须是 sha256 hex", [code_facts_path]))
    if report_path_text and report_sha and not source_blockers:
        try:
            _, report_path = resolve_input_path(repo_root, report_path_text)
            if not report_path.is_file():
                source_blockers.append(blocker("RELATED_ASSET_MISSING", "code-facts toolSource.reportPath 指向的 report 文件不存在", [code_facts_path, report_path_text]))
            elif sha256_file(report_path) != report_sha:
                source_blockers.append(blocker("CODE_FACTS_TOOL_SOURCE_MISSING", "code-facts toolSource.reportSha256 与实际 report 文件不匹配", [code_facts_path, report_path_text]))
        except RunnerError as error:
            source_blockers.append(blocker(error.code, error.message, [code_facts_path, report_path_text]))
    if source_blockers:
        return source_blockers
    return []


def is_feature_path(path_text: str) -> bool:
    return path_text.startswith("docs/features/") and path_text.endswith("/feature.md")


def is_code_facts_path(path_text: str) -> bool:
    return path_text.startswith("docs/features/") and path_text.endswith("/code-facts.md")


def is_allowed_doc_link(path_text: str) -> bool:
    return path_text.startswith("docs/features/") and path_text.endswith(
        ("/technical-design.md", "/data-model.md", "/business-flow.md", "/code-facts.md")
    )


def test_has_attribution(path: Path, feature_path: str) -> bool:
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines()[:40]:
        stripped = line.strip()
        for marker in ("#", "//", "--"):
            if stripped.startswith(marker):
                stripped = stripped[len(marker) :].strip()
                break
        for prefix in TEST_ATTRIBUTION_PREFIXES:
            if stripped == f"{prefix} {feature_path}" or stripped == f"{prefix}{feature_path}":
                return True
    return False


def context_requires_code_facts(context: dict[str, Any]) -> bool:
    constraints = context.get("constraints") if isinstance(context.get("constraints"), dict) else {}
    knowledge = context.get("knowledge") if isinstance(context.get("knowledge"), dict) else {}
    return constraints.get("requireCodeFacts") is True or knowledge.get("requireCodeFacts") is True


def validate_context(repo_root: Path, context_path_arg: str) -> tuple[str, Path, dict[str, Any], list[dict[str, Any]]]:
    context_rel, context_path = resolve_cli_path(repo_root, context_path_arg)
    data = context_helpers.load_context(context_path)
    workflow_run_id = str(data.get("workflowRunId", ""))
    expected_context = f".nucleus/context/{workflow_run_id}.json"
    blockers: list[dict[str, Any]] = []
    if context_rel != expected_context:
        blockers.append(blocker("SCHEMA_VALIDATION_FAILED", "context path 必须匹配 workflowRunId", [context_rel, expected_context]))
    workflow = data.get("workflow") if isinstance(data.get("workflow"), dict) else {}
    if workflow.get("workflowId") != "knowledge-index-verify":
        blockers.append(blocker("SCHEMA_VALIDATION_FAILED", "workflow.workflowId 必须是 knowledge-index-verify", [str(workflow.get("workflowId"))]))
    workspace = data.get("workspace") if isinstance(data.get("workspace"), dict) else {}
    for key in ("projectRoot", "worktreeRoot"):
        value = workspace.get(key)
        if isinstance(value, str) and Path(value).expanduser().resolve() != repo_root.resolve():
            blockers.append(blocker("COMMAND_POLICY_VIOLATION", f"workspace.{key} 必须等于 repo root", [value, str(repo_root)]))
    workflow_run_id = str(data.get("workflowRunId", ""))
    allowed_prefix = f".nucleus/runs/{workflow_run_id}/knowledge/"
    allowed_result = f".nucleus/runs/{workflow_run_id}/result.json"
    for item in data.get("plannedWrites", []):
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            blockers.append(blocker("COMMAND_POLICY_VIOLATION", "plannedWrites item 必须包含 path", ["plannedWrites"]))
            continue
        if item.get("operation") == "read-only":
            continue
        try:
            path_text = canonical_relative(item["path"])
        except RunnerError as error:
            blockers.append(blocker(error.code, error.message, [item["path"]]))
            continue
        if not (path_text == allowed_result or path_text.startswith(allowed_prefix)):
            blockers.append(blocker("COMMAND_POLICY_VIOLATION", "knowledge verify plannedWrites 只允许当前 .nucleus/runs knowledge/** 与 result.json", [path_text]))
    return workflow_run_id, context_path, data, blockers


def git_dirty_paths(repo_root: Path) -> set[str]:
    proc = subprocess.run(
        ["git", "status", "--porcelain", "--", "docs/knowledge-index.json", "docs/features", "tests"],
        cwd=repo_root,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if proc.returncode != 0:
        return set()
    paths: set[str] = set()
    for line in proc.stdout.splitlines():
        if not line:
            continue
        paths.add(line[3:].strip())
    return paths


def load_evidence(repo_root: Path, workflow_run_id: str, values: list[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    evidence: list[dict[str, Any]] = []
    blockers: list[dict[str, Any]] = []
    for value in values:
        try:
            evidence_rel, evidence_path = resolve_cli_path(repo_root, value)
            if not evidence_rel.startswith(f".nucleus/runs/{workflow_run_id}/knowledge/tool-evidence/"):
                raise RunnerError("COMMAND_POLICY_VIOLATION", "tool evidence 文件必须位于当前 run 的 knowledge/tool-evidence/**")
            data = schemas.load_json(evidence_path)
            source = data.get("toolSource") if isinstance(data.get("toolSource"), dict) else {}
            if source.get("name") not in ALLOWED_TOOL_SOURCES:
                raise RunnerError("CODE_FACTS_TOOL_SOURCE_MISSING", "toolSource.name 必须来自已登记代码事实工具")
            if source.get("capabilityStatus") != "verified-in-run":
                raise RunnerError("TOOL_READINESS_GAP", "toolSource.capabilityStatus 必须是 verified-in-run")
            if data.get("workflowRunId") != workflow_run_id:
                raise RunnerError("CODE_FACTS_TOOL_SOURCE_MISSING", "tool evidence workflowRunId 必须等于当前 run")
            if not source.get("reportSha256"):
                raise RunnerError("CODE_FACTS_TOOL_SOURCE_MISSING", "toolSource.reportSha256 必填")
            report_path_text = str(source.get("reportPath", ""))
            if not report_path_text.startswith(f".nucleus/runs/{workflow_run_id}/knowledge/tool-evidence/"):
                raise RunnerError("COMMAND_POLICY_VIOLATION", "toolSource.reportPath 必须位于当前 workflowRunId 的 tool-evidence/**")
            schemas.validate_schema(EVIDENCE_SCHEMA, data, "code facts evidence")
            _, report_path = resolve_input_path(repo_root, report_path_text)
            if not report_path.is_file():
                raise RunnerError("RELATED_ASSET_MISSING", "toolSource.reportPath 指向的 report 文件不存在")
            expected_hash = str(source.get("reportSha256", ""))
            actual_hash = sha256_file(report_path)
            if actual_hash != expected_hash:
                raise RunnerError("CODE_FACTS_TOOL_SOURCE_MISSING", "toolSource.reportSha256 与实际 report 文件不匹配")
            evidence.append(data)
        except (RunnerError, json.JSONDecodeError) as error:
            if isinstance(error, RunnerError):
                blockers.append(blocker(error.code, error.message, [value]))
            else:
                blockers.append(blocker("SCHEMA_VALIDATION_FAILED", f"tool evidence JSON 不可解析: {error}", [value]))
    return evidence, blockers


def evidence_for_feature(evidence: list[dict[str, Any]], workflow_run_id: str, feature_path: str) -> list[dict[str, Any]]:
    matched = []
    for item in evidence:
        if item.get("workflowRunId") != workflow_run_id or item.get("featurePath") != feature_path:
            continue
        source = item.get("toolSource") if isinstance(item.get("toolSource"), dict) else {}
        if source.get("name") not in ALLOWED_TOOL_SOURCES:
            continue
        if source.get("capabilityStatus") != "verified-in-run":
            continue
        matched.append(item)
    return matched


def scan_features(repo_root: Path) -> list[tuple[str, Path]]:
    features: list[tuple[str, Path]] = []
    base = repo_root / "docs" / "features"
    if not base.is_dir():
        return features
    for path in sorted(base.rglob("feature.md")):
        rel = repo_relative(repo_root, path)
        if not is_feature_path(rel):
            continue
        if path.is_symlink() or not path.resolve().is_relative_to(repo_root.resolve()):
            raise RunnerError("COMMAND_POLICY_VIOLATION", f"feature 文件 symlink 越界或不安全: {rel}")
        features.append((rel, path))
    return features


def make_gate(name: str, blockers: list[dict[str, Any]], report_path: str, *, blocking: bool = True) -> dict[str, Any]:
    status = "passed" if not blockers else "blocked"
    return {
        "name": name,
        "status": status,
        "command": None,
        "blocking": blocking,
        "critical": blocking,
        "approvalFactId": None,
        "reportPath": report_path,
        "summary": "passed" if not blockers else "; ".join(item["message"] for item in blockers),
        "details": [item["message"] for item in blockers],
    }


def build_index_diff(repo_root: Path, candidate: dict[str, Any], workflow_run_id: str, dirty_paths: set[str]) -> tuple[dict[str, Any], str]:
    if "docs/knowledge-index.json" in dirty_paths:
        status = "dirty-production-index"
    elif not (repo_root / "docs" / "knowledge-index.json").is_file():
        status = "missing-production-index"
    else:
        production = schemas.load_json(repo_root / "docs" / "knowledge-index.json")
        status = "matched" if production == candidate else "changed"
    diff_text = (
        "# Knowledge Index Diff\n\n"
        f"- status: {status}\n"
        "- productionIndexPath: docs/knowledge-index.json\n"
        f"- candidatePath: .nucleus/runs/{workflow_run_id}/knowledge/candidate-knowledge-index.json\n\n"
        "approved-write 不写生产索引。请先完成 `candidate-index-review.subagentPreReview`，材料可提交人工审查后再请求人工 review candidate，并由后续 sync workflow 更新。\n"
    )
    return {
        "status": status,
        "path": f".nucleus/runs/{workflow_run_id}/knowledge/index-diff.md",
        "productionIndexPath": "docs/knowledge-index.json",
    }, diff_text


def verify(args: argparse.Namespace) -> int:
    started_at = now_iso()
    try:
        repo_root = safe_repo_root(args.repo_root)
        workflow_run_id, context_path, context, context_blockers = validate_context(repo_root, args.context)
        ensure_run_write_boundaries(repo_root, workflow_run_id)
        evidence, evidence_blockers = load_evidence(repo_root, workflow_run_id, args.tool_evidence or [])
        dirty_paths = git_dirty_paths(repo_root)

        feature_rows: list[dict[str, Any]] = []
        candidate_features: list[dict[str, Any]] = []
        frontmatter_blockers: list[dict[str, Any]] = []
        link_blockers: list[dict[str, Any]] = []
        test_blockers: list[dict[str, Any]] = []
        code_blockers: list[dict[str, Any]] = evidence_blockers[:]
        code_facts_required_by_context = context_requires_code_facts(context)

        for feature_rel, feature_path in scan_features(repo_root):
            try:
                meta = parse_feature_frontmatter(feature_rel, feature_path)
            except RunnerError as error:
                frontmatter_blockers.append(blocker(error.code, error.message, [feature_rel]))
                continue

            related_tests = [str(item) for item in meta.get("relatedTests", [])]
            doc_links = [str(item) for item in meta.get("docIndexLinks", [])]
            feature_code_evidence = evidence_for_feature(evidence, workflow_run_id, feature_rel)

            for test_path_text in related_tests:
                try:
                    test_rel, test_path = resolve_input_path(repo_root, test_path_text)
                    if not test_rel.startswith("tests/"):
                        raise RunnerError("COMMAND_POLICY_VIOLATION", "relatedTests 只允许 tests/**")
                    if test_path.is_symlink() or not test_path.resolve().is_relative_to(repo_root.resolve()):
                        raise RunnerError("COMMAND_POLICY_VIOLATION", "related test symlink 越界")
                    if not test_path.is_file():
                        raise RunnerError("RELATED_ASSET_MISSING", "related test 不存在")
                    if not test_has_attribution(test_path, feature_rel):
                        raise RunnerError("RELATED_ASSET_MISSING", "related test 前 40 行缺少固定 featurePath attribution")
                except RunnerError as error:
                    test_blockers.append(blocker(error.code, error.message, [test_path_text, feature_rel]))

            code_facts_linked = False
            code_facts_self_source = False
            for link_text in doc_links:
                try:
                    link_rel, link_path = resolve_input_path(repo_root, link_text)
                    if not is_allowed_doc_link(link_rel):
                        raise RunnerError("COMMAND_POLICY_VIOLATION", "docIndexLinks 只允许 feature 设计/数据/流程/code-facts 文档")
                    if link_path.is_symlink() or not link_path.resolve().is_relative_to(repo_root.resolve()):
                        raise RunnerError("COMMAND_POLICY_VIOLATION", "docIndexLink symlink 越界")
                    if not link_path.is_file():
                        raise RunnerError("RELATED_ASSET_MISSING", "docIndexLink 不存在")
                    if is_code_facts_path(link_rel):
                        expected_code_facts = feature_path.parent / "code-facts.md"
                        if link_path.resolve() != expected_code_facts.resolve():
                            raise RunnerError("CODE_FACTS_TOOL_SOURCE_MISSING", "code-facts link 必须位于当前 feature 同目录")
                        code_facts_linked = True
                        source, Nucleus = parse_code_facts_metadata(link_rel, link_path)
                        if source is not None:
                            if Nucleus.get("kind") != "code-facts" or Nucleus.get("featurePath") != feature_rel:
                                source_blockers = [
                                    blocker(
                                        "CODE_FACTS_TOOL_SOURCE_MISSING",
                                        "code-facts frontmatter 必须声明 kind=code-facts 且 featurePath 等于当前 feature",
                                        [link_rel, feature_rel],
                                    )
                                ]
                            else:
                                source_blockers = validate_code_facts_tool_source(repo_root, workflow_run_id, feature_rel, link_rel, source)
                            code_blockers.extend(source_blockers)
                            code_facts_self_source = code_facts_self_source or not source_blockers
                except RunnerError as error:
                    link_blockers.append(blocker(error.code, error.message, [link_text, feature_rel]))

            sibling_code_facts = feature_path.parent / "code-facts.md"
            if sibling_code_facts.exists():
                code_facts_linked = True
                code_facts_rel = repo_relative(repo_root, sibling_code_facts)
                if sibling_code_facts.is_symlink() or not sibling_code_facts.resolve().is_relative_to(repo_root.resolve()):
                    code_blockers.append(blocker("COMMAND_POLICY_VIOLATION", "code-facts 文件 symlink 越界", [code_facts_rel]))
                source, Nucleus = parse_code_facts_metadata(code_facts_rel, sibling_code_facts)
                if source is not None:
                    if Nucleus.get("kind") != "code-facts" or Nucleus.get("featurePath") != feature_rel:
                        source_blockers = [
                            blocker(
                                "CODE_FACTS_TOOL_SOURCE_MISSING",
                                "code-facts frontmatter 必须声明 kind=code-facts 且 featurePath 等于当前 feature",
                                [code_facts_rel, feature_rel],
                            )
                        ]
                    else:
                        source_blockers = validate_code_facts_tool_source(repo_root, workflow_run_id, feature_rel, code_facts_rel, source)
                    code_blockers.extend(source_blockers)
                    code_facts_self_source = code_facts_self_source or not source_blockers

            if code_facts_linked or code_facts_required_by_context:
                if not code_facts_self_source and not feature_code_evidence:
                    code_blockers.append(
                        blocker(
                            "CODE_FACTS_TOOL_SOURCE_MISSING",
                            "code-facts 必须有自身 toolSource frontmatter 或同 run/feature/report hash 的 adapter evidence",
                            [feature_rel],
                        )
                    )

            coverage = "verified" if not code_facts_linked or code_facts_self_source or feature_code_evidence else "blocked"
            candidate_features.append(
                {
                    "featurePath": feature_rel,
                    "level": str(meta.get("level", "")),
                    "source": str(meta.get("source", "")),
                    "relatedTests": related_tests,
                    "docIndexLinks": doc_links,
                    "codeFactsEvidence": [
                        str(item.get("toolSource", {}).get("reportPath"))
                        for item in feature_code_evidence
                        if isinstance(item.get("toolSource"), dict)
                    ],
                    "coverageStatus": coverage,
                }
            )
            feature_rows.append(
                {
                    "featurePath": feature_rel,
                    "level": meta.get("level"),
                    "source": meta.get("source"),
                    "relatedTests": related_tests,
                    "docIndexLinks": doc_links,
                    "codeFactsRequired": code_facts_linked or code_facts_required_by_context,
                }
            )

        blockers = [*context_blockers, *frontmatter_blockers, *link_blockers, *test_blockers, *code_blockers]
        if "docs/knowledge-index.json" in dirty_paths:
            blockers.append(blocker("KNOWLEDGE_INDEX_STALE", "生产 docs/knowledge-index.json dirty，不能作为可信 diff baseline", ["docs/knowledge-index.json"]))

        generated_at = now_iso()
        gaps = [
            {"code": item["code"], "message": item["message"], "featurePath": item["evidence"][0] if item.get("evidence") else None}
            for item in blockers
        ]
        candidate = {
            "schemaVersion": "nucleus.knowledge-index-candidate.v1",
            "workflowRunId": workflow_run_id,
            "generatedAt": generated_at,
            "candidateOnly": True,
            "productionIndexPath": "docs/knowledge-index.json",
            "features": candidate_features,
            "gaps": gaps,
        }
        schemas.validate_schema(CANDIDATE_SCHEMA, candidate, "knowledge index candidate")

        scan_report = {
            "schemaVersion": "nucleus.knowledge-feature-scan.v1",
            "workflowRunId": workflow_run_id,
            "generatedAt": generated_at,
            "featureCount": len(feature_rows),
            "leafFeatureCount": sum(1 for item in feature_rows if item.get("level") == "L4"),
            "features": feature_rows,
        }
        index_diff, diff_text = build_index_diff(repo_root, candidate, workflow_run_id, dirty_paths)

        feature_scan_rel, feature_scan_path = knowledge_write_path(repo_root, workflow_run_id, "feature-scan-report.json")
        candidate_rel, candidate_path = knowledge_write_path(repo_root, workflow_run_id, "candidate-knowledge-index.json")
        diff_rel, diff_path = knowledge_write_path(repo_root, workflow_run_id, "index-diff.md")
        verify_rel, verify_path = knowledge_write_path(repo_root, workflow_run_id, "verify-report.json")
        verify_md_rel, verify_md_path = knowledge_write_path(repo_root, workflow_run_id, "verify-report.md")
        blockers_rel, blockers_path = knowledge_write_path(repo_root, workflow_run_id, "blockers.json")
        _, result_out_path = result_path(repo_root, workflow_run_id)

        quality_gates = [
            make_gate("frontmatter-verify", frontmatter_blockers, feature_scan_rel),
            make_gate("doc-index-links", link_blockers, feature_scan_rel),
            make_gate("test-attribution", test_blockers, feature_scan_rel),
            make_gate("code-facts-evidence", code_blockers, feature_scan_rel),
            {
                "name": "candidate-index-diff",
                "status": "passed" if index_diff["status"] == "matched" else "pending",
                "command": None,
                "blocking": False,
                "critical": False,
                "approvalFactId": None,
                "reportPath": diff_rel,
                "summary": f"indexDiff.status={index_diff['status']}",
                "details": [f"indexDiff.status={index_diff['status']}"],
            },
        ]
        dirty_state = {
            "status": "blocked" if "docs/knowledge-index.json" in dirty_paths else ("candidate-only" if dirty_paths else "clean"),
            "dirtyPaths": sorted(dirty_paths),
        }
        decision_status = "FAILED_BLOCKED" if blockers else "NEEDS_HUMAN_REVIEW"
        next_actions = [
            "先按 `candidate-index-review.subagentPreReview` 调度子代理预审 candidate diff；材料可提交人工审查后，再请求人工 review，并由后续 sync workflow 更新生产索引。"
        ]
        if blockers:
            next_actions.insert(0, "先修复 blocking gate 里的 blocker，再重新运行 knowledge-index-verify。")
        verify_report = {
            "schemaVersion": "nucleus.knowledge-verify-report.v1",
            "workflowRunId": workflow_run_id,
            "generatedAt": generated_at,
            "featureScan": {"path": feature_scan_rel, "featureCount": len(feature_rows), "leafFeatureCount": scan_report["leafFeatureCount"]},
            "frontmatterGate": quality_gates[0],
            "linkGate": quality_gates[1],
            "testAttributionGate": quality_gates[2],
            "codeFactsEvidenceGate": quality_gates[3],
            "candidateIndex": {"path": candidate_rel, "candidateOnly": True},
            "indexDiff": index_diff,
            "dirtyState": dirty_state,
            "blockers": blockers,
            "qualityGates": quality_gates,
            "decision": {
                "status": decision_status,
                "humanReviewRequired": True,
                "nextActions": next_actions,
            },
        }
        schemas.validate_schema(VERIFY_REPORT_SCHEMA, verify_report, "knowledge verify report")

        write_json(feature_scan_path, scan_report)
        write_json(candidate_path, candidate)
        write_text(diff_path, diff_text)
        write_json(verify_path, verify_report)
        write_text(
            verify_md_path,
            "# Knowledge Verify Report\n\n"
            f"- workflowRunId: {workflow_run_id}\n"
            f"- decision: {decision_status}\n"
            f"- candidateIndex: {candidate_rel}\n"
            f"- indexDiff: {index_diff['status']}\n",
        )
        write_json(blockers_path, {"schemaVersion": "nucleus.blockers.v1", "workflowRunId": workflow_run_id, "blockers": blockers})

        artifact_status = {
            "feature-scan-report": "written",
            "candidate-knowledge-index": "written",
            "index-diff": "written",
            "knowledge-verify-report": "written",
            "blockers": "written" if blockers else "not-needed",
        }
        package = result.make_result(
            context=context,
            context_path=context_path,
            status=decision_status,
            started_at=started_at,
            finished_at=now_iso(),
            quality_gates=quality_gates,
            blockers=blockers,
            current_step="knowledge-verify",
            artifact_status=result.with_result_written(artifact_status),
            blocked_history=result.make_blocked_history("knowledge-verify", blockers[0]["code"], now_iso()) if blockers else [],
            resume_policy="rerun-after-fixing-blockers" if blockers else "subagent-pre-review-before-candidate-sync",
            summary="Knowledge Index candidate 已生成；approved-write 不写生产索引。",
            next_actions=next_actions,
            human_review_reason="Knowledge Index approved-write 只生成 candidate；需要先完成 `candidate-index-review.subagentPreReview`，材料可提交人工审查后再请求人工 review，并由后续 sync workflow 写生产索引。",
            human_review_type="knowledge-index-candidate-review",
            changed_files=[],
            test_reports=[],
            feature_changes=[],
        )
        write_json(result_out_path, package)

        print(json.dumps({"status": decision_status, "verifyReport": verify_rel, "resultPath": f".nucleus/runs/{workflow_run_id}/result.json"}, ensure_ascii=False, indent=2))
        return 2 if blockers else 0
    except RunnerError as error:
        try:
            repo_root = safe_repo_root(args.repo_root)
            _, _, context, _ = validate_context(repo_root, args.context)
            workflow_run_id = str(context.get("workflowRunId", "unknown"))
            ensure_run_write_boundaries(repo_root, workflow_run_id)
            _, blocked_result_path = result_path(repo_root, workflow_run_id)
            blocked = [blocker(error.code, error.message, [args.repo_root, args.context])]
            package = result.make_result(
                context=context,
                context_path=Path(args.context),
                status="FAILED_BLOCKED",
                started_at=started_at,
                finished_at=now_iso(),
                quality_gates=[{"name": "knowledge-verify", "status": "blocked", "blocking": True, "reportPath": f".nucleus/runs/{workflow_run_id}/result.json", "details": [error.message]}],
                blockers=blocked,
                current_step="knowledge-verify",
                artifact_status=result.with_result_written({"knowledge-verify": "blocked"}),
                blocked_history=result.make_blocked_history("knowledge-verify", error.code, now_iso()),
                resume_policy="rerun-after-fixing-blockers",
                summary="Knowledge Index verify blocked before report generation.",
                next_actions=["修复 blocker 后重新运行 knowledge-index-verify。"],
                human_review_reason="Runtime preflight blocked.",
                human_review_type="knowledge-index-preflight",
            )
            write_json(blocked_result_path, package)
        except Exception:
            pass
        return stdout_blocked_payload(error.code, error.message, [args.repo_root, args.context])
    except Exception as error:  # noqa: BLE001 - runtime must return blocked payload instead of traceback.
        return stdout_blocked_payload("QUALITY_GATE_FAILED", f"knowledge verify runtime failed without traceback: {error}", [args.repo_root, args.context])


def validate_report(args: argparse.Namespace) -> int:
    try:
        data = schemas.load_json(Path(args.report))
        schemas.validate_schema(VERIFY_REPORT_SCHEMA, data, "knowledge verify report")
        print(json.dumps({"status": "OK", "report": args.report}, ensure_ascii=False, indent=2))
        return 0
    except RunnerError as error:
        return stdout_blocked_payload(error.code, error.message, [args.report])


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Nucleus Knowledge Index approved-write verifier")
    subparsers = parser.add_subparsers(dest="command", required=True)
    verify_parser = subparsers.add_parser("verify")
    verify_parser.add_argument("--repo-root", required=True)
    verify_parser.add_argument("--context", required=True)
    verify_parser.add_argument("--tool-evidence", action="append", default=[])
    verify_parser.set_defaults(func=verify)
    report_parser = subparsers.add_parser("validate-report")
    report_parser.add_argument("--report", required=True)
    report_parser.set_defaults(func=validate_report)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
