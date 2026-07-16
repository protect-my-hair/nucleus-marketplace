#!/usr/bin/env python3
"""baseline defect intake quality and RCA candidate runtime for packaged Nucleus Skills."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any


SKILLS_ROOT = Path(__file__).resolve().parents[2]
SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILLS_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILLS_ROOT))

from _shared.nucleus_runtime import context as context_helpers, paths, schemas  # noqa: E402
from _shared.nucleus_runtime.blockers import RunnerError, make_blocker  # noqa: E402


CANDIDATE_SCHEMA = SKILL_ROOT / "assets" / "Nucleus-defect-rca-candidate.schema.json"
LEGACY_PREFIXES = (".autocode/", ".claude/notepads/", "docs/bugfix/")
WRITE_BOUNDARY_CODE = "RUNNER_WRITE_BOUNDARY_VIOLATION"
FORBIDDEN_ACTIONS = {
    "create-pr",
    "push-branch",
    "write-requirement-artifacts",
    "create-defect",
    "close-defect",
    "run-regression",
    "commit",
    "git commit",
}
NON_FACTS = [
    "This candidate requires `rca-review.subagentPreReview`; 材料可提交人工审查后 human review may confirm root cause.",
    "This candidate does not modify source code or tests.",
    "This candidate does not create, close, or update PMS defects.",
    "This candidate does not create PR/MR, commit, push, run regression, or mark the defect fixed.",
]


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def blocker(code: str, message: str, evidence: list[str], owner_role: str = "developer") -> dict[str, Any]:
    return make_blocker(
        code=code,
        message=message,
        impact="缺陷受理质量或 RCA candidate 证据不可信，workflow 必须阻塞。",
        evidence=evidence,
        recovery="修复 context、证据路径、plannedWrites 或 session binding 后重新运行 defect-intake-rca。",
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


def canonical_relative(path_value: str) -> str:
    relative = PurePosixPath(path_value.removeprefix("./"))
    if relative.is_absolute() or ".." in relative.parts:
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"路径必须是安全相对路径: {path_value}")
    text = PurePosixPath(*relative.parts).as_posix()
    if any(text == prefix.rstrip("/") or text.startswith(prefix) for prefix in LEGACY_PREFIXES):
        raise RunnerError("LEGACY_PATH_RISK", f"路径命中 legacy risk path: {text}")
    return text


def resolve_safe_relative(repo_root: Path, path_value: str) -> tuple[str, Path]:
    text = canonical_relative(path_value)
    path = repo_root.joinpath(*PurePosixPath(text).parts)
    if not path.resolve().is_relative_to(repo_root.resolve()):
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"路径解析后越界 repo root: {text}")
    return text, path


def resolve_defect_artifact_path(repo_root: Path, workflow_run_id: str, path_value: str) -> tuple[str, Path]:
    path_text, path = resolve_safe_relative(repo_root, path_value)
    if (
        path_text.startswith("docs/requirement/") and "/defects/" in path_text
        or path_text.startswith(f".nucleus/runs/{workflow_run_id}/defects/")
        or path_text.startswith(".nucleus/tests/")
    ):
        return path_text, path
    raise RunnerError(
        "COMMAND_POLICY_VIOLATION",
        "defect context artifact 只允许 docs/requirement/**/defects/**、当前 .nucleus/runs/<workflowRunId>/defects/** 或 .nucleus/tests/**",
    )


def validate_planned_write_physical_path(repo_root: Path, workflow_run_id: str, path_value: str) -> str:
    path_text, _ = resolve_safe_relative(repo_root, path_value)
    allowed_prefix = f".nucleus/runs/{workflow_run_id}/defects/"
    allowed_result = f".nucleus/runs/{workflow_run_id}/result.json"
    if not (path_text == allowed_result or path_text.startswith(allowed_prefix)):
        raise RunnerError(
            "COMMAND_POLICY_VIOLATION",
            "plannedWrites.physicalPath 只允许当前 workflowRunId 的 defects/** 与 result.json",
        )
    return path_text


def resolve_run_write_path(repo_root: Path, workflow_run_id: str, path_value: str) -> tuple[str, Path]:
    try:
        return resolve_safe_relative(repo_root, path_value)
    except RunnerError as error:
        raise RunnerError(WRITE_BOUNDARY_CODE, error.message) from None


def defect_report_path(repo_root: Path, workflow_run_id: str, filename: str) -> tuple[str, Path]:
    rel = f".nucleus/runs/{workflow_run_id}/defects/{filename}"
    return resolve_run_write_path(repo_root, workflow_run_id, rel)


def result_path(repo_root: Path, workflow_run_id: str) -> tuple[str, Path]:
    return resolve_run_write_path(repo_root, workflow_run_id, f".nucleus/runs/{workflow_run_id}/result.json")


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def load_context(repo_root: Path, context_arg: str) -> tuple[str, Path, dict[str, Any]]:
    context_rel, context_path = resolve_context_path(repo_root, context_arg)
    data = context_helpers.load_context(context_path)
    workflow_run_id = str(data.get("workflowRunId", ""))
    expected = f".nucleus/context/{workflow_run_id}.json"
    if context_rel != expected:
        raise RunnerError("SCHEMA_VALIDATION_FAILED", f"context path 必须是 {expected}: {context_rel}")
    return context_rel, context_path, data


def validate_context_core(repo_root: Path, context: dict[str, Any]) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    workflow = context.get("workflow") if isinstance(context.get("workflow"), dict) else {}
    defect = context.get("defect") if isinstance(context.get("defect"), dict) else {}
    constraints = context.get("constraints") if isinstance(context.get("constraints"), dict) else {}
    workflow_run_id = str(context.get("workflowRunId", ""))

    if workflow.get("workflowId") != "defect-intake-rca":
        blockers.append(blocker("SCHEMA_VALIDATION_FAILED", "workflow.workflowId 必须是 defect-intake-rca", ["workflow.workflowId"]))
    if workflow.get("workflowStep") not in {"intake-quality", "rca"}:
        blockers.append(blocker("SCHEMA_VALIDATION_FAILED", "workflow.workflowStep 必须是 intake-quality 或 rca", ["workflow.workflowStep"]))
    if not defect.get("defectId"):
        blockers.append(blocker("SCHEMA_VALIDATION_FAILED", "缺陷类 workflow 必须包含 defect.defectId", ["defect.defectId"]))
    if not defect.get("stage"):
        blockers.append(blocker("SCHEMA_VALIDATION_FAILED", "缺陷类 workflow 必须包含 defect.stage", ["defect.stage"]))
    elif defect.get("stage") not in {"intake-quality", "rca"}:
        blockers.append(blocker("SCHEMA_VALIDATION_FAILED", "defect.stage 只允许 intake-quality 或 rca", [str(defect.get("stage"))]))
    elif workflow.get("workflowStep") in {"intake-quality", "rca"} and defect.get("stage") != workflow.get("workflowStep"):
        blockers.append(blocker("SCHEMA_VALIDATION_FAILED", "workflow.workflowStep 必须与 defect.stage 一致", [f"workflow.workflowStep={workflow.get('workflowStep')}", f"defect.stage={defect.get('stage')}"]))
    if not defect.get("dir"):
        blockers.append(blocker("SCHEMA_VALIDATION_FAILED", "缺陷类 workflow 必须包含 defect.dir", ["defect.dir"]))
    if constraints.get("errorPolicy") != "ALERT_AND_BLOCK":
        blockers.append(blocker("SCHEMA_VALIDATION_FAILED", "constraints.errorPolicy 必须是 ALERT_AND_BLOCK", ["constraints.errorPolicy"]))

    for key in ("allowRequirementWrite", "allowDefectCreation", "allowPrCreation"):
        if constraints.get(key) is True:
            blockers.append(blocker("COMMAND_POLICY_VIOLATION", f"defect intake workflow baseline 不允许 {key}=true", [f"constraints.{key}"]))

    allowed_actions = workflow.get("allowedActions", [])
    if isinstance(allowed_actions, list):
        for action in sorted(FORBIDDEN_ACTIONS & {str(item) for item in allowed_actions}):
            blockers.append(blocker("COMMAND_POLICY_VIOLATION", f"defect intake workflow baseline 不允许 workflow.allowedActions 包含 {action}", [action]))

    for item in context.get("plannedWrites", []):
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            blockers.append(blocker("COMMAND_POLICY_VIOLATION", "plannedWrites item 必须包含 path", ["plannedWrites"]))
            continue
        path_value = item["path"]
        try:
            path_text = canonical_relative(path_value)
        except RunnerError as error:
            blockers.append(blocker(error.code, error.message, [path_value]))
            continue
        physical = item.get("physicalPath")
        if isinstance(physical, str):
            try:
                validate_planned_write_physical_path(repo_root, workflow_run_id, physical)
            except RunnerError as error:
                blockers.append(blocker(error.code, error.message, [physical]))
        allowed_prefix = f".nucleus/runs/{workflow_run_id}/defects/"
        allowed_result = f".nucleus/runs/{workflow_run_id}/result.json"
        if not (path_text == allowed_result or path_text.startswith(allowed_prefix)):
            blockers.append(blocker("COMMAND_POLICY_VIOLATION", "defect intake workflow baseline plannedWrites 只允许 defects/** 与 result.json", [path_text]))

    return blockers


def feature_path(context: dict[str, Any]) -> tuple[str | None, list[dict[str, Any]]]:
    try:
        primary = context_helpers.get_single_primary_feature(context)
    except RunnerError as error:
        return None, [blocker("RELATED_ASSET_MISSING", error.message, ["features"])]
    path = primary.get("featurePath")
    if not isinstance(path, str):
        return None, [blocker("RELATED_ASSET_MISSING", "primary feature 缺 featurePath", ["features[role=primary].featurePath"])]
    try:
        text = canonical_relative(path)
    except RunnerError as error:
        return None, [blocker(error.code, error.message, [path])]
    if not (text.startswith("docs/features/") and text.endswith("/feature.md")):
        return None, [blocker("RELATED_ASSET_MISSING", "primary featurePath 必须指向 docs/features/**/feature.md", [text])]
    return text, []


def read_feature_doc(repo_root: Path, path_value: str | None) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    if not path_value:
        return None, []
    _, path = resolve_safe_relative(repo_root, path_value)
    if not path.is_file():
        return None, [blocker("RELATED_ASSET_MISSING", "primary feature doc 不存在", [path_value])]
    text = path.read_text(encoding="utf-8", errors="replace")
    first_heading = next((line.strip() for line in text.splitlines() if line.strip().startswith("#")), "")
    return {
        "path": path_value,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "bytes": path.stat().st_size,
        "summary": first_heading or "feature doc present",
    }, []


def evidence_type_for_artifact(item: dict[str, Any], path: Path) -> str | None:
    kind = str(item.get("kind", ""))
    if kind == "defect-repro":
        return "reproduction"
    if kind == "defect-context":
        marker = str(item.get("evidenceType") or item.get("artifactRole") or "").lower()
        if marker in {"reproduction", "repro"}:
            return "reproduction"
        try:
            text = path.read_text(encoding="utf-8", errors="replace").lower()
        except OSError:
            text = ""
        return "reproduction" if "repro" in text or "复现" in text else "other"
    if kind == "defect-log":
        return "log"
    if kind == "defect-failing-test":
        return "failing-test"
    if kind in {"test-report", "failed-test-report"}:
        return "failed-test-report"
    if kind == "defect-screenshot":
        return "screenshot"
    if kind == "defect-environment":
        return "environment"
    if kind == "historical-session":
        return "historical-session"
    return None


def summarize_artifact(path: Path) -> str:
    try:
        if path.suffix == ".json":
            data = schemas.load_json(path)
            if isinstance(data, dict):
                for key in ("summary", "message", "status"):
                    if data.get(key):
                        return str(data[key])[:240]
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip():
                return line.strip()[:240]
    except Exception:  # noqa: BLE001 - artifact summary must not hide presence metadata.
        return "artifact present; summary unavailable"
    return "artifact present"


def read_artifacts(repo_root: Path, context: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, str]]:
    blockers: list[dict[str, Any]] = []
    artifacts: list[dict[str, Any]] = []
    required = {"reproduction": "missing", "diagnosticEvidence": "missing"}

    for item in context.get("inputArtifacts", []):
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind", ""))
        if kind not in {
            "defect-context",
            "defect-repro",
            "defect-log",
            "defect-failing-test",
            "test-report",
            "failed-test-report",
            "defect-screenshot",
            "defect-environment",
            "historical-session",
        }:
            continue
        path_value = item.get("path")
        if not isinstance(path_value, str):
            blockers.append(blocker("SCHEMA_VALIDATION_FAILED", "inputArtifacts.path 必须是 string", [kind]))
            continue
        if item.get("readPolicy") != "read-only":
            blockers.append(blocker("COMMAND_POLICY_VIOLATION", "defect inputArtifacts 必须 readPolicy=read-only", [path_value]))
        try:
            path_text, path = resolve_defect_artifact_path(repo_root, str(context.get("workflowRunId", "")), path_value)
        except RunnerError as error:
            blockers.append(blocker(error.code, error.message, [path_value]))
            continue
        exists = path.is_file()
        if item.get("required") is True and not exists:
            blockers.append(blocker("RELATED_ASSET_MISSING", "required defect artifact 不存在", [path_text]))
        evidence_type = evidence_type_for_artifact(item, path) if exists else ("other" if kind == "defect-context" else None)
        if exists and kind in {"test-report", "failed-test-report"}:
            try:
                status = schemas.load_json(path).get("status")
            except Exception:  # noqa: BLE001
                status = None
            if status not in {"failed", "blocked"}:
                evidence_type = "other"
        if evidence_type == "reproduction":
            required["reproduction"] = "present"
        if evidence_type in {"log", "failing-test", "failed-test-report"}:
            required["diagnosticEvidence"] = "present"
        artifacts.append(
            {
                "kind": kind,
                "path": path_text,
                "required": bool(item.get("required")),
                "readPolicy": "read-only",
                "exists": exists,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest() if exists else None,
                "bytes": path.stat().st_size if exists else None,
                "summary": summarize_artifact(path) if exists else "missing",
                "evidenceType": evidence_type or "other",
                "sensitiveDataPolicy": str(item.get("sensitiveDataPolicy") or "unknown"),
            }
        )

    supplemental = context.get("defect", {}).get("contextArtifacts", []) if isinstance(context.get("defect"), dict) else []
    for path_value in supplemental:
        if not isinstance(path_value, str):
            continue
        if any(item.get("path") == path_value for item in artifacts):
            continue
        try:
            path_text, path = resolve_defect_artifact_path(repo_root, str(context.get("workflowRunId", "")), path_value)
        except RunnerError as error:
            blockers.append(blocker(error.code, error.message, [path_value]))
            continue
        artifacts.append(
            {
                "kind": "defect-context-supplemental",
                "path": path_text,
                "required": False,
                "readPolicy": "read-only",
                "exists": path.is_file(),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None,
                "bytes": path.stat().st_size if path.is_file() else None,
                "summary": summarize_artifact(path) if path.is_file() else "missing",
                "evidenceType": "other",
                "sensitiveDataPolicy": "unknown",
            }
        )

    if required["reproduction"] != "present":
        blockers.append(blocker("HUMAN_APPROVAL_REQUIRED", "缺少结构化 reproduction evidence", ["context.inputArtifacts"], "tester"))
    if required["diagnosticEvidence"] != "present":
        blockers.append(blocker("HUMAN_APPROVAL_REQUIRED", "缺少 log / failing-test / failed test report", ["context.inputArtifacts"], "tester"))
    return artifacts, blockers, required


def session_binding(context: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    workflow = context.get("workflow") if isinstance(context.get("workflow"), dict) else {}
    constraints = context.get("constraints") if isinstance(context.get("constraints"), dict) else {}
    provided = context.get("sessionBinding") if isinstance(context.get("sessionBinding"), dict) else {}
    status = provided.get("bindingStatus")
    if status not in {"available", "unavailable", "notRequired"}:
        status = "notRequired" if context.get("mode") in {"standalone-assistant", "local-manual"} else "unavailable"
    data = {
        "provider": str(provided.get("provider") or context.get("provider") or "unknown"),
        "workflowStep": str(provided.get("workflowStep") or workflow.get("workflowStep") or "rca"),
        "bindingStatus": status,
        "nativeSessionId": provided.get("nativeSessionId"),
        "nativeVersion": provided.get("nativeVersion"),
        "transcriptPath": provided.get("transcriptPath"),
        "transcriptSha256": provided.get("transcriptSha256"),
        "eventFormatVersion": provided.get("eventFormatVersion"),
        "isCompleted": bool(provided.get("isCompleted", False)),
        "unavailableReason": provided.get("unavailableReason"),
        "notRequiredReason": provided.get("notRequiredReason"),
    }
    if status == "unavailable" and not data["unavailableReason"]:
        data["unavailableReason"] = "session binding workflow 才采集真实 native session binding。"
    if status == "notRequired" and not data["notRequiredReason"]:
        data["notRequiredReason"] = "standalone/local defect intake workflow baseline 不要求真实 native session binding。"

    blockers: list[dict[str, Any]] = []
    if context.get("mode") == "pms-driven" and constraints.get("sessionBindingRequired") is True and status == "unavailable":
        blockers.append(blocker("SESSION_BINDING_MISSING", "pms-driven 且要求 session binding 时 unavailable 必须阻塞", ["sessionBinding.bindingStatus"]))
    return data, blockers


def quality_gates(workflow_run_id: str, status: str, blockers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    passed = "passed" if status == "NEEDS_HUMAN_REVIEW" else "blocked"
    gate_names = [
        ("context-validation", f".nucleus/runs/{workflow_run_id}/defects/defect-context-gate.json"),
        ("asset-boundary", f".nucleus/runs/{workflow_run_id}/defects/asset-boundary-gate.json"),
        ("defect-context-validation", f".nucleus/runs/{workflow_run_id}/defects/defect-context-gate.json"),
        ("session-binding-shape", f".nucleus/runs/{workflow_run_id}/defects/session-binding-report.json"),
        ("defect-intake-quality", f".nucleus/runs/{workflow_run_id}/defects/intake-quality.json"),
        ("rca-review-required", f".nucleus/runs/{workflow_run_id}/defects/review-checklist.md"),
        ("result-package", f".nucleus/runs/{workflow_run_id}/result.json"),
    ]
    gates = []
    for name, report_path in gate_names:
        gate_status = passed
        if name == "rca-review-required" and status == "NEEDS_HUMAN_REVIEW":
            gate_status = "pending"
        if blockers and name in {"context-validation", "asset-boundary", "defect-context-validation", "session-binding-shape", "defect-intake-quality"}:
            gate_status = "blocked"
        gates.append(
            {
                "name": name,
                "status": gate_status,
                "command": None,
                "reportPath": report_path,
                "summary": "passed" if gate_status == "passed" else "blocked",
                "blocking": name != "rca-review-required",
                "critical": name != "rca-review-required",
                "approvalFactId": None,
            }
        )
    return gates


def build_intake_quality(required: dict[str, str], feature_doc: dict[str, Any] | None, blockers: list[dict[str, Any]]) -> dict[str, Any]:
    status = "blocked" if blockers else "complete"
    return {
        "status": status,
        "score": 2 if blockers else 4,
        "requiredEvidence": {
            "defectId": "present",
            "stage": "present",
            "reproduction": required.get("reproduction", "missing"),
            "diagnosticEvidence": required.get("diagnosticEvidence", "missing"),
            "featurePath": "present",
            "featureDoc": "present" if feature_doc else "missing",
        },
        "blockingGaps": [
            {"code": item["code"], "message": item["message"], "evidence": item["evidence"]}
            for item in blockers
        ],
        "nonBlockingGaps": [
            {
                "kind": "code-facts",
                "message": "defect intake workflow baseline 未接入 code facts；RCA 需要先按 `rca-review.subagentPreReview` 预审，材料可提交人工审查后再请求人工 review。",
            }
        ],
    }


def build_candidate(
    context: dict[str, Any],
    context_rel: str,
    feature: str,
    artifacts: list[dict[str, Any]],
    intake_quality: dict[str, Any],
    session: dict[str, Any],
) -> dict[str, Any]:
    workflow_run_id = str(context["workflowRunId"])
    defect = context["defect"]
    support = next((item for item in artifacts if item.get("evidenceType") in {"log", "failing-test", "failed-test-report"}), artifacts[0])
    return {
        "schemaVersion": "nucleus.defect-rca-candidate.v1",
        "workflowRunId": workflow_run_id,
        "candidateOnly": True,
        "reviewRequired": True,
        "sourceContextPath": context_rel,
        "candidatePath": f".nucleus/runs/{workflow_run_id}/defects/rca-candidate.json",
        "defectId": defect["defectId"],
        "stage": defect["stage"],
        "featurePath": feature,
        "sourceDefectContextArtifacts": artifacts,
        "intakeQuality": intake_quality,
        "rcaHypotheses": [
            {
                "id": "H1",
                "title": f"{support.get('summary', '缺陷证据')} 指向待确认根因",
                "claim": "候选假设：显式缺陷证据指向相关功能路径存在异常，需后续 code facts 和 `rca-review.subagentPreReview` 预审；材料可提交人工审查后再请求人工 review 确认。",
                "confidence": "low",
                "supportingEvidence": [
                    {
                        "artifactPath": support["path"],
                        "excerpt": str(support.get("summary") or "supporting evidence")[:240],
                        "evidenceType": support.get("evidenceType", "other"),
                    }
                ],
                "contradictingEvidence": [],
                "verificationPlan": [
                    "先按 `rca-review.subagentPreReview` 预审 reproduction 与 diagnostic evidence 是否充分；材料可提交人工审查后再请求人工 review。",
                    "code-facts and guard workflows 接入 code facts、impact 和 worktree gate 后再进入 defect-fix。",
                ],
                "nextWorkflowCandidate": "defect-fix",
                "status": "candidate",
            }
        ],
        "evidenceGaps": [
            {
                "kind": "code-facts",
                "message": "defect intake workflow baseline 未采集代码事实，不能确认根因。",
                "expectedArtifactPath": f".nucleus/runs/{workflow_run_id}/defects/code-facts-gap.json",
            }
        ],
        "reviewChecklist": [
            "确认 defectId/stage 与 PMS 缺陷一致。",
            "确认 reproduction evidence 可执行。",
            "确认 log/failing-test/failed report 能稳定支持 RCA candidate。",
            "确认 hypothesis 是否有足够 evidence。",
            "决定是否进入后续 defect-fix workflow。",
            "经 rca-review.subagentPreReview 预审且材料可提交人工审查后，确认是否需要 code-facts evidence workflow code facts 或 worktree provider guard workflow impact/worktree/provider。",
        ],
        "sessionBinding": session,
        "nonFacts": NON_FACTS,
    }


def build_result(
    context: dict[str, Any],
    context_rel: str,
    status: str,
    session: dict[str, Any],
    blockers: list[dict[str, Any]],
    artifacts: list[dict[str, Any]],
    candidate_written: bool,
    defect_artifacts_written: bool = True,
) -> dict[str, Any]:
    workflow_run_id = str(context["workflowRunId"])
    workflow = context.get("workflow", {})
    workspace = context.get("workspace", {})
    defect = context.get("defect", {})
    changed = []
    if defect_artifacts_written:
        changed.extend(
            [
                {"path": f".nucleus/runs/{workflow_run_id}/defects/defect-context-gate.json", "assetKind": "run-artifact", "requiresReview": True},
                {"path": f".nucleus/runs/{workflow_run_id}/defects/asset-boundary-gate.json", "assetKind": "run-artifact", "requiresReview": True},
                {"path": f".nucleus/runs/{workflow_run_id}/defects/session-binding-report.json", "assetKind": "run-artifact", "requiresReview": True},
                {"path": f".nucleus/runs/{workflow_run_id}/defects/intake-quality.json", "assetKind": "run-artifact", "requiresReview": True},
                {"path": f".nucleus/runs/{workflow_run_id}/defects/intake-quality.md", "assetKind": "run-artifact", "requiresReview": True},
            ]
        )
    if blockers and defect_artifacts_written:
        changed.append({"path": f".nucleus/runs/{workflow_run_id}/defects/blockers.json", "assetKind": "run-artifact", "requiresReview": True})
    if candidate_written:
        changed.extend(
            [
                {"path": f".nucleus/runs/{workflow_run_id}/defects/rca-candidate.json", "assetKind": "run-artifact", "requiresReview": True},
                {"path": f".nucleus/runs/{workflow_run_id}/defects/rca-candidate.md", "assetKind": "run-artifact", "requiresReview": True},
                {"path": f".nucleus/runs/{workflow_run_id}/defects/review-checklist.md", "assetKind": "run-artifact", "requiresReview": True},
            ]
        )
    changed.append({"path": f".nucleus/runs/{workflow_run_id}/result.json", "assetKind": "result-package", "requiresReview": False})
    return {
        "schemaVersion": "nucleus.result.v1",
        "workflowRunId": workflow_run_id,
        "contextPath": context_rel,
        "status": status,
        "errorPolicy": "ALERT_AND_BLOCK",
        "startedAt": now_iso(),
        "finishedAt": now_iso(),
        "workflow": {"workflowId": workflow.get("workflowId"), "workflowStep": workflow.get("workflowStep"), "pmsState": workflow.get("pmsState")},
        "workspace": {
            "projectRoot": workspace.get("projectRoot"),
            "worktreeRoot": workspace.get("worktreeRoot"),
            "branch": workspace.get("branch"),
            "baseBranch": workspace.get("baseBranch"),
        },
        "sessionBinding": session,
        "changedFiles": changed,
        "featureChanges": [],
        "requirementArtifactsRead": [item["path"] for item in artifacts if item["path"].startswith("docs/requirement/")],
        "requirementArtifactsWritten": [],
        "defectArtifacts": [
            {
                "defectId": defect.get("defectId"),
                "stage": defect.get("stage"),
                "path": f".nucleus/runs/{workflow_run_id}/defects/rca-candidate.json",
                "artifactKind": "rca-candidate",
                "candidateOnly": True,
                "reviewRequired": True,
            }
        ]
        if candidate_written
        else [],
        "testReports": [{"path": item["path"]} for item in artifacts if item["path"].startswith(".nucleus/tests/")],
        "qualityGates": quality_gates(workflow_run_id, status, blockers),
        "humanApprovalFacts": [],
        "commits": [],
        "pullRequest": None,
        "humanReview": {
            "required": True,
            "reviewType": "defect-confirmation",
            "reviewerRoles": ["developer", "tester"],
            "reason": (
                "RCA candidate requires `rca-review.subagentPreReview`; 材料可提交人工审查后再请求人工 review。"
                if candidate_written
                else "Blocked defect context requires human completion."
            ),
        },
        "blockers": blockers,
        "runState": {
            "currentStep": "defect-rca-review-gate" if candidate_written else first_blocked_step(blockers),
            "artifactStatus": {
                "defect-context-gate": "written" if defect_artifacts_written else "not-written",
                "intake-quality": "written" if defect_artifacts_written else "not-written",
                "rca-candidate": "written" if candidate_written else "not-written",
                "result-package": "written",
            },
            "blockedHistory": [{"code": item["code"], "message": item["message"]} for item in blockers],
            "resumePolicy": "resume-after-rca-review" if candidate_written else "rerun-defect-intake-after-context-fix",
            "resultPath": f".nucleus/runs/{workflow_run_id}/result.json",
            "previousRunRefs": [],
        },
        "summaryForPms": (
            "RCA candidate generated; `rca-review.subagentPreReview` is required before human review; no fix, regression, PR, or defect state change performed."
            if candidate_written
            else "Defect intake/RCA blocked; no RCA candidate, fix, regression, PR, or defect state change performed."
        ),
        "nextActions": [
            "先按 `rca-review.subagentPreReview` 调度子代理预审 RCA candidate；材料可提交人工审查后，再请求人工 review。",
            "人工 review 通过后，再决定是否进入 defect-fix workflow。",
        ]
        if candidate_written
        else ["补齐缺陷 context 或证据后重新运行 defect-intake-rca。"],
    }


def first_blocked_step(blockers: list[dict[str, Any]]) -> str:
    if not blockers:
        return "defect-rca-review-gate"
    code = blockers[0].get("code")
    if code == "SESSION_BINDING_MISSING":
        return "session-binding-shape"
    if code in {"COMMAND_POLICY_VIOLATION", "LEGACY_PATH_RISK"}:
        return "asset-boundary-check"
    return "defect-context-read"


def write_outputs(
    repo_root: Path,
    context: dict[str, Any],
    context_rel: str,
    feature: str | None,
    artifacts: list[dict[str, Any]],
    required: dict[str, str],
    session: dict[str, Any],
    blockers: list[dict[str, Any]],
    candidate_output: str | None,
) -> int:
    workflow_run_id = str(context["workflowRunId"])
    candidate_rel = f".nucleus/runs/{workflow_run_id}/defects/rca-candidate.json"
    if candidate_output:
        output_path = Path(candidate_output)
        output_rel = relative_to_repo(repo_root, output_path if output_path.is_absolute() else (Path.cwd() / output_path))
        if output_rel != candidate_rel:
            blockers.append(blocker("COMMAND_POLICY_VIOLATION", "candidate-output 必须匹配当前 workflowRunId 的 defects/rca-candidate.json", [output_rel]))

    defect_context_gate = {
        "step": "defect-context-validation",
        "status": "blocked" if blockers else "passed",
        "workflowRunId": workflow_run_id,
        "defectId": context.get("defect", {}).get("defectId"),
        "stage": context.get("defect", {}).get("stage"),
        "requiredEvidence": required,
        "blockers": blockers,
    }
    asset_gate = {
        "step": "asset-boundary-check",
        "status": "blocked" if any(item["code"] in {"COMMAND_POLICY_VIOLATION", "LEGACY_PATH_RISK"} for item in blockers) else "passed",
        "allowedWrites": [f".nucleus/runs/{workflow_run_id}/defects/**", f".nucleus/runs/{workflow_run_id}/result.json"],
        "blockers": blockers,
    }
    session_report = {"step": "session-binding-shape", "status": "blocked" if any(item["code"] == "SESSION_BINDING_MISSING" for item in blockers) else "passed", "sessionBinding": session}
    intake_quality = build_intake_quality(required, {"present": True} if feature else None, blockers)

    for filename, data in [
        ("defect-context-gate.json", defect_context_gate),
        ("asset-boundary-gate.json", asset_gate),
        ("session-binding-report.json", session_report),
        ("intake-quality.json", intake_quality),
    ]:
        _, path = defect_report_path(repo_root, workflow_run_id, filename)
        write_json(path, data)
    _, intake_md = defect_report_path(repo_root, workflow_run_id, "intake-quality.md")
    write_text(intake_md, f"# Intake Quality\n\nstatus: {intake_quality['status']}\nscore: {intake_quality['score']}\n")

    candidate_written = False
    if blockers:
        _, blockers_path = defect_report_path(repo_root, workflow_run_id, "blockers.json")
        write_json(blockers_path, {"workflowRunId": workflow_run_id, "blockers": blockers})
    else:
        assert feature is not None
        candidate = build_candidate(context, context_rel, feature, artifacts, intake_quality, session)
        schemas.validate_schema(CANDIDATE_SCHEMA, candidate, "defect-rca-candidate")
        _, candidate_path = defect_report_path(repo_root, workflow_run_id, "rca-candidate.json")
        write_json(candidate_path, candidate)
        _, candidate_md = defect_report_path(repo_root, workflow_run_id, "rca-candidate.md")
        write_text(candidate_md, "# RCA Candidate\n\n" + candidate["rcaHypotheses"][0]["claim"] + "\n")
        _, checklist = defect_report_path(repo_root, workflow_run_id, "review-checklist.md")
        write_text(checklist, "\n".join(f"- {item}" for item in candidate["reviewChecklist"]) + "\n")
        candidate_written = True

    status = "FAILED_BLOCKED" if blockers else "NEEDS_HUMAN_REVIEW"
    result_data = build_result(context, context_rel, status, session, blockers, artifacts, candidate_written)
    schemas.validate_schema(schemas.RESULT_SCHEMA, result_data, "result")
    _, result_file = result_path(repo_root, workflow_run_id)
    write_json(result_file, result_data)
    return 1 if blockers else 0


def write_blocked_result_or_stdout(
    repo_root: Path,
    context: dict[str, Any],
    context_rel: str,
    session: dict[str, Any],
    artifacts: list[dict[str, Any]],
    error: RunnerError,
) -> int:
    code = WRITE_BOUNDARY_CODE if error.code == WRITE_BOUNDARY_CODE else error.code
    blocked = [blocker(code, error.message, [error.message])]
    result_data = build_result(
        context,
        context_rel,
        "FAILED_BLOCKED",
        session,
        blocked,
        artifacts,
        candidate_written=False,
        defect_artifacts_written=False,
    )
    try:
        schemas.validate_schema(schemas.RESULT_SCHEMA, result_data, "result")
        _, result_file = result_path(repo_root, str(context["workflowRunId"]))
        write_json(result_file, result_data)
    except RunnerError as result_error:
        return stdout_blocked_payload(
            WRITE_BOUNDARY_CODE,
            result_error.message,
            [error.message, result_error.message],
        )
    return 1


def analyze(args: argparse.Namespace) -> int:
    repo_root, error_code = safe_repo_or_stdout(args.repo_root)
    if repo_root is None:
        return int(error_code or 2)
    try:
        context_rel, _, context = load_context(repo_root, args.context)
    except RunnerError as error:
        return stdout_blocked_payload(error.code, error.message, [args.context])

    blockers = validate_context_core(repo_root, context)
    feature, feature_blockers = feature_path(context)
    blockers.extend(feature_blockers)
    if feature:
        _, feature_blockers = read_feature_doc(repo_root, feature)
        blockers.extend(feature_blockers)
    artifacts, artifact_blockers, required = read_artifacts(repo_root, context)
    blockers.extend(artifact_blockers)
    session, session_blockers = session_binding(context)
    blockers.extend(session_blockers)

    try:
        return write_outputs(repo_root, context, context_rel, feature, artifacts, required, session, blockers, args.candidate_output)
    except RunnerError as error:
        return write_blocked_result_or_stdout(repo_root, context, context_rel, session, artifacts, error)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Nucleus defect intake/RCA baseline runtime.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    analyze_parser = subparsers.add_parser("analyze")
    analyze_parser.add_argument("--repo-root", required=True)
    analyze_parser.add_argument("--context", required=True)
    analyze_parser.add_argument("--candidate-output", default=None)
    analyze_parser.add_argument("--fail-on-code-facts-gap", action="store_true")
    analyze_parser.set_defaults(func=analyze)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
