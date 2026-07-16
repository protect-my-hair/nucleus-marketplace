#!/usr/bin/env python3
"""baseline delivery-evidence-closure runtime for packaged Nucleus Skills."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import Any


SKILLS_ROOT = Path(__file__).resolve().parents[2]
SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILLS_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILLS_ROOT))

from _shared.nucleus_runtime import asset_boundary, context as context_helpers, paths, result, schemas  # noqa: E402
from _shared.nucleus_runtime.blockers import RunnerError, make_blocker  # noqa: E402


CANDIDATE_SCHEMA = SKILL_ROOT / "assets" / "Nucleus-delivery-closure-candidate.schema.json"
LEGACY_PREFIXES = (".autocode/", ".claude/notepads/", "docs/bugfix/")
SPEC_COMPLIANCE_GATE_NAMES = {"spec-compliance", "feature-spec-compliance"}
PASSING_EVIDENCE_STATUSES = {"passed", "covered", "approved", "ready"}
NON_APPLICABLE_EVIDENCE_STATUSES = {"not-applicable", "not_applicable"}
UI_DESIGN_REQUIRED_EVIDENCE = {"frame-state-mapping", "ui-screenshot-report", "visual-review"}
UI_RELEVANCE_REQUIRED_EVIDENCE = {"ui-design-relevance-confirmation"}
UI_STYLE_REQUIRED_EVIDENCE = {"component-style-contract", "component-style-evidence", "design-system-style"}
UI_FILE_SUFFIXES = (
    ".css",
    ".scss",
    ".sass",
    ".less",
    ".pcss",
    ".tsx",
    ".jsx",
    ".vue",
    ".svelte",
)
UI_PATH_MARKERS = (
    "/components/",
    "/component/",
    "/pages/",
    "/views/",
    "/routes/",
    "/screens/",
    "/styles/",
    "/theme/",
    "/design-system/",
)
PATH_LIKE_EVIDENCE_PREFIXES = (
    ".nucleus/",
    "app/",
    "client/",
    "components/",
    "docs/",
    "frontend/",
    "packages/",
    "src/",
    "styles/",
    "tests/",
    "web/",
)
PATH_LIKE_EVIDENCE_SUFFIXES = (
    ".css",
    ".html",
    ".js",
    ".json",
    ".jsx",
    ".less",
    ".md",
    ".png",
    ".sass",
    ".scss",
    ".svelte",
    ".ts",
    ".tsx",
    ".vue",
)


def stdout_blocked_payload(code: str, message: str, evidence: list[str]) -> int:
    payload = {
        "schemaVersion": "nucleus.blocked.v1",
        "status": "FAILED_BLOCKED",
        "errorPolicy": "ALERT_AND_BLOCK",
        "blockers": [
            make_blocker(
                code=code,
                message=message,
                impact="无法确认目标仓库边界，runtime 不写入任何目标仓库文件。",
                evidence=evidence,
                recovery="确认 repo root、AGENTS.md 和显式 context 后重新运行。",
                owner_role="developer",
            )
        ],
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2


def safe_repo_or_stdout(repo_root_value: str) -> tuple[Path | None, int | None]:
    try:
        return paths.safe_repo_root(repo_root_value), None
    except RunnerError as error:
        return None, stdout_blocked_payload(error.code, error.message, [repo_root_value])


def relative_to_repo(repo_root: Path, path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"路径不在 repo root 内: {path}") from None


def resolve_context_path(repo_root: Path, value: str) -> tuple[str, Path]:
    path = Path(value)
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    return relative_to_repo(repo_root, path), path


def safe_relative(path_value: str) -> PurePosixPath:
    relative = PurePosixPath(path_value)
    if relative.is_absolute() or ".." in relative.parts:
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"路径必须是安全相对路径: {path_value}")
    text = PurePosixPath(*relative.parts).as_posix()
    if any(text == prefix.rstrip("/") or text.startswith(prefix) for prefix in LEGACY_PREFIXES):
        raise RunnerError("LEGACY_PATH_RISK", f"路径命中 legacy risk path: {text}")
    return PurePosixPath(text)


def resolve_safe_relative(repo_root: Path, path_value: str) -> Path:
    relative = safe_relative(path_value)
    resolved = repo_root.joinpath(*relative.parts).resolve()
    if not resolved.is_relative_to(repo_root.resolve()):
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"路径解析后越界 repo root: {path_value}")
    return repo_root.joinpath(*relative.parts)


def report_path(repo_root: Path, workflow_run_id: str, filename: str) -> tuple[str, Path]:
    return paths.resolve_report_path(repo_root, workflow_run_id, paths.relative_run_path(workflow_run_id, filename))


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def prior_result_artifact(context: dict[str, Any]) -> str:
    workflow_run_id = str(context["workflowRunId"])
    for item in context.get("inputArtifacts", []):
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind", ""))
        path = item.get("path")
        if kind in {"prior-result-package", "result-package"} and isinstance(path, str):
            return path
    return paths.relative_run_path(workflow_run_id, "prior-result.json")


def read_prior_result(repo_root: Path, context: dict[str, Any]) -> tuple[str | None, dict[str, Any] | None, list[dict[str, Any]]]:
    path_value = prior_result_artifact(context)
    if not path_value.startswith(".nucleus/runs/"):
        return None, None, [blocker("COMMAND_POLICY_VIOLATION", "prior result path 必须位于 .nucleus/runs/**", [path_value])]
    path = resolve_safe_relative(repo_root, path_value)
    if not path.is_file():
        return path_value, None, [blocker("RELATED_ASSET_MISSING", "prior result package 不存在", [path_value])]
    data = schemas.load_json(path)
    schemas.validate_schema(schemas.RESULT_SCHEMA, data, "prior-result")
    return path_value, data, []


def primary_feature_path(context: dict[str, Any]) -> str | None:
    try:
        primary = context_helpers.get_single_primary_feature(context)
    except RunnerError:
        return None
    path = primary.get("featurePath")
    return path if isinstance(path, str) and path.startswith("docs/features/") and path.endswith("/feature.md") else None


def defect_id(context: dict[str, Any]) -> str | None:
    defect = context.get("defect") if isinstance(context.get("defect"), dict) else {}
    value = defect.get("defectId")
    return value if isinstance(value, str) and value else None


def git_changed_files(repo_root: Path) -> list[str]:
    proc = subprocess.run(
        ["git", "status", "--short"],
        cwd=repo_root,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return []
    paths_found: list[str] = []
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        path = line[3:].strip()
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        if path:
            paths_found.append(path)
    return sorted(set(paths_found))


def git_commit_metadata(repo_root: Path) -> list[dict[str, Any]]:
    proc = subprocess.run(
        ["git", "log", "-1", "--pretty=format:%H%x00%s"],
        cwd=repo_root,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout:
        return []
    commit_hash, _, subject = proc.stdout.partition("\x00")
    return [{"sha": commit_hash, "subject": subject}]


def changed_paths(prior_result: dict[str, Any], repo_root: Path) -> list[str]:
    paths_found: set[str] = set(git_changed_files(repo_root))
    for item in prior_result.get("changedFiles", []):
        if isinstance(item, dict) and isinstance(item.get("path"), str):
            paths_found.add(item["path"])
        elif isinstance(item, str):
            paths_found.add(item)
    return sorted(path for path in paths_found if path)


def evidence_and_blockers(
    repo_root: Path,
    context: dict[str, Any],
    prior_result: dict[str, Any],
    prior_result_path: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    blockers: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = [
        {"kind": "prior-result", "path": prior_result_path, "status": "present"}
    ]

    for gate in prior_result.get("qualityGates", []):
        if not isinstance(gate, dict):
            continue
        status = gate.get("status")
        gate_path = gate.get("reportPath")
        evidence.append({"kind": f"gate:{gate.get('name', 'unknown')}", "path": gate_path, "status": "present" if status == "passed" else "blocked"})
        if gate.get("blocking") is True and status in {"failed", "blocked"}:
            blockers.append(blocker("QUALITY_GATE_FAILED", "prior result 包含 failed/blocked blocking gate", [str(gate_path or gate.get("name"))]))

    test_reports = prior_result.get("testReports", [])
    if not test_reports:
        evidence.append({"kind": "test-report", "path": None, "status": "missing"})
        blockers.append(blocker("RELATED_ASSET_MISSING", "prior result 缺少 testReports", ["testReports"]))
    for item in test_reports:
        path_value = item.get("path") if isinstance(item, dict) else item
        if not isinstance(path_value, str) or not path_value.startswith(".nucleus/tests/"):
            blockers.append(blocker("COMMAND_POLICY_VIOLATION", "test report path 必须位于 .nucleus/tests/**", [str(path_value)]))
            evidence.append({"kind": "test-report", "path": str(path_value), "status": "blocked"})
            continue
        path = resolve_safe_relative(repo_root, path_value)
        exists = path.is_file()
        evidence.append({"kind": "test-report", "path": path_value, "status": "present" if exists else "missing"})
        if not exists:
            blockers.append(blocker("RELATED_ASSET_MISSING", "test report path 不存在", [path_value]))

    changed = changed_paths(prior_result, repo_root)
    spec_evidence, spec_blockers = spec_compliance_evidence(repo_root, prior_result, changed)
    evidence.extend(spec_evidence)
    blockers.extend(spec_blockers)

    feature = primary_feature_path(context)
    defect = defect_id(context)
    feature_attr: list[dict[str, Any]] = []
    defect_attr: list[dict[str, Any]] = []
    for path in changed:
        if path.startswith(".nucleus/"):
            continue
        if feature:
            feature_attr.append({"path": path, "featurePath": feature})
        elif defect:
            defect_attr.append({"path": path, "defectId": defect})
        else:
            blockers.append(blocker("RELATED_ASSET_MISSING", "变更文件缺少 feature 或 defect 归属", [path]))

    session = prior_result.get("sessionBinding") if isinstance(prior_result.get("sessionBinding"), dict) else {}
    if context.get("mode") == "pms-driven" and not session.get("nativeSessionId"):
        blockers.append(blocker("SESSION_BINDING_MISSING", "pms-driven closure 缺少可靠 nativeSessionId", ["priorResult.sessionBinding.nativeSessionId"]))

    return evidence, blockers, feature_attr, defect_attr, changed


def is_sha256(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(char in "0123456789abcdef" for char in value)


def evidence_refs(item: dict[str, Any], *, include_path: bool = True) -> list[str]:
    refs: list[str] = []
    for key in ("evidenceRefs", "evidencePaths", "paths", "screenshots", "reports"):
        value = item.get(key)
        if isinstance(value, list):
            refs.extend(ref for ref in value if isinstance(ref, str) and ref)
    path = item.get("path")
    if include_path and isinstance(path, str) and path:
        refs.append(path)
    return sorted(set(refs))


def evidence_status(value: Any) -> str:
    return str(value or "").strip().lower()


def path_exists(repo_root: Path, path_value: str) -> bool:
    try:
        return resolve_safe_relative(repo_root, path_value).is_file()
    except RunnerError:
        return False


def is_path_like_evidence_ref(value: str) -> bool:
    if "://" in value or value.startswith("user-provided:"):
        return False
    return value.startswith(PATH_LIKE_EVIDENCE_PREFIXES) or value.endswith(PATH_LIKE_EVIDENCE_SUFFIXES)


def evidence_refs_blockers(repo_root: Path, item: dict[str, Any], label: str, *, include_path: bool = True) -> list[dict[str, Any]]:
    refs = evidence_refs(item, include_path=include_path)
    if not refs and not (item.get("humanApprovalFactId") or item.get("approvalFactId")):
        return [blocker("RELATED_ASSET_MISSING", f"{label} 缺少 evidenceRefs 或人工事实引用", [label])]
    blockers: list[dict[str, Any]] = []
    for ref in refs:
        if is_path_like_evidence_ref(ref) and not path_exists(repo_root, ref):
            blockers.append(blocker("RELATED_ASSET_MISSING", f"{label} 引用的证据文件不存在", [ref]))
    return blockers


def ui_changed(changed: list[str]) -> bool:
    for path in changed:
        normalized = "/" + path.replace("\\", "/")
        if normalized.endswith(UI_FILE_SUFFIXES) or any(marker in normalized for marker in UI_PATH_MARKERS):
            return True
    return False


def coverage_items(report: dict[str, Any]) -> list[dict[str, Any]]:
    value = report.get("evidenceCoverage")
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def find_coverage(report: dict[str, Any], key: str) -> dict[str, Any] | None:
    for item in coverage_items(report):
        keys = {item.get("kind"), item.get("id"), item.get("requiredEvidence")}
        if key in keys:
            return item
    return None


def coverage_passed(item: dict[str, Any] | None) -> bool:
    if not item:
        return False
    return evidence_status(item.get("status")) in PASSING_EVIDENCE_STATUSES


def coverage_has_file_ref(repo_root: Path, item: dict[str, Any] | None, *, prefixes: tuple[str, ...] = ()) -> bool:
    if not item:
        return False
    for ref in evidence_refs(item):
        if prefixes and not ref.startswith(prefixes):
            continue
        if path_exists(repo_root, ref):
            return True
    return False


def effective_required_evidence(spec_anchor: dict[str, Any], ui_applicability: str, has_ui_changes: bool) -> list[str]:
    required = [item for item in spec_anchor.get("requiredEvidence", []) if isinstance(item, str) and item]
    effective: list[str] = []
    for item in required:
        if item in UI_DESIGN_REQUIRED_EVIDENCE:
            if ui_applicability == "required":
                effective.append(item)
            continue
        if item in UI_RELEVANCE_REQUIRED_EVIDENCE:
            if ui_applicability == "candidate-found":
                effective.append(item)
            continue
        if item in UI_STYLE_REQUIRED_EVIDENCE:
            if ui_applicability == "required" or has_ui_changes:
                effective.append(item)
            continue
        effective.append(item)
    return effective


def validate_applicable_rules(repo_root: Path, spec_anchor: dict[str, Any], report: dict[str, Any]) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    anchor_rules = [item for item in spec_anchor.get("rules", []) if isinstance(item, dict)]
    applicable_rules = [item for item in report.get("applicableRules", []) if isinstance(item, dict)] if isinstance(report.get("applicableRules"), list) else []
    if anchor_rules and not applicable_rules:
        blockers.append(blocker("QUALITY_GATE_FAILED", "spec compliance 正文缺少 applicableRules 覆盖", ["applicableRules"]))
        return blockers
    for index, item in enumerate(applicable_rules):
        label = f"applicableRules[{index}]"
        status = evidence_status(item.get("status"))
        if status in NON_APPLICABLE_EVIDENCE_STATUSES:
            if not item.get("reason"):
                blockers.append(blocker("QUALITY_GATE_FAILED", f"{label} 标记不适用但缺少 reason", [label]))
            continue
        if status not in PASSING_EVIDENCE_STATUSES:
            blockers.append(blocker("QUALITY_GATE_FAILED", f"{label} 未通过", [label]))
            continue
        blockers.extend(evidence_refs_blockers(repo_root, item, label, include_path=False))
    return blockers


def validate_required_evidence(
    repo_root: Path,
    spec_anchor: dict[str, Any],
    report: dict[str, Any],
    *,
    ui_applicability: str,
    has_ui_changes: bool,
) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    for item in effective_required_evidence(spec_anchor, ui_applicability, has_ui_changes):
        covered = find_coverage(report, item)
        if not coverage_passed(covered):
            blockers.append(blocker("RELATED_ASSET_MISSING", f"spec compliance 缺少 requiredEvidence 覆盖: {item}", [item]))
            continue
        blockers.extend(evidence_refs_blockers(repo_root, covered, f"evidenceCoverage.{item}"))
    return blockers


def validate_component_style_coverage(repo_root: Path, report: dict[str, Any]) -> list[dict[str, Any]]:
    coverage = report.get("componentStyleCoverage")
    if not isinstance(coverage, dict):
        return [blocker("RELATED_ASSET_MISSING", "spec compliance 缺少公共组件 / 公共样式契约证据", ["componentStyleCoverage"])]
    if evidence_status(coverage.get("status")) not in PASSING_EVIDENCE_STATUSES:
        return [blocker("QUALITY_GATE_FAILED", "公共组件 / 公共样式契约证据未通过", ["componentStyleCoverage.status"])]
    return evidence_refs_blockers(repo_root, coverage, "componentStyleCoverage")


def validate_required_ui_design(repo_root: Path, report: dict[str, Any]) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    ui_report = report.get("uiDesignCoverage")
    if not isinstance(ui_report, dict):
        return [blocker("RELATED_ASSET_MISSING", "spec compliance 缺少 UI 设计覆盖证据", ["uiDesignCoverage"])]
    if evidence_status(ui_report.get("status")) not in PASSING_EVIDENCE_STATUSES:
        blockers.append(blocker("QUALITY_GATE_FAILED", "UI 设计覆盖证据未通过", ["uiDesignCoverage.status"]))
    mappings = ui_report.get("frameMappings")
    frame_mappings = [item for item in mappings if isinstance(item, dict)] if isinstance(mappings, list) else []
    if not frame_mappings:
        blockers.append(blocker("RELATED_ASSET_MISSING", "UI 设计要求为 required 时缺少 frameMappings", ["uiDesignCoverage.frameMappings"]))
    for index, mapping in enumerate(frame_mappings):
        if mapping.get("mappingStatus") != "ready":
            blockers.append(blocker("QUALITY_GATE_FAILED", "UI frame mapping 仍未 ready", [f"uiDesignCoverage.frameMappings[{index}].mappingStatus"]))
        blockers.extend(evidence_refs_blockers(repo_root, mapping, f"uiDesignCoverage.frameMappings[{index}]"))
    for required in ("frame-state-mapping", "ui-screenshot-report", "visual-review"):
        covered = find_coverage(report, required)
        if not coverage_passed(covered):
            blockers.append(blocker("RELATED_ASSET_MISSING", f"UI 设计 required 缺少视觉证据覆盖: {required}", [required]))
            continue
        if required == "ui-screenshot-report" and not coverage_has_file_ref(repo_root, covered, prefixes=(".nucleus/tests/",)):
            blockers.append(blocker("RELATED_ASSET_MISSING", "UI 设计 required 缺少 .nucleus/tests/** 截图报告文件", ["evidenceCoverage.ui-screenshot-report"]))
            continue
        blockers.extend(evidence_refs_blockers(repo_root, covered, f"evidenceCoverage.{required}"))
    blockers.extend(validate_component_style_coverage(repo_root, report))
    return blockers


def validate_candidate_ui_design(report: dict[str, Any]) -> list[dict[str, Any]]:
    ui_report = report.get("uiDesignCoverage")
    if not isinstance(ui_report, dict):
        return [blocker("RELATED_ASSET_MISSING", "候选 UI 设计源缺少人工相关性证据", ["uiDesignCoverage"])]
    relevance = str(ui_report.get("relevanceStatus") or "").strip()
    allowed = {"confirmed-unrelated", "confirmed-related-plan-updated", "no-ui-change"}
    if relevance not in allowed:
        return [blocker("QUALITY_GATE_FAILED", "候选 UI 设计源缺少明确相关性结论", ["uiDesignCoverage.relevanceStatus"])]
    return []


def validate_spec_report_body(
    repo_root: Path,
    report: dict[str, Any],
    spec_anchor: dict[str, Any],
    gate: dict[str, Any],
    changed: list[str],
) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    gate_path = str(gate.get("reportPath") or "")
    spec_anchor_path = gate.get("specAnchorPath")
    facts_hash = gate.get("factsManifestHash")
    if report.get("status") != "passed":
        blockers.append(blocker("QUALITY_GATE_FAILED", "spec compliance 正文 status 未通过", [gate_path]))
    if report.get("specAnchorPath") != spec_anchor_path:
        blockers.append(blocker("QUALITY_GATE_FAILED", "spec compliance 正文 specAnchorPath 与 gate 不一致", [str(spec_anchor_path), gate_path]))
    if report.get("factsManifestHash") != facts_hash:
        blockers.append(blocker("QUALITY_GATE_FAILED", "spec compliance 正文 factsManifestHash 与 gate 不一致", [gate_path]))
    ui_anchor = spec_anchor.get("uiDesign") if isinstance(spec_anchor.get("uiDesign"), dict) else {}
    ui_applicability = str(ui_anchor.get("applicability") or "no-design-source")
    has_ui_changes = ui_changed(changed)
    blockers.extend(validate_applicable_rules(repo_root, spec_anchor, report))
    blockers.extend(
        validate_required_evidence(
            repo_root,
            spec_anchor,
            report,
            ui_applicability=ui_applicability,
            has_ui_changes=has_ui_changes,
        )
    )
    if ui_applicability == "required":
        blockers.extend(validate_required_ui_design(repo_root, report))
    elif ui_applicability == "candidate-found":
        blockers.extend(validate_candidate_ui_design(report))
    if has_ui_changes and ui_applicability != "required":
        blockers.extend(validate_component_style_coverage(repo_root, report))
    return blockers


def spec_compliance_evidence(repo_root: Path, prior_result: dict[str, Any], changed: list[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    evidence: list[dict[str, Any]] = []
    blockers: list[dict[str, Any]] = []
    gates = [
        gate
        for gate in prior_result.get("qualityGates", [])
        if isinstance(gate, dict)
        and (
            gate.get("name") in SPEC_COMPLIANCE_GATE_NAMES
            or (isinstance(gate.get("reportPath"), str) and str(gate.get("reportPath")).endswith("/spec-compliance-evidence.json"))
        )
    ]
    if not gates:
        evidence.append({"kind": "spec-compliance", "path": None, "status": "missing"})
        blockers.append(blocker("RELATED_ASSET_MISSING", "prior result 缺少 spec compliance gate", ["qualityGates.spec-compliance"]))
        return evidence, blockers

    for gate in gates:
        gate_path = gate.get("reportPath")
        spec_anchor_path = gate.get("specAnchorPath")
        facts_hash = gate.get("factsManifestHash")
        status = "present" if gate.get("status") == "passed" else "blocked"
        evidence_item = {
            "kind": "spec-compliance",
            "path": gate_path,
            "status": status,
            "specAnchorPath": spec_anchor_path,
            "factsManifestHash": facts_hash,
        }
        evidence.append(evidence_item)
        if gate.get("status") != "passed":
            evidence_item["status"] = "blocked"
            blockers.append(blocker("QUALITY_GATE_FAILED", "spec compliance gate 未通过", [str(gate_path or gate.get("name"))]))
            continue
        if not isinstance(gate_path, str) or not gate_path.startswith(".nucleus/runs/"):
            evidence_item["status"] = "blocked"
            blockers.append(blocker("COMMAND_POLICY_VIOLATION", "spec compliance report path 必须位于 .nucleus/runs/**", [str(gate_path)]))
            continue
        report_file = resolve_safe_relative(repo_root, gate_path)
        if not report_file.is_file():
            evidence_item["status"] = "blocked"
            blockers.append(blocker("RELATED_ASSET_MISSING", "spec compliance report path 不存在", [gate_path]))
            continue
        if not isinstance(spec_anchor_path, str) or not spec_anchor_path.startswith(".nucleus/runs/") or not spec_anchor_path.endswith("/spec-anchor.json"):
            evidence_item["status"] = "blocked"
            blockers.append(blocker("RELATED_ASSET_MISSING", "spec compliance gate 缺少 specAnchorPath", [str(spec_anchor_path)]))
            continue
        spec_anchor_file = resolve_safe_relative(repo_root, spec_anchor_path)
        if not spec_anchor_file.is_file():
            evidence_item["status"] = "blocked"
            blockers.append(blocker("RELATED_ASSET_MISSING", "spec anchor path 不存在", [spec_anchor_path]))
            continue
        spec_anchor = schemas.load_json(spec_anchor_file)
        if not isinstance(spec_anchor, dict):
            evidence_item["status"] = "blocked"
            blockers.append(blocker("QUALITY_GATE_FAILED", "spec anchor 必须是 JSON object", [spec_anchor_path]))
            continue
        anchor_hash = spec_anchor.get("factsManifestHash")
        if not is_sha256(facts_hash):
            evidence_item["status"] = "blocked"
            blockers.append(blocker("RELATED_ASSET_MISSING", "spec compliance gate 缺少 factsManifestHash", [str(gate_path)]))
        elif facts_hash != anchor_hash:
            evidence_item["status"] = "blocked"
            blockers.append(blocker("QUALITY_GATE_FAILED", "spec compliance factsManifestHash 与 spec anchor 不一致", [spec_anchor_path, str(gate_path)]))
        try:
            report = schemas.load_json(report_file)
        except RunnerError as error:
            evidence_item["status"] = "blocked"
            blockers.append(blocker(error.code, error.message, [gate_path]))
            continue
        if not isinstance(report, dict):
            evidence_item["status"] = "blocked"
            blockers.append(blocker("QUALITY_GATE_FAILED", "spec compliance report 必须是 JSON object", [gate_path]))
            continue
        body_blockers = validate_spec_report_body(repo_root, report, spec_anchor, gate, changed)
        if body_blockers:
            evidence_item["status"] = "blocked"
        blockers.extend(body_blockers)
    return evidence, blockers


def build_candidate(
    context: dict[str, Any],
    context_rel: str,
    prior_result_path: str,
    evidence: list[dict[str, Any]],
    blockers: list[dict[str, Any]],
    feature_attr: list[dict[str, Any]],
    defect_attr: list[dict[str, Any]],
) -> dict[str, Any]:
    workflow_run_id = str(context["workflowRunId"])
    missing = [
        {"code": item["code"], "message": item["message"], "evidence": item["evidence"]}
        for item in blockers
    ]
    return {
        "schemaVersion": "nucleus.delivery-closure-candidate.v1",
        "workflowRunId": workflow_run_id,
        "candidateOnly": True,
        "reviewRequired": True,
        "sourceContextPath": context_rel,
        "priorResultPath": prior_result_path,
        "closureStatus": "FAILED_BLOCKED" if blockers else "NEEDS_HUMAN_REVIEW",
        "featureAttribution": feature_attr,
        "defectAttribution": defect_attr,
        "evidenceChecklist": evidence,
        "missingEvidenceBlockers": missing,
        "prMrDescriptionDraftPath": paths.relative_run_path(workflow_run_id, "pr-mr-description-draft.md"),
        "reviewChecklist": [
            "Confirm all blocking evidence before creating PR/MR.",
            "Confirm PR/MR draft is reviewed by a human.",
        ],
        "nonFacts": ["This closure candidate does not create PR/MR, merge, release, or close defects."],
    }


def build_markdown(candidate: dict[str, Any]) -> str:
    blockers = candidate["missingEvidenceBlockers"]
    blocker_text = "\n".join(f"- {item['code']}: {item['message']}" for item in blockers) or "- none"
    return (
        "# Delivery Closure Candidate\n\n"
        f"- Workflow run: `{candidate['workflowRunId']}`\n"
        f"- Closure status: `{candidate['closureStatus']}`\n"
        "- Candidate only: true\n"
        "- Review required: true\n\n"
        "## Missing Evidence Blockers\n\n"
        f"{blocker_text}\n"
    )


def build_pr_draft(candidate: dict[str, Any], changed: list[str]) -> str:
    changed_text = "\n".join(f"- `{path}`" for path in changed) or "- none recorded"
    blockers = candidate["missingEvidenceBlockers"]
    blocker_text = "\n".join(f"- {item['code']}: {item['message']}" for item in blockers) or "- none"
    return (
        "# PR/MR Draft\n\n"
        "## Summary\n\n"
        "- Candidate-only delivery closure draft generated by Nucleus V2.\n\n"
        "## Changed Files\n\n"
        f"{changed_text}\n\n"
        "## Evidence\n\n"
        f"- Prior result: `{candidate['priorResultPath']}`\n"
        f"- Closure candidate: `.nucleus/runs/{candidate['workflowRunId']}/delivery-closure-candidate.json`\n\n"
        "## Missing Evidence Blockers\n\n"
        f"{blocker_text}\n\n"
        "`delivery-closure-review.subagentPreReview` must conclude 材料可提交人工审查 before human review, and human review is required before creating PR/MR, merging, releasing, or closing defects.\n"
    )


def quality_gate(name: str, status: str, report_path_value: str, summary: str) -> dict[str, Any]:
    return {
        "name": name,
        "status": status,
        "command": None,
        "reportPath": report_path_value,
        "summary": summary,
        "blocking": True,
        "critical": True,
        "approvalFactId": None,
    }


def blocker(code: str, message: str, evidence: list[str]) -> dict[str, Any]:
    return make_blocker(
        code=code,
        message=message,
        impact="交付收口证据不完整或不可信，workflow 必须阻塞。",
        evidence=evidence,
        recovery="补齐 result、gate、test、归属或 session binding 证据后重新运行 closure。",
        owner_role="developer",
    )


def make_result_package(
    *,
    context: dict[str, Any],
    context_rel: str,
    status: str,
    gates: list[dict[str, Any]],
    blockers: list[dict[str, Any]],
    artifact_status: dict[str, str],
    summary: str,
    changed: list[str],
    commits: list[dict[str, Any]],
    test_reports: list[dict[str, Any]],
) -> dict[str, Any]:
    workflow_run_id = str(context["workflowRunId"])
    now = result.now_iso()
    package = result.make_result(
        context=context,
        context_path=Path(context_rel),
        status=status,
        started_at=now,
        finished_at=now,
        quality_gates=gates,
        blockers=blockers,
        current_step="delivery-evidence-closure",
        artifact_status=result.with_result_written(artifact_status),
        blocked_history=result.make_blocked_history("delivery-evidence-closure", blockers[0]["code"], now) if blockers else [],
        resume_policy="rerun-delivery-closure-after-fix" if blockers else "resume-after-subagent-pre-review-and-human-review",
        summary=summary,
        next_actions=["Fix missing evidence and rerun closure."]
        if blockers
        else [
            "先按 `delivery-closure-review.subagentPreReview` 调度子代理预审 closure candidate 和 PR/MR draft；材料可提交人工审查后，再请求人工评审；评审通过前不得创建 PR/MR。"
        ],
        human_review_reason=(
            f"{summary} 先按 `delivery-closure-review.subagentPreReview` 预审，材料可提交人工审查后再请求人工评审。"
            if not blockers
            else summary
        ),
        human_review_type="delivery-closure-review",
    )
    package["changedFiles"] = [{"path": path} for path in changed]
    package["commits"] = commits
    package["testReports"] = test_reports
    package["pullRequest"] = None
    schemas.validate_schema(schemas.RESULT_SCHEMA, package, "result")
    return package


def write_result_package(repo_root: Path, package: dict[str, Any]) -> None:
    schemas.write_json(paths.resolve_result_path(repo_root, str(package["workflowRunId"])), package)


def close_command(args: argparse.Namespace) -> int:
    repo_root, exit_code = safe_repo_or_stdout(args.repo_root)
    if repo_root is None:
        return int(exit_code)
    try:
        context_rel, context_path = resolve_context_path(repo_root, args.context)
        data = context_helpers.load_context(context_path)
    except RunnerError as error:
        return stdout_blocked_payload(error.code, error.message, [args.context])

    workflow_run_id = str(data["workflowRunId"])
    blockers: list[dict[str, Any]] = []
    gates: list[dict[str, Any]] = []
    artifact_status: dict[str, str] = {}

    try:
        prior_result_path, prior_result, prior_blockers = read_prior_result(repo_root, data)
        blockers.extend(prior_blockers)
        prior_rel, prior_evidence_path = report_path(repo_root, workflow_run_id, "prior-result-evidence.json")
        schemas.write_json(
            prior_evidence_path,
            {
                "workflowRunId": workflow_run_id,
                "status": "blocked" if prior_result is None else "passed",
                "priorResultPath": prior_result_path,
                "blockers": prior_blockers,
            },
        )
        artifact_status["prior-result-evidence"] = "written"
        asset_gate, asset_blockers, asset_report = asset_boundary.evaluate_planned_writes(
            data,
            allow_requirement_write_override=False,
        )
        blockers.extend(asset_blockers)
        asset_rel, asset_path = report_path(repo_root, workflow_run_id, "asset-boundary-gate.json")
        asset_gate["reportPath"] = asset_rel
        schemas.write_json(asset_path, asset_report)
        gates.append(asset_gate)

        if prior_result is None or prior_result_path is None:
            gate_rel, gate_path = report_path(repo_root, workflow_run_id, "closure-gate.json")
            gate = quality_gate("delivery-closure", "blocked", gate_rel, "prior result missing or untrusted")
            schemas.write_json(gate_path, {"gate": gate, "blockers": blockers})
            gates.append(gate)
            artifact_status["closure-gate"] = "blocked"
            _, blockers_path = report_path(repo_root, workflow_run_id, "blockers.json")
            schemas.write_json(blockers_path, {"blockers": blockers})
            package = make_result_package(
                context=data,
                context_rel=context_rel,
                status="FAILED_BLOCKED",
                gates=gates,
                blockers=blockers,
                artifact_status=artifact_status,
                summary="delivery closure blocked because prior result is missing or untrusted.",
                changed=[],
                commits=[],
                test_reports=[],
            )
            write_result_package(repo_root, package)
            return 1

        evidence, evidence_blockers, feature_attr, defect_attr, changed = evidence_and_blockers(repo_root, data, prior_result, prior_result_path)
        blockers.extend(evidence_blockers)
        quality_rel, quality_path = report_path(repo_root, workflow_run_id, "quality-gate-evidence.json")
        schemas.write_json(
            quality_path,
            {
                "workflowRunId": workflow_run_id,
                "status": "blocked" if any(item.get("code") == "QUALITY_GATE_FAILED" for item in blockers) else "passed",
                "qualityGates": prior_result.get("qualityGates", []),
            },
        )
        artifact_status["quality-gate-evidence"] = "written"
        test_rel, test_path = report_path(repo_root, workflow_run_id, "test-report-evidence.json")
        schemas.write_json(
            test_path,
            {
                "workflowRunId": workflow_run_id,
                "status": "blocked" if any(item.get("kind") == "test-report" and item.get("status") != "present" for item in evidence) else "passed",
                "testReports": [item for item in evidence if item.get("kind") == "test-report"],
            },
        )
        artifact_status["test-report-evidence"] = "written"
        spec_rel, spec_path = report_path(repo_root, workflow_run_id, "spec-compliance-evidence.json")
        schemas.write_json(
            spec_path,
            {
                "workflowRunId": workflow_run_id,
                "status": "blocked" if any(item.get("kind") == "spec-compliance" and item.get("status") != "present" for item in evidence) else "passed",
                "specCompliance": [item for item in evidence if item.get("kind") == "spec-compliance"],
            },
        )
        artifact_status["spec-compliance-evidence"] = "written"
        attribution_rel, attribution_path = report_path(repo_root, workflow_run_id, "change-attribution-evidence.json")
        schemas.write_json(
            attribution_path,
            {
                "workflowRunId": workflow_run_id,
                "status": "blocked" if any(item.get("message") == "变更文件缺少 feature 或 defect 归属" for item in blockers) else "passed",
                "changedFiles": changed,
                "featureAttribution": feature_attr,
                "defectAttribution": defect_attr,
            },
        )
        artifact_status["change-attribution-evidence"] = "written"
        commits = git_commit_metadata(repo_root)
        test_reports = [
            {"path": item["path"]}
            for item in evidence
            if item.get("kind") == "test-report" and isinstance(item.get("path"), str) and str(item["path"]).startswith(".nucleus/tests/")
        ]

        candidate = build_candidate(data, context_rel, prior_result_path, evidence, blockers, feature_attr, defect_attr)
        schemas.validate_schema(CANDIDATE_SCHEMA, candidate, "delivery-closure-candidate")
        candidate_rel, candidate_path = report_path(repo_root, workflow_run_id, "delivery-closure-candidate.json")
        schemas.write_json(candidate_path, candidate)
        md_rel, md_path = report_path(repo_root, workflow_run_id, "delivery-closure-candidate.md")
        write_text(md_path, build_markdown(candidate))
        draft_rel, draft_path = report_path(repo_root, workflow_run_id, "pr-mr-description-draft.md")
        write_text(draft_path, build_pr_draft(candidate, changed))
        artifact_status["delivery-closure-candidate-json"] = "written"
        artifact_status["delivery-closure-candidate-md"] = "written"
        artifact_status["pr-mr-description-draft"] = "written"

        gate_rel, gate_path = report_path(repo_root, workflow_run_id, "closure-gate.json")
        status = "blocked" if blockers else "passed"
        gate = quality_gate(
            "delivery-closure",
            status,
            gate_rel,
            "closure evidence blocked"
            if blockers
            else "closure candidate schema passed; subagentPreReview must conclude 材料可提交人工审查 before human review",
        )
        schemas.write_json(
            gate_path,
            {
                "gate": gate,
                "artifacts": [prior_rel, quality_rel, test_rel, spec_rel, attribution_rel, candidate_rel, md_rel, draft_rel],
                "blockers": blockers,
            },
        )
        gates.append(gate)
        artifact_status["closure-gate"] = status
        if blockers:
            _, blockers_path = report_path(repo_root, workflow_run_id, "blockers.json")
            schemas.write_json(blockers_path, {"blockers": blockers})

        package = make_result_package(
            context=data,
            context_rel=context_rel,
            status="FAILED_BLOCKED" if blockers else "NEEDS_HUMAN_REVIEW",
            gates=gates,
            blockers=blockers,
            artifact_status=artifact_status,
            summary="delivery closure has missing evidence blockers."
            if blockers
            else "delivery closure candidate and PR/MR draft generated; `delivery-closure-review.subagentPreReview` must conclude 材料可提交人工审查 before human review.",
            changed=changed,
            commits=commits,
            test_reports=test_reports,
        )
        write_result_package(repo_root, package)
        return 1 if blockers else 0
    except RunnerError as error:
        mapped = blocker(error.code, error.message, [context_rel])
        gate_rel, gate_path = report_path(repo_root, workflow_run_id, "closure-gate.json")
        gate = quality_gate("delivery-closure", "blocked", gate_rel, error.message)
        schemas.write_json(gate_path, {"gate": gate, "blockers": [mapped]})
        package = make_result_package(
            context=data,
            context_rel=context_rel,
            status="FAILED_BLOCKED",
            gates=[*gates, gate],
            blockers=[mapped],
            artifact_status={**artifact_status, "closure-gate": "blocked"},
            summary="delivery closure blocked by runtime validation.",
            changed=[],
            commits=[],
            test_reports=[],
        )
        write_result_package(repo_root, package)
        return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate candidate-only delivery closure artifacts.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    close = subparsers.add_parser("close", help="Generate delivery closure candidate and result package.")
    close.add_argument("--repo-root", required=True)
    close.add_argument("--context", required=True)
    close.set_defaults(func=close_command)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
