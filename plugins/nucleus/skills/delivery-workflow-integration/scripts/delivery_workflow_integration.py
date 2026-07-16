#!/usr/bin/env python3
"""Nucleus V2 approved-write delivery workflow integration finalizer."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

from jsonschema import Draft202012Validator


SCRIPT = Path(__file__).resolve()
SKILL_ROOT = SCRIPT.parents[1]
SKILLS_ROOT = SCRIPT.parents[2]
if str(SKILLS_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILLS_ROOT))

from _shared.nucleus_runtime import blockers, schemas  # noqa: E402
from _shared.nucleus_runtime.blockers import RunnerError  # noqa: E402
from _shared.nucleus_runtime.paths import safe_repo_root  # noqa: E402


MANIFEST_SCHEMA = SKILL_ROOT / "assets" / "Nucleus-delivery-integration-manifest.schema.json"
REPORT_TEMPLATE = SKILL_ROOT / "assets" / "final-evidence-report-template.md"
LEGACY_PREFIXES = (".autocode/", ".claude/notepads/", "docs/bugfix/")

FEATURE_DELIVERY_REQUIRED_STEPS = {
    "feature-development",
    "session-binding",
    "worktree-provider-guard",
    "knowledge-index-verify",
    "architecture-impact-verify",
    "delivery-closure",
}

DEFECT_RCA_DELIVERY_REQUIRED_STEPS = {
    "defect-intake-rca",
    "session-binding",
    "worktree-provider-guard",
    "knowledge-index-verify",
    "architecture-impact-verify",
    "test-generation-execution",
    "delivery-closure",
}

REQUIRED_BY_WORKFLOW = {
    "feature-delivery": FEATURE_DELIVERY_REQUIRED_STEPS,
    "defect-rca-delivery": DEFECT_RCA_DELIVERY_REQUIRED_STEPS,
}

MERGED_ARRAY_FIELDS = (
    "qualityGates",
    "blockers",
    "changedFiles",
    "featureChanges",
    "requirementArtifactsRead",
    "defectArtifacts",
    "testReports",
    "humanApprovalFacts",
)


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        fail("RELATED_ASSET_MISSING", "JSON 文件无法读取", [str(path), str(exc)])
    except json.JSONDecodeError as exc:
        fail("SCHEMA_VALIDATION_FAILED", "JSON 文件无法解析", [str(path), exc.msg])
    raise AssertionError("unreachable")


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def validate_schema(schema_path: Path, data: Any, label: str) -> None:
    errors = sorted(Draft202012Validator(load_json(schema_path)).iter_errors(data), key=lambda error: list(error.path))
    if errors:
        first = errors[0]
        raise RunnerError("SCHEMA_VALIDATION_FAILED", f"{label} schema error at {list(first.path)}: {first.message}")


def blocker(code: str, message: str, evidence: list[str]) -> dict[str, Any]:
    return blockers.make_blocker(
        code=code,
        message=message,
        impact="delivery workflow integration 无法可信完成，必须阻塞；需要人工修复前先按对应 subagentPreReview 预审并确认材料可提交人工审查。",
        evidence=evidence,
        recovery="修复 manifest、step result 或路径边界后重新运行 finalizer。",
        owner_role="developer",
    )


def fail(code: str, message: str, evidence: list[str]) -> None:
    raise RunnerError(code, message if not evidence else f"{message}: {', '.join(evidence)}")


def relative_to_repo(repo_root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        fail("RUNNER_WRITE_BOUNDARY_VIOLATION", "路径解析后越界 repo root", [str(path)])
    raise AssertionError("unreachable")


def check_no_symlink_boundary(repo_root: Path, run_id: str) -> None:
    candidates = [
        repo_root / ".nucleus",
        repo_root / ".nucleus" / "runs",
        repo_root / ".nucleus" / "runs" / run_id,
        repo_root / ".nucleus" / "runs" / run_id / "integration",
        repo_root / ".nucleus" / "tests",
        repo_root / ".nucleus" / "tests" / run_id,
    ]
    for path in candidates:
        if path.is_symlink():
            fail("RUNNER_WRITE_BOUNDARY_VIOLATION", "输出路径不能是 symlink", [path.relative_to(repo_root).as_posix()])


def resolve_existing_input(repo_root: Path, value: str, label: str) -> tuple[str, Path]:
    rel = normalize_allowed_path(value, label, allow_step_result=True)
    path = repo_root / rel
    resolved_repo = repo_root.resolve()
    resolved_path = path.resolve()
    if not resolved_path.is_relative_to(resolved_repo):
        fail("RUNNER_WRITE_BOUNDARY_VIOLATION", f"{label} symlink 解析后越界", [rel])
    if not path.is_file():
        fail("RELATED_ASSET_MISSING", f"{label} 不存在", [rel])
    return rel, path


def normalize_allowed_path(value: str, label: str, *, allow_step_result: bool = False) -> str:
    if not isinstance(value, str) or not value:
        fail("SCHEMA_VALIDATION_FAILED", f"{label} 必须是非空相对路径", [str(value)])
    rel = PurePosixPath(value)
    if rel.is_absolute() or ".." in rel.parts:
        fail("COMMAND_POLICY_VIOLATION", f"{label} 不允许 absolute path 或 ..", [value])
    text = rel.as_posix()
    if text.startswith(LEGACY_PREFIXES):
        fail("LEGACY_PATH_RISK", f"{label} 命中 legacy risk path", [text])
    return text


def require_current_run_path(text: str, run_id: str, label: str) -> None:
    allowed_prefixes = (f".nucleus/runs/{run_id}/", f".nucleus/tests/{run_id}/")
    if not text.startswith(allowed_prefixes):
        fail("COMMAND_POLICY_VIOLATION", f"{label} 必须位于当前 run 路径", [text])


def require_current_run_reference(value: Any, run_id: str, label: str) -> str:
    rel = normalize_allowed_path(str(value), label)
    require_current_run_path(rel, run_id, label)
    return rel


def require_safe_source_reference(value: Any, label: str) -> str:
    return normalize_allowed_path(str(value), label)


def require_step_result_path(text: str, run_id: str) -> None:
    require_current_run_path(text, run_id, "step resultPath")
    prefix = f".nucleus/runs/{run_id}/integration/steps/"
    if not text.startswith(prefix) or not text.endswith("-result.json"):
        fail("COMMAND_POLICY_VIOLATION", "step resultPath 必须是 integration/steps/*-result.json", [text])
    if text == f".nucleus/runs/{run_id}/result.json":
        fail("COMMAND_POLICY_VIOLATION", "step resultPath 不能覆盖最终 result.json", [text])


def validate_manifest_semantics(context: dict[str, Any], manifest: dict[str, Any]) -> None:
    run_id = str(context.get("workflowRunId"))
    if manifest.get("workflowRunId") != run_id:
        fail("COMMAND_POLICY_VIOLATION", "manifest workflowRunId 与 context 不一致", [str(manifest.get("workflowRunId")), run_id])
    if manifest.get("contextPath") != f".nucleus/context/{run_id}.json":
        fail("COMMAND_POLICY_VIOLATION", "manifest contextPath 必须指向当前 context", [str(manifest.get("contextPath"))])
    if manifest.get("mode") != context.get("mode"):
        fail("SCHEMA_VALIDATION_FAILED", "manifest mode 与 context 不一致", [str(manifest.get("mode"))])
    if manifest.get("pmsWriteback", {}).get("attempted") is not False:
        fail("COMMAND_POLICY_VIOLATION", "approved-write 不允许 PMS writeback attempted=true", ["pmsWriteback"])

    workflow_id = str(manifest.get("integrationWorkflowId"))
    required = REQUIRED_BY_WORKFLOW.get(workflow_id)
    if required is None:
        fail("SCHEMA_VALIDATION_FAILED", "未知 integrationWorkflowId", [workflow_id])
    step_ids = [step.get("id") for step in manifest.get("steps", []) if isinstance(step, dict)]
    missing = sorted(required - set(step_ids))
    if missing:
        fail("RELATED_ASSET_MISSING", "manifest 缺少 required step", missing)

    finalization = manifest.get("finalization", {})
    expected = {
        "resultPath": f".nucleus/runs/{run_id}/result.json",
        "evidenceReportPath": f".nucleus/runs/{run_id}/integration/final-evidence-report.json",
        "evidenceReportMdPath": f".nucleus/runs/{run_id}/integration/final-evidence-report.md",
    }
    for key, expected_path in expected.items():
        actual = normalize_allowed_path(str(finalization.get(key)), f"finalization.{key}")
        if actual != expected_path:
            fail("COMMAND_POLICY_VIOLATION", f"finalization.{key} 必须使用固定路径", [actual, expected_path])

    for step in manifest.get("steps", []):
        if not isinstance(step, dict):
            fail("SCHEMA_VALIDATION_FAILED", "manifest steps item 必须是 object", [])
        if step.get("summaryEvidence") is True:
            fail("SCHEMA_VALIDATION_FAILED", "required step 不能是 summary-only evidence", [str(step.get("id"))])
        result_path = normalize_allowed_path(str(step.get("resultPath")), f"{step.get('id')}.resultPath")
        require_step_result_path(result_path, run_id)
        for evidence_path in step.get("evidencePaths", []):
            evidence = normalize_allowed_path(str(evidence_path), f"{step.get('id')}.evidencePaths")
            require_current_run_path(evidence, run_id, "evidence path")


def is_summary_only_result(data: dict[str, Any]) -> bool:
    return (
        bool(data.get("summaryForPms"))
        and not data.get("qualityGates")
        and not data.get("blockers")
        and not data.get("changedFiles")
        and not data.get("testReports")
        and not data.get("defectArtifacts")
    )


def validate_step_result(run_id: str, step_id: str, result_path: str, data: dict[str, Any]) -> None:
    schemas.validate_schema(schemas.RESULT_SCHEMA, data, f"{step_id} result")
    if data.get("workflowRunId") != run_id:
        fail("COMMAND_POLICY_VIOLATION", "step result workflowRunId 与 manifest 不一致", [result_path])
    if is_summary_only_result(data):
        fail("SCHEMA_VALIDATION_FAILED", "step result 不能是 summary-only", [result_path])
    for item in data.get("blockers", []):
        code = item.get("code") if isinstance(item, dict) else None
        if code not in blockers.REGISTERED_BLOCKER_CODES:
            fail("SCHEMA_VALIDATION_FAILED", "step result 包含未知 blocker code", [result_path, str(code)])
    if data.get("requirementArtifactsWritten"):
        fail("COMMAND_POLICY_VIOLATION", "integration 不接受 prior result 写入 docs/requirement/**", [result_path])
    if data.get("pullRequest"):
        fail("COMMAND_POLICY_VIOLATION", "integration 不接受 prior result 声称 PR/MR 已创建", [result_path])
    if data.get("pmsWriteback") or data.get("pmsCallback") or data.get("resultPackagePatch"):
        fail("COMMAND_POLICY_VIOLATION", "integration 不合并 PMS callback 或 resultPackagePatch", [result_path])
    for key in ("rawTranscript", "messages", "transcriptBody", "jsonlEvents"):
        if key in data:
            fail("COMMAND_POLICY_VIOLATION", "integration 不接受 raw transcript/messages", [result_path])
    validate_mergeable_paths(run_id, step_id, result_path, data)


def validate_mergeable_paths(run_id: str, step_id: str, result_path: str, data: dict[str, Any]) -> None:
    label = f"{step_id} result {result_path}"
    for item in data.get("changedFiles", []):
        if isinstance(item, dict) and item.get("path") is not None:
            require_safe_source_reference(item["path"], f"{label}.changedFiles.path")
    for item in data.get("featureChanges", []):
        if isinstance(item, dict):
            if item.get("path") is not None:
                require_safe_source_reference(item["path"], f"{label}.featureChanges.path")
            if item.get("featurePath") is not None:
                require_safe_source_reference(item["featurePath"], f"{label}.featureChanges.featurePath")
    for item in data.get("requirementArtifactsRead", []):
        if isinstance(item, str):
            require_safe_source_reference(item, f"{label}.requirementArtifactsRead")
    for item in data.get("qualityGates", []):
        if isinstance(item, dict) and item.get("reportPath") is not None:
            require_current_run_reference(item["reportPath"], run_id, f"{label}.qualityGates.reportPath")
    for item in data.get("blockers", []):
        if isinstance(item, dict):
            for evidence in item.get("evidence", []):
                if isinstance(evidence, str):
                    require_current_run_reference(evidence, run_id, f"{label}.blockers.evidence")
    for item in data.get("defectArtifacts", []):
        if isinstance(item, dict) and item.get("path") is not None:
            require_current_run_reference(item["path"], run_id, f"{label}.defectArtifacts.path")
    for item in data.get("testReports", []):
        if isinstance(item, dict):
            if item.get("path") is not None:
                require_current_run_reference(item["path"], run_id, f"{label}.testReports.path")
            if item.get("reportPath") is not None:
                require_current_run_reference(item["reportPath"], run_id, f"{label}.testReports.reportPath")
            for raw_report in item.get("rawReports", []):
                if isinstance(raw_report, dict) and raw_report.get("path") is not None:
                    require_current_run_reference(raw_report["path"], run_id, f"{label}.testReports.rawReports.path")
    for item in data.get("humanApprovalFacts", []):
        if isinstance(item, dict) and item.get("evidencePath") is not None:
            require_current_run_reference(item["evidencePath"], run_id, f"{label}.humanApprovalFacts.evidencePath")


def with_provenance(item: Any, step_id: str, result_path: str) -> Any:
    if isinstance(item, dict):
        return {**item, "sourceStepId": step_id, "sourceResultPath": result_path}
    return {"value": item, "sourceStepId": step_id, "sourceResultPath": result_path}


def stable_dedupe(items: list[Any]) -> list[Any]:
    seen: set[str] = set()
    deduped: list[Any] = []
    for item in items:
        key = json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped


def merge_step_results(run_id: str, steps: list[dict[str, Any]]) -> dict[str, Any]:
    merged: dict[str, Any] = {field: [] for field in MERGED_ARRAY_FIELDS}
    merged["previousRunRefs"] = []
    merged["stepSummary"] = []
    merged["sessionBinding"] = {}
    final_blocked = False

    for step in steps:
        step_id = str(step["id"])
        result_path = str(step["resultPath"])
        data = step["result"]
        merged["previousRunRefs"].append(result_path)
        merged["stepSummary"].append(
            {
                "id": step_id,
                "required": True,
                "status": data.get("status"),
                "resultPath": result_path,
                "qualityGateCount": len(data.get("qualityGates", [])),
                "blockerCount": len(data.get("blockers", [])),
            }
        )
        if data.get("status") == "FAILED_BLOCKED":
            final_blocked = True
        for gate in data.get("qualityGates", []):
            if isinstance(gate, dict) and gate.get("blocking") is True and gate.get("status") in {"failed", "blocked"}:
                final_blocked = True
        for field in MERGED_ARRAY_FIELDS:
            values = data.get(field, [])
            if isinstance(values, list):
                if field == "humanApprovalFacts":
                    merged[field].extend(item for item in values if isinstance(item, dict))
                else:
                    merged[field].extend(with_provenance(item, step_id, result_path) for item in values)
        if step_id == "session-binding" or not merged["sessionBinding"]:
            session = data.get("sessionBinding")
            if isinstance(session, dict):
                merged["sessionBinding"] = dict(session)

    for field in MERGED_ARRAY_FIELDS:
        merged[field] = stable_dedupe(merged[field])
    merged["previousRunRefs"] = list(dict.fromkeys(merged["previousRunRefs"]))
    merged["finalBlocked"] = final_blocked
    return merged


def build_report(run_id: str, workflow_id: str, status: str, merged: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any]:
    gates = merged["qualityGates"]
    return {
        "schemaVersion": "nucleus.delivery-integration-report.v1",
        "workflowRunId": run_id,
        "integrationWorkflowId": workflow_id,
        "status": status,
        "stepSummary": merged["stepSummary"],
        "missingEvidence": [],
        "blockedEvidence": merged["blockers"],
        "mergedEvidenceCounts": {field: len(merged[field]) for field in MERGED_ARRAY_FIELDS},
        "pmsWriteback": manifest.get("pmsWriteback", {"attempted": False, "status": "not-configured", "evidencePath": None}),
        "qualityGateSummary": {
            "total": len(gates),
            "passed": sum(1 for gate in gates if isinstance(gate, dict) and gate.get("status") == "passed"),
            "failedOrBlocked": sum(1 for gate in gates if isinstance(gate, dict) and gate.get("status") in {"failed", "blocked"}),
        },
        "nextHumanActions": ["review final evidence report", "review generated result package"],
    }


def build_markdown_report(report: dict[str, Any]) -> str:
    step_lines = "\n".join(
        f"- {item['id']}: {item['status']} ({item['resultPath']})"
        for item in report["stepSummary"]
    )
    actions = "\n".join(f"- {item}" for item in report["nextHumanActions"])
    template = REPORT_TEMPLATE.read_text(encoding="utf-8")
    return template.format(
        workflowRunId=report["workflowRunId"],
        integrationWorkflowId=report["integrationWorkflowId"],
        status=report["status"],
        pmsWritebackAttempted=str(report["pmsWriteback"]["attempted"]).lower(),
        stepSummary=step_lines,
        qualityGateSummary=json.dumps(report["qualityGateSummary"], ensure_ascii=False, sort_keys=True),
        nextHumanActions=actions,
    ) + "\n"


def build_final_result(context: dict[str, Any], manifest: dict[str, Any], merged: dict[str, Any], status: str) -> dict[str, Any]:
    run_id = str(context["workflowRunId"])
    workflow = context.get("workflow") if isinstance(context.get("workflow"), dict) else {}
    workspace = context.get("workspace") if isinstance(context.get("workspace"), dict) else {}
    session = dict(merged.get("sessionBinding") or {})
    session.setdefault("provider", context.get("provider", "unknown"))
    session.setdefault("nativeSessionId", None)
    session.setdefault("nativeVersion", None)
    session.setdefault("transcriptPath", None)
    session.setdefault("transcriptSha256", None)
    session.setdefault("eventFormatVersion", None)
    session["workflowStep"] = "integration-finalize"
    session["isCompleted"] = False

    blocker_list = merged["blockers"]
    if status == "FAILED_BLOCKED" and not blocker_list:
        blocker_list = [
            blocker(
                "QUALITY_GATE_FAILED",
                "required step 或 blocking gate 已阻塞，但 prior result 未提供 blocker",
                merged["previousRunRefs"],
            )
        ]

    finished_at = now_iso()
    result = {
        "schemaVersion": "nucleus.result.v1",
        "workflowRunId": run_id,
        "contextPath": f".nucleus/context/{run_id}.json",
        "status": status,
        "errorPolicy": "ALERT_AND_BLOCK",
        "startedAt": finished_at,
        "finishedAt": finished_at,
        "workflow": {
            "workflowId": "delivery-workflow-integration",
            "workflowStep": "integration-finalize",
            "pmsState": workflow.get("pmsState"),
        },
        "workspace": {
            "projectRoot": workspace.get("projectRoot", ""),
            "worktreeRoot": workspace.get("worktreeRoot"),
            "branch": workspace.get("branch"),
            "baseBranch": workspace.get("baseBranch"),
        },
        "sessionBinding": session,
        "changedFiles": merged["changedFiles"],
        "featureChanges": merged["featureChanges"],
        "requirementArtifactsRead": merged["requirementArtifactsRead"],
        "requirementArtifactsWritten": [],
        "defectArtifacts": merged["defectArtifacts"],
        "testReports": merged["testReports"],
        "qualityGates": merged["qualityGates"],
        "humanApprovalFacts": merged["humanApprovalFacts"],
        "commits": [],
        "pullRequest": None,
        "humanReview": {
            "required": True,
            "reviewType": "delivery-integration-final-evidence-review",
            "reviewerRoles": ["developer", "qa"],
            "reason": "approved-write finalizer 只生成本地 evidence；必须先按对应 integration *.subagentPreReview 预审，材料可提交人工审查后再请求人工复核并进入后续交付动作。",
        },
        "blockers": blocker_list,
        "runState": {
            "currentStep": "integration-finalize",
            "artifactStatus": {
                "integration-manifest": "read",
                "final-evidence-report": "written",
                "result-package": "written",
            },
            "blockedHistory": [
                {"step": "integration-finalize", "blockerCode": item.get("code"), "blockedAt": finished_at}
                for item in blocker_list
                if isinstance(item, dict)
            ],
            "resumePolicy": "resume-after-human-review" if status != "FAILED_BLOCKED" else "fix-evidence-and-rerun",
            "resultPath": f".nucleus/runs/{run_id}/result.json",
            "previousRunRefs": merged["previousRunRefs"],
        },
        "summaryForPms": "Nucleus approved-write delivery workflow integration evidence finalized locally; PMS writeback was not attempted.",
        "nextActions": [
            "先按对应 integration *.subagentPreReview 调度子代理预审 final evidence report；材料可提交人工审查后，再请求人工复核。",
            "人工复核通过后，再确认是否进入 PR/MR 或 PMS connector 后续流程。",
        ],
    }
    schemas.validate_schema(schemas.RESULT_SCHEMA, result, "final result")
    return result


def safe_blocked_payload(code: str, message: str, evidence: list[str]) -> dict[str, Any]:
    return {
        "schemaVersion": "nucleus.result.v1",
        "workflowRunId": None,
        "status": "FAILED_BLOCKED",
        "errorPolicy": "ALERT_AND_BLOCK",
        "blockers": [blocker(code, message, evidence)],
    }


def write_blocked_result(repo_root: Path, context: dict[str, Any] | None, code: str, message: str, evidence: list[str]) -> int:
    if not context or not context.get("workflowRunId"):
        print(json.dumps(safe_blocked_payload(code, message, evidence), ensure_ascii=False))
        return 1
    run_id = str(context["workflowRunId"])
    try:
        check_no_symlink_boundary(repo_root, run_id)
        merged = {field: [] for field in MERGED_ARRAY_FIELDS}
        merged.update({"previousRunRefs": evidence, "stepSummary": [], "sessionBinding": {}, "finalBlocked": True})
        merged["blockers"] = [blocker(code, message, evidence)]
        manifest = {
            "integrationWorkflowId": "delivery-workflow-integration",
            "pmsWriteback": {"attempted": False, "status": "not-configured", "evidencePath": None},
        }
        result = build_final_result(context, manifest, merged, "FAILED_BLOCKED")
        result_path = repo_root / ".nucleus" / "runs" / run_id / "result.json"
        write_json(result_path, result)
        return 1
    except Exception:
        print(json.dumps(safe_blocked_payload(code, message, evidence), ensure_ascii=False))
        return 1


def finalize(repo_root: Path, context_path: Path, manifest_path: Path) -> int:
    context: dict[str, Any] | None = None
    try:
        context_rel = relative_to_repo(repo_root, context_path)
        if context_rel.startswith(LEGACY_PREFIXES):
            fail("LEGACY_PATH_RISK", "context path 命中 legacy risk", [context_rel])
        context = load_json(context_path)
        schemas.validate_schema(schemas.CONTEXT_SCHEMA, context, "context")
        run_id = str(context["workflowRunId"])
        check_no_symlink_boundary(repo_root, run_id)
        if context_rel != f".nucleus/context/{run_id}.json":
            fail("COMMAND_POLICY_VIOLATION", "context 必须使用固定路径", [context_rel])

        manifest_rel = relative_to_repo(repo_root, manifest_path)
        if manifest_rel != f".nucleus/runs/{run_id}/integration/integration-manifest.json":
            fail("COMMAND_POLICY_VIOLATION", "manifest 必须使用固定路径", [manifest_rel])
        manifest = load_json(manifest_path)
        validate_manifest_semantics(context, manifest)
        validate_schema(MANIFEST_SCHEMA, manifest, "manifest")

        steps: list[dict[str, Any]] = []
        for step in manifest["steps"]:
            result_rel, result_path = resolve_existing_input(repo_root, step["resultPath"], f"{step['id']}.resultPath")
            require_step_result_path(result_rel, run_id)
            data = load_json(result_path)
            validate_step_result(run_id, step["id"], result_rel, data)
            for evidence in step.get("evidencePaths", []):
                evidence_rel = normalize_allowed_path(str(evidence), f"{step['id']}.evidencePaths")
                require_current_run_path(evidence_rel, run_id, "evidence path")
                if evidence_rel != result_rel:
                    evidence_path = repo_root / evidence_rel
                    if not evidence_path.exists():
                        fail("RELATED_ASSET_MISSING", "manifest evidence path 不存在", [evidence_rel])
                    if not evidence_path.resolve().is_relative_to(repo_root.resolve()):
                        fail("RUNNER_WRITE_BOUNDARY_VIOLATION", "manifest evidence path symlink 解析后越界", [evidence_rel])
            steps.append({**step, "resultPath": result_rel, "result": data})

        merged = merge_step_results(run_id, steps)
        status = "FAILED_BLOCKED" if merged["finalBlocked"] else "NEEDS_HUMAN_REVIEW"
        report = build_report(run_id, manifest["integrationWorkflowId"], status, merged, manifest)
        final_result = build_final_result(context, manifest, merged, status)

        report_path = repo_root / manifest["finalization"]["evidenceReportPath"]
        report_md_path = repo_root / manifest["finalization"]["evidenceReportMdPath"]
        result_path = repo_root / manifest["finalization"]["resultPath"]
        for path in (report_path, report_md_path, result_path):
            resolved = path.resolve()
            if not resolved.is_relative_to(repo_root.resolve()):
                fail("RUNNER_WRITE_BOUNDARY_VIOLATION", "输出路径解析后越界", [str(path)])

        write_json(report_path, report)
        report_md_path.parent.mkdir(parents=True, exist_ok=True)
        report_md_path.write_text(build_markdown_report(report), encoding="utf-8")
        write_json(result_path, final_result)
        return 1 if status == "FAILED_BLOCKED" else 0
    except RunnerError as exc:
        evidence = [exc.message]
        return write_blocked_result(repo_root, context, exc.code, exc.message, evidence)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Finalize Nucleus delivery workflow integration evidence.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    finalize_parser = subparsers.add_parser("finalize")
    finalize_parser.add_argument("--repo-root", required=True)
    finalize_parser.add_argument("--context", required=True)
    finalize_parser.add_argument("--manifest", required=True)
    args = parser.parse_args(argv)

    try:
        repo_root = safe_repo_root(args.repo_root)
        return finalize(repo_root, Path(args.context).expanduser(), Path(args.manifest).expanduser())
    except RunnerError as exc:
        print(json.dumps(safe_blocked_payload(exc.code, exc.message, [exc.message]), ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
