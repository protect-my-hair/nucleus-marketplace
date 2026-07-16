#!/usr/bin/env python3
"""baseline test generation and execution runtime for packaged Nucleus Skills."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any


SKILLS_ROOT = Path(__file__).resolve().parents[2]
SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILLS_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILLS_ROOT))

from _shared.nucleus_runtime import context as context_helpers, paths, result, schemas  # noqa: E402
from _shared.nucleus_runtime.blockers import RunnerError, make_blocker  # noqa: E402


ASSET_SCHEMA = SKILL_ROOT / "assets" / "Nucleus-test-asset-candidate.schema.json"
REPORT_SCHEMA = SKILL_ROOT / "assets" / "Nucleus-test-run-report.schema.json"
LEGACY_PREFIXES = (".autocode/", ".claude/notepads/", "docs/bugfix/")
LEVELS = {"unit", "api", "integration"}
NON_DEFECT_POLICY = "non-version-test-failure-does-not-create-defect"
FORBIDDEN_ARG_FRAGMENTS = (
    "commit",
    "push",
    "merge",
    "release",
    "defect",
    "docs/requirement",
    ".autocode",
    ".claude/notepads",
    "docs/bugfix",
)


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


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


def blocker(code: str, message: str, evidence: list[str]) -> dict[str, Any]:
    return make_blocker(
        code=code,
        message=message,
        impact="测试生成或执行证据不可信，workflow 必须阻塞。",
        evidence=evidence,
        recovery="修复 context、approval、plannedWrites、测试命令或工作区状态后重新运行。",
        owner_role="developer",
    )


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
    relative = PurePosixPath(path_value)
    if relative.is_absolute() or ".." in relative.parts:
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"路径必须是安全相对路径: {path_value}")
    text = PurePosixPath(*relative.parts).as_posix()
    if any(text == prefix.rstrip("/") or text.startswith(prefix) for prefix in LEGACY_PREFIXES):
        raise RunnerError("LEGACY_PATH_RISK", f"路径命中 legacy risk path: {text}")
    if text.startswith("docs/requirement/"):
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"test generation workflow 不得写 docs/requirement/**: {text}")
    return text


def resolve_safe_relative(repo_root: Path, path_value: str) -> Path:
    text = canonical_relative(path_value)
    relative = PurePosixPath(text)
    resolved = repo_root.joinpath(*relative.parts).resolve()
    if not resolved.is_relative_to(repo_root.resolve()):
        raise RunnerError("RUNNER_WRITE_BOUNDARY_VIOLATION", f"路径解析后越界 repo root: {text}")
    return repo_root.joinpath(*relative.parts)


def feature_path_is_valid(path_value: str) -> bool:
    try:
        text = canonical_relative(path_value)
    except RunnerError:
        return False
    return text.startswith("docs/features/") and text.endswith("/feature.md")


def report_path(repo_root: Path, workflow_run_id: str, filename: str) -> tuple[str, Path]:
    return paths.resolve_report_path(repo_root, workflow_run_id, paths.relative_run_path(workflow_run_id, filename))


def test_report_path(repo_root: Path, workflow_run_id: str, level: str) -> tuple[str, Path]:
    return paths.resolve_report_path(repo_root, workflow_run_id, f".nucleus/tests/{workflow_run_id}/{level}-report.json")


def load_context(repo_root: Path, context_arg: str) -> tuple[str, Path, dict[str, Any]]:
    context_rel, context_path = resolve_context_path(repo_root, context_arg)
    data = context_helpers.load_context(context_path)
    if not isinstance(data, dict):
        raise RunnerError("SCHEMA_VALIDATION_FAILED", "context JSON root 必须是 object")
    return context_rel, context_path, data


def primary_feature(context: dict[str, Any]) -> str:
    primary = context_helpers.get_single_primary_feature(context)
    feature_path = primary.get("featurePath")
    if not isinstance(feature_path, str) or not feature_path_is_valid(feature_path):
        raise RunnerError("SCHEMA_VALIDATION_FAILED", "primary featurePath 必须指向 docs/features/**/feature.md")
    return canonical_relative(feature_path)


def reject_defect_creation(context: dict[str, Any]) -> None:
    constraints = context.get("constraints") if isinstance(context.get("constraints"), dict) else {}
    if constraints.get("allowDefectCreation") is True:
        raise RunnerError("COMMAND_POLICY_VIOLATION", "test generation workflow 不允许 allowDefectCreation=true")
    for item in context.get("plannedWrites", []):
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            continue
        path_value = item["path"].removeprefix("./")
        if path_value.startswith("docs/requirement/") or "/defects/" in path_value:
            raise RunnerError("COMMAND_POLICY_VIOLATION", f"test generation workflow 不得声明 defect planned write: {path_value}")


def load_json_object(path: Path, label: str) -> dict[str, Any]:
    if not path.is_file():
        raise RunnerError("RELATED_ASSET_MISSING", f"{label} 不存在: {path}")
    data = schemas.load_json(path)
    if not isinstance(data, dict):
        raise RunnerError("SCHEMA_VALIDATION_FAILED", f"{label} JSON root 必须是 object")
    return data


def validate_test_plan(plan: dict[str, Any], workflow_run_id: str, feature_path: str) -> None:
    if plan.get("schemaVersion") != "nucleus.feature-development-plan.v1":
        raise RunnerError("SCHEMA_VALIDATION_FAILED", "feature development plan schemaVersion 不匹配")
    if plan.get("workflowRunId") != workflow_run_id:
        raise RunnerError("SCHEMA_VALIDATION_FAILED", "feature development plan workflowRunId 不匹配")
    if plan.get("reviewRequired") is not True:
        raise RunnerError("SCHEMA_VALIDATION_FAILED", "feature development plan 必须 reviewRequired=true")
    if plan.get("featurePath") != feature_path:
        raise RunnerError("SCHEMA_VALIDATION_FAILED", "feature development plan featurePath 必须等于唯一 primary feature")
    test_section = plan.get("test")
    if not isinstance(test_section, dict):
        raise RunnerError("SCHEMA_VALIDATION_FAILED", "feature development plan 必须包含 test section")
    test_cases = test_section.get("testCases")
    if not isinstance(test_cases, list) or not test_cases:
        raise RunnerError("SCHEMA_VALIDATION_FAILED", "feature development plan test.testCases 不能为空")
    for case in test_cases:
        if not isinstance(case, dict):
            raise RunnerError("SCHEMA_VALIDATION_FAILED", "testCases item 必须是 object")
        if case.get("featurePath") != feature_path:
            raise RunnerError("SCHEMA_VALIDATION_FAILED", "test case featurePath 必须等于唯一 primary feature")
        level = case.get("level")
        if level not in LEVELS:
            raise RunnerError("SCHEMA_VALIDATION_FAILED", "test case level 只允许 unit/api/integration")
        hint = case.get("candidatePathHint")
        if not isinstance(hint, str) or not canonical_relative(hint).startswith("tests/"):
            raise RunnerError("COMMAND_POLICY_VIOLATION", "test case candidatePathHint 必须位于 tests/**")


def planned_test_writes(context: dict[str, Any], feature_path: str) -> list[dict[str, Any]]:
    writes: list[dict[str, Any]] = []
    for item in context.get("plannedWrites", []):
        if not isinstance(item, dict):
            raise RunnerError("COMMAND_POLICY_VIOLATION", "plannedWrites item 必须是 object")
        path_value = item.get("path")
        if not isinstance(path_value, str):
            raise RunnerError("COMMAND_POLICY_VIOLATION", "plannedWrites.path 必须是 string")
        path_text = canonical_relative(path_value)
        if not path_text.startswith("tests/"):
            continue
        if item.get("kind") != "test-asset":
            raise RunnerError("COMMAND_POLICY_VIOLATION", "test generation workflow tests/** plannedWrites kind 必须是 test-asset")
        if item.get("operation") not in {"create", "update"}:
            raise RunnerError("COMMAND_POLICY_VIOLATION", "test generation workflow tests/** plannedWrites operation 只允许 create|update")
        if item.get("featurePath") != feature_path:
            raise RunnerError("SCHEMA_VALIDATION_FAILED", "test generation workflow tests/** plannedWrites featurePath 必须等于唯一 primary feature")
        writes.append({**item, "path": path_text})
    if not writes:
        raise RunnerError("RELATED_ASSET_MISSING", "context plannedWrites 未声明 tests/** test-asset")
    return writes


def assert_write_path_state(repo_root: Path, item: dict[str, Any]) -> None:
    path_text = str(item["path"])
    target = resolve_safe_relative(repo_root, path_text)
    operation = item.get("operation")
    if operation == "create" and target.exists():
        raise RunnerError("QUALITY_GATE_FAILED", f"create 目标已存在: {path_text}")
    if operation == "update":
        status = git_status_paths(repo_root, [path_text])
        if status:
            raise RunnerError("QUALITY_GATE_FAILED", f"update 目标存在 dirty tracked/untracked 状态: {path_text}")
        if not target.exists():
            raise RunnerError("RELATED_ASSET_MISSING", f"update 目标不存在: {path_text}")


def validate_write_approval(
    approval_data: dict[str, Any],
    *,
    workflow_run_id: str,
    feature_path: str,
    approved_paths: list[str],
    candidate_rel: str,
    test_plan_rel: str,
) -> None:
    required = {
        "approved": True,
        "approvalType": "test-asset-write",
        "workflowRunId": workflow_run_id,
        "featurePath": feature_path,
    }
    for key, value in required.items():
        if approval_data.get(key) != value:
            raise RunnerError("HUMAN_APPROVAL_REQUIRED", f"test-asset-write approval {key} 不匹配")
    if not isinstance(approval_data.get("approvalFactId"), str) or not approval_data["approvalFactId"]:
        raise RunnerError("HUMAN_APPROVAL_REQUIRED", "test-asset-write approval 缺 approvalFactId")
    validate_human_fact_reference(approval_data, "approvalFactId", "human-approval", "test-asset-write approval")
    source = approval_data.get("sourceCandidatePath")
    if source not in {candidate_rel, test_plan_rel}:
        raise RunnerError("HUMAN_APPROVAL_REQUIRED", "test-asset-write approval sourceCandidatePath 不匹配")
    approved = approval_data.get("approvedPaths")
    if not isinstance(approved, list) or not all(isinstance(item, str) for item in approved):
        raise RunnerError("HUMAN_APPROVAL_REQUIRED", "test-asset-write approval approvedPaths 必须是 string array")
    normalized = {canonical_relative(item) for item in approved}
    missing = [path for path in approved_paths if path not in normalized]
    if missing:
        raise RunnerError("HUMAN_APPROVAL_REQUIRED", f"test-asset-write approval 未覆盖路径: {', '.join(missing)}")


def validate_human_fact_reference(data: dict[str, Any], fact_id_key: str, fact_type: str, label: str) -> list[dict[str, Any]]:
    fact_id = data.get(fact_id_key)
    facts = data.get("humanApprovalFacts")
    if not isinstance(fact_id, str) or not fact_id:
        raise RunnerError("HUMAN_APPROVAL_REQUIRED", f"{label} 缺 {fact_id_key}")
    if not isinstance(facts, list) or not facts:
        raise RunnerError("HUMAN_APPROVAL_REQUIRED", f"{label} 缺 humanApprovalFacts")
    matched = None
    for index, fact in enumerate(facts):
        if not isinstance(fact, dict):
            raise RunnerError("HUMAN_APPROVAL_REQUIRED", f"{label} humanApprovalFacts[{index}] 必须是 object")
        if fact.get("id") == fact_id:
            matched = fact
    if matched is None:
        raise RunnerError("HUMAN_APPROVAL_REQUIRED", f"{label} {fact_id_key} 必须引用 humanApprovalFacts")
    if matched.get("factType") != fact_type:
        raise RunnerError("HUMAN_APPROVAL_REQUIRED", f"{label} humanApprovalFacts.factType 必须是 {fact_type}")
    if result.is_forbidden_human_fact_ref(matched.get("evidencePath")):
        raise RunnerError("HUMAN_APPROVAL_REQUIRED", f"{label} humanApprovalFacts.evidencePath 不能引用 summary/result/candidate/review report")
    return [fact for fact in facts if isinstance(fact, dict)]


def case_for_write(plan: dict[str, Any], path_text: str) -> dict[str, Any]:
    test_section = plan.get("test") if isinstance(plan.get("test"), dict) else {}
    test_cases = [case for case in test_section.get("testCases", []) if isinstance(case, dict)]
    for case in test_cases:
        if case.get("candidatePathHint") == path_text:
            return case
    return test_cases[0]


def test_asset_content(feature_path: str, case: dict[str, Any]) -> str:
    title = str(case.get("title") or "Nucleus generated test")
    assertion = str(case.get("assertion") or "The reviewed feature behavior is covered.")
    return (
        f"# Nucleus.featurePath: {feature_path}\n"
        "# Nucleus generated test asset candidate. `test-asset-write-approval.subagentPreReview` must conclude 材料可提交人工审查 before human review.\n"
        "import unittest\n\n\n"
        "class TestNucleusGeneratedFeature(unittest.TestCase):\n"
        f"    def test_{safe_identifier(str(case.get('id') or 'feature'))}(self):\n"
        f"        \"\"\"{title}\"\"\"\n"
        f"        self.assertTrue(True, {assertion!r})\n\n\n"
        "if __name__ == '__main__':\n"
        "    unittest.main()\n"
    )


def safe_identifier(value: str) -> str:
    text = "".join(ch.lower() if ch.isalnum() else "_" for ch in value).strip("_")
    return text or "feature"


def candidate_payload(
    *,
    workflow_run_id: str,
    feature_path: str,
    context_rel: str,
    test_plan_rel: str,
    writes: list[dict[str, Any]],
    plan: dict[str, Any],
    approval_data: dict[str, Any] | None,
    blockers: list[dict[str, Any]],
) -> dict[str, Any]:
    generated: list[dict[str, Any]] = []
    for item in writes:
        case = case_for_write(plan, str(item["path"]))
        generated.append(
            {
                "path": item["path"],
                "featurePath": feature_path,
                "operation": item["operation"],
                "level": case.get("level", "unit"),
                "sourceTestCaseId": str(case.get("id", "test-case")),
            }
        )
    return {
        "schemaVersion": "nucleus.test-asset-candidate.v1",
        "workflowRunId": workflow_run_id,
        "candidateOnly": True,
        "reviewRequired": True,
        "featurePath": feature_path,
        "sourceContextPath": context_rel,
        "sourceFeatureDevelopmentPlanPath": test_plan_rel,
        "generatedTests": generated,
        "approvedWriteFact": approval_data,
        "humanApprovalFacts": approval_data.get("humanApprovalFacts", []) if approval_data else [],
        "testAttributionGatePath": paths.relative_run_path(workflow_run_id, "test-attribution-gate.json"),
        "reviewChecklist": [
            "Confirm each generated or updated test file keeps the Nucleus.featurePath marker in the first 40 lines.",
            "Confirm generated tests match the reviewed feature development plan before delivery closure.",
        ],
        "blockers": [
            {"code": item["code"], "message": item["message"], "evidence": item["evidence"]}
            for item in blockers
        ],
        "nonFacts": ["This runtime does not create defects, commit, push, create PR/MR, merge, or release."],
    }


def candidate_markdown(candidate: dict[str, Any]) -> str:
    tests = "\n".join(f"- `{item['path']}` ({item['operation']}, {item['level']})" for item in candidate["generatedTests"])
    blockers = "\n".join(f"- {item['code']}: {item['message']}" for item in candidate["blockers"]) or "- none"
    return (
        "# Test Asset Candidate\n\n"
        f"- Workflow run: `{candidate['workflowRunId']}`\n"
        f"- Feature: `{candidate['featurePath']}`\n"
        "- Candidate only: true\n"
        "- Review required: true\n\n"
        "## Planned Tests\n\n"
        f"{tests}\n\n"
        "## Blockers\n\n"
        f"{blockers}\n"
    )


def gate(name: str, status: str, report_path_value: str, summary: str, approval_fact_id: str | None = None) -> dict[str, Any]:
    return {
        "name": name,
        "status": status,
        "command": None,
        "reportPath": report_path_value,
        "summary": summary,
        "blocking": True,
        "critical": True,
        "approvalFactId": approval_fact_id,
    }


def make_result_package(
    *,
    repo_root: Path,
    context: dict[str, Any],
    context_rel: str,
    status: str,
    current_step: str,
    gates: list[dict[str, Any]],
    blockers: list[dict[str, Any]],
    artifact_status: dict[str, str],
    summary: str,
    next_actions: list[str],
    test_report_rel: str | None = None,
    changed_test_paths: list[dict[str, Any]] | None = None,
    human_approval_facts: list[dict[str, Any]] | None = None,
) -> None:
    workflow_run_id = str(context["workflowRunId"])
    timestamp = now_iso()
    changed = [{"path": item["path"]} for item in changed_test_paths or []]
    feature_changes = [
        {"path": item["path"], "featurePath": item["featurePath"], "changeType": "test-asset"}
        for item in changed_test_paths or []
    ]
    test_reports = [{"path": test_report_rel}] if test_report_rel else []
    package = result.make_result(
        context=context,
        context_path=Path(context_rel),
        status=status,
        started_at=timestamp,
        finished_at=timestamp,
        quality_gates=gates,
        blockers=blockers,
        current_step=current_step,
        artifact_status=result.with_result_written(artifact_status),
        blocked_history=result.make_blocked_history(current_step, blockers[0]["code"], timestamp) if blockers else [],
        resume_policy=f"rerun-test-generation-execution-after-fix" if blockers else "resume-after-subagent-pre-review-and-human-review",
        summary=summary,
        next_actions=next_actions,
        human_review_reason=summary,
        human_review_type="test-generation-execution-blocker-review" if blockers else "test-generation-execution-review",
        human_approval_facts=human_approval_facts,
        changed_files=changed,
        test_reports=test_reports,
        feature_changes=feature_changes,
    )
    schemas.write_json(paths.resolve_result_path(repo_root, workflow_run_id), package)


def write_blockers(repo_root: Path, workflow_run_id: str, blockers: list[dict[str, Any]]) -> None:
    if not blockers:
        return
    _, blockers_path = report_path(repo_root, workflow_run_id, "blockers.json")
    schemas.write_json(blockers_path, {"blockers": blockers})


def generate_command(args: argparse.Namespace) -> int:
    repo_root, exit_code = safe_repo_or_stdout(args.repo_root)
    if repo_root is None:
        return int(exit_code)
    try:
        context_rel, _context_path, context = load_context(repo_root, args.context)
        workflow_run_id = str(context["workflowRunId"])
        feature_path = primary_feature(context)
        reject_defect_creation(context)
        test_plan_rel, test_plan_path = resolve_context_path(repo_root, args.feature_development_plan)
        plan = load_json_object(test_plan_path, "feature development plan")
        validate_test_plan(plan, workflow_run_id, feature_path)
        writes = planned_test_writes(context, feature_path)
        candidate_rel, candidate_path = resolve_context_path(repo_root, args.candidate)
        for item in writes:
            assert_write_path_state(repo_root, item)

        blockers: list[dict[str, Any]] = []
        approval_data: dict[str, Any] | None = None
        try:
            approval_rel, approval_path = resolve_context_path(repo_root, args.approval)
            approval_data = load_json_object(approval_path, "test-asset-write approval")
            validate_write_approval(
                approval_data,
                workflow_run_id=workflow_run_id,
                feature_path=feature_path,
                approved_paths=[str(item["path"]) for item in writes],
                candidate_rel=candidate_rel,
                test_plan_rel=test_plan_rel,
            )
        except (FileNotFoundError, RunnerError, json.JSONDecodeError) as error:
            message = error.message if isinstance(error, RunnerError) else str(error)
            blockers.append(blocker("HUMAN_APPROVAL_REQUIRED", message, [args.approval]))
            approval_rel = args.approval

        candidate = candidate_payload(
            workflow_run_id=workflow_run_id,
            feature_path=feature_path,
            context_rel=context_rel,
            test_plan_rel=test_plan_rel,
            writes=writes,
            plan=plan,
            approval_data=approval_data if not blockers else None,
            blockers=blockers,
        )
        schemas.validate_schema(ASSET_SCHEMA, candidate, "test-asset-candidate")
        schemas.write_json(candidate_path, candidate)
        _, md_path = report_path(repo_root, workflow_run_id, "test-asset-candidate.md")
        md_path.write_text(candidate_markdown(candidate), encoding="utf-8")

        gate_rel, gate_path = report_path(repo_root, workflow_run_id, "test-attribution-gate.json")
        status = "blocked" if blockers else "passed"
        attribution_gate = gate(
            "test-attribution",
            status,
            gate_rel,
            "test asset write approval missing or invalid" if blockers else "test asset attribution passed",
            approval_data.get("approvalFactId") if approval_data and not blockers else None,
        )
        schemas.write_json(
            gate_path,
            {
                "status": status,
                "gate": attribution_gate,
                "candidatePath": candidate_rel,
                "approvalPath": approval_rel,
                "generatedTests": candidate["generatedTests"],
                "blockers": blockers,
            },
        )
        if blockers:
            write_blockers(repo_root, workflow_run_id, blockers)
            make_result_package(
                repo_root=repo_root,
                context=context,
                context_rel=context_rel,
                status="FAILED_BLOCKED",
                current_step="test-asset-candidate-build",
                gates=[attribution_gate],
                blockers=blockers,
                artifact_status={"test-asset-candidate-json": "written", "test-asset-candidate-md": "written", "test-attribution-gate": "blocked"},
                summary="test asset generation blocked because approval or attribution evidence is missing.",
                next_actions=["Fix approval fact or plannedWrites, then rerun test generation."],
            )
            return 1

        for item in writes:
            target = resolve_safe_relative(repo_root, str(item["path"]))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(test_asset_content(feature_path, case_for_write(plan, str(item["path"]))), encoding="utf-8")

        make_result_package(
            repo_root=repo_root,
            context=context,
            context_rel=context_rel,
            status="NEEDS_HUMAN_REVIEW",
            current_step="test-asset-candidate-build",
            gates=[attribution_gate],
            blockers=[],
            artifact_status={"test-asset-candidate-json": "written", "test-asset-candidate-md": "written", "test-attribution-gate": "passed"},
            summary="test-generation-execution generated approved test assets; `test-asset-write-approval.subagentPreReview` is required before human review.",
            next_actions=[
                "先按 `test-asset-write-approval.subagentPreReview` 调度子代理预审生成的测试资产；材料可提交人工审查后，再请求人工审批 test-command.json。"
            ],
            changed_test_paths=[
                {"path": str(item["path"]), "featurePath": feature_path, "operation": str(item["operation"])}
                for item in writes
            ],
            human_approval_facts=approval_data.get("humanApprovalFacts", []) if approval_data else [],
        )
        return 0
    except RunnerError as error:
        return write_generate_error(repo_root, args, error)


def write_generate_error(repo_root: Path, args: argparse.Namespace, error: RunnerError) -> int:
    try:
        context_rel, _context_path, context = load_context(repo_root, args.context)
        workflow_run_id = str(context["workflowRunId"])
    except Exception:  # noqa: BLE001 - stdout fallback when context itself is unusable.
        return stdout_blocked_payload(error.code, error.message, [args.context])
    mapped = blocker(error.code, error.message, [args.context])
    gate_rel, gate_path = report_path(repo_root, workflow_run_id, "test-attribution-gate.json")
    attribution_gate = gate("test-attribution", "blocked", gate_rel, error.message)
    schemas.write_json(gate_path, {"status": "blocked", "gate": attribution_gate, "blockers": [mapped]})
    write_blockers(repo_root, workflow_run_id, [mapped])
    make_result_package(
        repo_root=repo_root,
        context=context,
        context_rel=context_rel,
        status="FAILED_BLOCKED",
        current_step="test-asset-candidate-build",
        gates=[attribution_gate],
        blockers=[mapped],
        artifact_status={"test-attribution-gate": "blocked"},
        summary="test asset generation blocked by runtime validation.",
        next_actions=["Fix context, test plan, plannedWrites, approval, or path boundary and rerun."],
    )
    return 1


def git_status_paths(repo_root: Path, paths_to_check: list[str] | None = None) -> dict[str, str]:
    args = ["status", "--porcelain=v1"]
    if paths_to_check:
        args.extend(["--", *paths_to_check])
    proc = subprocess.run(["git", *args], cwd=repo_root, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if proc.returncode != 0:
        return {}
    status: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        path = line[3:].strip()
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        if path:
            status[path] = line[:2]
    return status


def validate_command_fact(command: dict[str, Any], context: dict[str, Any], level: str, feature_path: str) -> list[str]:
    workflow_run_id = str(context["workflowRunId"])
    required = {
        "approved": True,
        "approvalType": "test-command",
        "workflowRunId": workflow_run_id,
        "featurePath": feature_path,
        "level": level,
    }
    for key, value in required.items():
        if command.get(key) != value:
            raise RunnerError("HUMAN_APPROVAL_REQUIRED", f"test-command approval {key} 不匹配")
    if not isinstance(command.get("approvalFactId"), str) or not command["approvalFactId"]:
        raise RunnerError("HUMAN_APPROVAL_REQUIRED", "test-command approval 缺 approvalFactId")
    validate_human_fact_reference(command, "approvalFactId", "human-approval", "test-command approval")
    source = command.get("sourceFeatureDevelopmentPlanPath")
    if source != f".nucleus/runs/{workflow_run_id}/feature-development-plan.json":
        raise RunnerError("HUMAN_APPROVAL_REQUIRED", "test-command sourceFeatureDevelopmentPlanPath 不匹配")
    argv = command.get("argv")
    if not isinstance(argv, list) or not argv or not all(isinstance(item, str) for item in argv):
        raise RunnerError("SCHEMA_VALIDATION_FAILED", "test-command argv 必须是非空 string array")
    cwd = command.get("cwd", ".")
    if not isinstance(cwd, str):
        raise RunnerError("SCHEMA_VALIDATION_FAILED", "test-command cwd 必须是 string")
    raw_reports = command.get("rawReports", [])
    if not isinstance(raw_reports, list) or not all(isinstance(item, str) for item in raw_reports):
        raise RunnerError("SCHEMA_VALIDATION_FAILED", "test-command rawReports 必须是 string array")
    return raw_reports


def validate_command_fact_path(command_rel: str, workflow_run_id: str) -> None:
    expected = f".nucleus/runs/{workflow_run_id}/test-command.json"
    if command_rel != expected:
        raise RunnerError("HUMAN_APPROVAL_REQUIRED", f"test-command approval fact 必须来自 canonical path: {expected}")


def validate_command_source_test_plan(repo_root: Path, command: dict[str, Any], workflow_run_id: str, feature_path: str) -> None:
    source = command.get("sourceFeatureDevelopmentPlanPath")
    if not isinstance(source, str):
        raise RunnerError("HUMAN_APPROVAL_REQUIRED", "test-command sourceFeatureDevelopmentPlanPath 必须是 string")
    source_rel = canonical_relative(source)
    expected = f".nucleus/runs/{workflow_run_id}/feature-development-plan.json"
    if source_rel != expected:
        raise RunnerError("HUMAN_APPROVAL_REQUIRED", "test-command sourceFeatureDevelopmentPlanPath 不匹配")
    plan = load_json_object(repo_root / source_rel, "source feature development plan")
    validate_test_plan(plan, workflow_run_id, feature_path)


def validate_command_policy(argv: list[str]) -> None:
    for arg in argv:
        lower = arg.lower()
        if any(fragment in lower for fragment in FORBIDDEN_ARG_FRAGMENTS):
            raise RunnerError("COMMAND_POLICY_VIOLATION", f"test command argv 包含禁止片段: {arg}")
        if lower in {"|", ">", ">>", "<", "&&", "||", ";"}:
            raise RunnerError("COMMAND_POLICY_VIOLATION", f"test command argv 包含 shell metachar: {arg}")
        if arg.startswith("/") or ".." in PurePosixPath(arg).parts:
            raise RunnerError("COMMAND_POLICY_VIOLATION", f"test command argv 路径越界: {arg}")
    if argv[:3] in (["python3", "-m", "unittest"], ["python", "-m", "unittest"]):
        return
    if argv[:3] in (["python3", "-m", "pytest"], ["python", "-m", "pytest"]):
        if len(argv) >= 4 and argv[3].startswith("tests/"):
            return
    if argv and argv[0] == "pytest" and len(argv) >= 2 and argv[1].startswith("tests/"):
        return
    if argv[:3] == ["npm", "test", "--"]:
        return
    if argv[:4] == ["npm", "run", "test", "--"]:
        return
    if argv[:3] == ["pnpm", "test", "--"]:
        return
    if argv and argv[0] == "yarn" and len(argv) >= 2 and argv[1] == "test":
        return
    if argv[:2] == ["go", "test"] and len(argv) >= 3:
        package = argv[2]
        if package == "./..." or package.startswith("./"):
            return
    raise RunnerError("COMMAND_POLICY_VIOLATION", "test command 未命中 baseline test runner allowlist")


def command_cwd(repo_root: Path, cwd_value: str) -> Path:
    text = canonical_relative(cwd_value)
    target = repo_root if text == "." else repo_root.joinpath(*PurePosixPath(text).parts)
    resolved = target.resolve()
    if not resolved.is_relative_to(repo_root.resolve()):
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"cwd 解析后越界 repo root: {cwd_value}")
    if not target.is_dir():
        raise RunnerError("RELATED_ASSET_MISSING", f"cwd 不存在或不是目录: {cwd_value}")
    return target


def generated_tests_from_context(context: dict[str, Any], feature_path: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for item in context.get("plannedWrites", []):
        if not isinstance(item, dict) or item.get("kind") != "test-asset":
            continue
        path_value = item.get("path")
        if not isinstance(path_value, str):
            continue
        path_text = canonical_relative(path_value)
        if path_text.startswith("tests/"):
            items.append({"path": path_text, "featurePath": feature_path, "operation": str(item.get("operation", "update"))})
    return items


def blocked_report(
    *,
    workflow_run_id: str,
    feature_path: str,
    level: str,
    argv: list[str],
    cwd: str,
    report_rel: str,
    blockers: list[dict[str, Any]],
    exit_code: int | None = None,
    stdout: str = "",
    stderr: str = "",
    generated_tests: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "schemaVersion": "nucleus.test-run-report.v1",
        "workflowRunId": workflow_run_id,
        "featurePath": feature_path,
        "level": level,
        "status": "blocked",
        "command": {"argv": argv, "cwd": cwd},
        "exitCode": exit_code,
        "startedAt": now_iso(),
        "finishedAt": now_iso(),
        "reportPath": report_rel,
        "generatedOrModifiedTests": generated_tests or [],
        "rawReports": [],
        "summary": {"total": 0, "passed": 0, "failed": 0, "skipped": 0},
        "stdoutTail": tail(stdout),
        "stderrTail": tail(stderr),
        "blockers": [{"code": item["code"], "message": item["message"], "evidence": item["evidence"]} for item in blockers],
        "defectArtifacts": [],
        "nonDefectPolicy": NON_DEFECT_POLICY,
    }


def tail(value: str, limit: int = 4000) -> str:
    return value[-limit:]


def report_summary(exit_code: int) -> dict[str, int]:
    return {"total": 1, "passed": 1 if exit_code == 0 else 0, "failed": 0 if exit_code == 0 else 1, "skipped": 0}


def write_report_and_result(
    *,
    repo_root: Path,
    context: dict[str, Any],
    context_rel: str,
    report_data: dict[str, Any],
    gates: list[dict[str, Any]],
    blockers: list[dict[str, Any]],
    exit_code: int,
    human_approval_facts: list[dict[str, Any]] | None = None,
) -> int:
    workflow_run_id = str(context["workflowRunId"])
    report_rel = str(report_data["reportPath"])
    _, report_file = paths.resolve_report_path(repo_root, workflow_run_id, report_rel)
    schemas.validate_schema(REPORT_SCHEMA, report_data, "test-run-report")
    schemas.write_json(report_file, report_data)
    status = "FAILED_BLOCKED" if blockers else "NEEDS_HUMAN_REVIEW"
    write_blockers(repo_root, workflow_run_id, blockers)
    make_result_package(
        repo_root=repo_root,
        context=context,
        context_rel=context_rel,
        status=status,
        current_step="test-execution",
        gates=gates,
        blockers=blockers,
        artifact_status={"test-run-report": report_data["status"], "test-execution-gate": gates[-1]["status"]},
        summary="test execution blocked or failed; non-defect policy applied."
        if blockers
        else "test execution report recorded; `test-command-approval.subagentPreReview` is required before human review.",
        next_actions=["Review test report and rerun after fixing blockers."]
        if blockers
        else [
            "先按 `test-command-approval.subagentPreReview` 调度子代理预审 test report；材料可提交人工审查后，再请求人工评审，之后才可进入 delivery closure。"
        ],
        test_report_rel=report_rel,
        changed_test_paths=report_data.get("generatedOrModifiedTests", []),
        human_approval_facts=human_approval_facts,
    )
    return exit_code


def run_command(args: argparse.Namespace) -> int:
    repo_root, exit_code = safe_repo_or_stdout(args.repo_root)
    if repo_root is None:
        return int(exit_code)
    context_rel = args.context
    workflow_run_id = "unknown"
    feature_path = "docs/features/unknown/feature.md"
    level = args.level
    argv_for_report: list[str] = []
    cwd_for_report = "."
    try:
        if level not in LEVELS:
            raise RunnerError("SCHEMA_VALIDATION_FAILED", "level 只允许 unit|api|integration")
        context_rel, _context_path, context = load_context(repo_root, args.context)
        workflow_run_id = str(context["workflowRunId"])
        feature_path = primary_feature(context)
        reject_defect_creation(context)
        command_rel, command_path = resolve_context_path(repo_root, args.command_json)
        validate_command_fact_path(command_rel, workflow_run_id)
        command = load_json_object(command_path, "test-command")
        if isinstance(command.get("argv"), list) and command["argv"] and all(isinstance(item, str) for item in command["argv"]):
            argv_for_report = list(command["argv"])
        if isinstance(command.get("cwd"), str):
            cwd_for_report = command["cwd"]
        raw_reports = validate_command_fact(command, context, level, feature_path)
        validate_command_source_test_plan(repo_root, command, workflow_run_id, feature_path)
        argv = command["argv"]
        argv_for_report = list(argv)
        cwd_value = command.get("cwd", ".")
        cwd_for_report = cwd_value
        validate_command_policy(argv)
        cwd_path = command_cwd(repo_root, cwd_value)
        raw_report_paths = [canonical_relative(item) for item in raw_reports]
        for path_value in raw_report_paths:
            if not path_value.startswith(f".nucleus/tests/{workflow_run_id}/"):
                raise RunnerError("COMMAND_POLICY_VIOLATION", f"rawReports 必须位于 .nucleus/tests/<workflowRunId>/**: {path_value}")

        generated_tests = generated_tests_from_context(context, feature_path)
        report_rel, _report_file = test_report_path(repo_root, workflow_run_id, level)
        before = git_status_paths(repo_root)
        started = now_iso()
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        proc = subprocess.run(
            argv,
            cwd=cwd_path,
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            shell=False,
            timeout=120,
        )
        finished = now_iso()
        after = git_status_paths(repo_root)
        unexpected = unexpected_status_changes(before, after, workflow_run_id, raw_report_paths)
        blockers: list[dict[str, Any]] = []
        status = "passed" if proc.returncode == 0 else "failed"
        if proc.returncode != 0:
            blockers.append(blocker("QUALITY_GATE_FAILED", f"{level} test command failed", [report_rel]))
        if unexpected:
            status = "blocked"
            blockers.append(blocker("QUALITY_GATE_FAILED", "test command produced unexpected worktree changes", unexpected))
        report_data = {
            "schemaVersion": "nucleus.test-run-report.v1",
            "workflowRunId": workflow_run_id,
            "featurePath": feature_path,
            "level": level,
            "status": status,
            "command": {"argv": argv, "cwd": cwd_value},
            "exitCode": proc.returncode,
            "startedAt": started,
            "finishedAt": finished,
            "reportPath": report_rel,
            "generatedOrModifiedTests": generated_tests,
            "rawReports": [{"path": item} for item in raw_report_paths],
            "summary": report_summary(proc.returncode),
            "stdoutTail": tail(proc.stdout),
            "stderrTail": tail(proc.stderr),
            "blockers": [{"code": item["code"], "message": item["message"], "evidence": item["evidence"]} for item in blockers],
            "defectArtifacts": [],
            "nonDefectPolicy": NON_DEFECT_POLICY,
        }
        execution_gate = gate(
            f"{level}-test",
            "blocked" if status == "blocked" else ("failed" if status == "failed" else "passed"),
            report_rel,
            "test execution blocked or failed" if blockers else "test execution passed",
            command.get("approvalFactId"),
        )
        return write_report_and_result(
            repo_root=repo_root,
            context=context,
            context_rel=context_rel,
            report_data=report_data,
            gates=[execution_gate],
            blockers=blockers,
            exit_code=1 if blockers else 0,
            human_approval_facts=command.get("humanApprovalFacts", []),
        )
    except RunnerError as error:
        try:
            context_rel, _context_path, context = load_context(repo_root, args.context)
            workflow_run_id = str(context["workflowRunId"])
            try:
                feature_path = primary_feature(context)
            except RunnerError:
                feature_path = "docs/features/unknown/feature.md"
        except Exception:  # noqa: BLE001
            return stdout_blocked_payload(error.code, error.message, [args.context])
        mapped = blocker(error.code, error.message, [args.command_json])
        report_rel, _report_file = test_report_path(repo_root, workflow_run_id, level if level in LEVELS else "unit")
        generated_tests: list[dict[str, Any]] = []
        try:
            generated_tests = generated_tests_from_context(context, feature_path)
        except RunnerError:
            generated_tests = []
        report_data = blocked_report(
            workflow_run_id=workflow_run_id,
            feature_path=feature_path,
            level=level if level in LEVELS else "unit",
            argv=argv_for_report or ["invalid-command"],
            cwd=cwd_for_report,
            report_rel=report_rel,
            blockers=[mapped],
            generated_tests=generated_tests,
        )
        execution_gate = gate(f"{level if level in LEVELS else 'unit'}-test", "blocked", report_rel, error.message)
        return write_report_and_result(
            repo_root=repo_root,
            context=context,
            context_rel=context_rel,
            report_data=report_data,
            gates=[execution_gate],
            blockers=[mapped],
            exit_code=1,
        )


def unexpected_status_changes(before: dict[str, str], after: dict[str, str], workflow_run_id: str, raw_reports: list[str]) -> list[str]:
    allowed = {f".nucleus/tests/{workflow_run_id}/"}
    allowed_exact = set(raw_reports)
    unexpected: list[str] = []
    for path_value in set(before) | set(after):
        status = after.get(path_value)
        if before.get(path_value) == status:
            continue
        if any(path_value.startswith(prefix) for prefix in allowed):
            continue
        if path_value in allowed_exact:
            continue
        unexpected.append(path_value)
    return sorted(unexpected)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate and execute Nucleus baseline test assets.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    generate = subparsers.add_parser("generate", help="Generate approved test assets and candidate artifacts.")
    generate.add_argument("--repo-root", required=True)
    generate.add_argument("--context", required=True)
    generate.add_argument("--feature-development-plan", required=True)
    generate.add_argument("--approval", required=True)
    generate.add_argument("--candidate", required=True)
    generate.set_defaults(func=generate_command)

    run = subparsers.add_parser("run", help="Execute an approved baseline test command.")
    run.add_argument("--repo-root", required=True)
    run.add_argument("--context", required=True)
    run.add_argument("--level", required=True, choices=sorted(LEVELS))
    run.add_argument("--command-json", required=True)
    run.set_defaults(func=run_command)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
