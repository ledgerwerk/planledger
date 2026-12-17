from __future__ import annotations

import json
import re
from pathlib import Path

from planledger.bundle import load_bundle, validate_structured_plan_bundle
from planledger.cli import app
from planledger.storage import initialize_project, load_component_content, load_plan


def test_bundle_dry_run_create_and_single_increment_update(
    tmp_path: Path, invoke
) -> None:
    workspace = initialize_project(tmp_path, "Test Project", create_sibling_store=True)
    create_bundle = tmp_path / "create.json"
    create_bundle.write_text(
        json.dumps(
            {
                "schema": "planledger.structured_plan.v1",
                "operation": "create",
                "plan": {
                    "title": "Add feature A",
                    "status": "new",
                    "request": "Please review how we can add feature A.",
                    "components": {
                        "summary": "Short summary.",
                        "context": "Repository context.",
                    },
                },
            }
        ),
        encoding="utf-8",
    )

    dry_run = invoke(
        tmp_path, "plan", "apply", "--file", str(create_bundle), "--dry-run"
    )

    assert dry_run.exit_code == 0, dry_run.stdout
    assert not (tmp_path / ".planledger" / "plans" / "plan-0001").exists()

    applied = invoke(tmp_path, "plan", "apply", "--file", str(create_bundle))

    assert applied.exit_code == 0, applied.stdout

    update_bundle = tmp_path / "update.json"
    update_bundle.write_text(
        json.dumps(
            {
                "schema": "planledger.structured_plan.v1",
                "operation": "update",
                "plan_id": "plan-0001",
                "reason": "Human requested a refinement.",
                "components": {
                    "summary": "Updated summary.",
                    "todo_items": "1. Update storage.\n2. Update CLI.",
                },
            }
        ),
        encoding="utf-8",
    )
    updated = invoke(tmp_path, "plan", "apply", "--file", str(update_bundle))
    plan = load_plan(workspace, "plan-0001")

    assert updated.exit_code == 0, updated.stdout
    assert plan.version == 2
    assert (
        load_component_content(plan, "request")
        == "Please review how we can add feature A."
    )
    assert load_component_content(plan, "summary") == "Updated summary."


def test_bundle_validation_rejects_unknown_components_and_invalid_statuses(
    initialized_workspace: Path, invoke, tmp_path: Path
) -> None:
    bundle_path = tmp_path / "invalid.json"
    bundle_path.write_text(
        json.dumps(
            {
                "schema": "planledger.structured_plan.v1",
                "operation": "create",
                "plan": {
                    "title": "Add feature A",
                    "status": "invalid",
                    "request": "Please review how we can add feature A.",
                    "components": {
                        "unknown_component": "text",
                    },
                },
            }
        ),
        encoding="utf-8",
    )

    result = invoke(
        initialized_workspace,
        "plan",
        "apply",
        "--file",
        str(bundle_path),
        "--dry-run",
    )

    assert result.exit_code != 0
    assert "invalid" in result.stdout.lower()
    assert "unknown component key" in result.stdout.lower()


def test_plan_apply_reads_bundle_from_stdin(tmp_path: Path, runner) -> None:
    sibling = tmp_path.parent / "ledger"
    sibling.mkdir(exist_ok=True)
    init = runner.invoke(
        app,
        [
            "--cwd",
            str(tmp_path),
            "init",
            "--project-name",
            "Bundle Stdin",
            "--create-external-store",
        ],
    )
    from planledger.project_context import load_workspace

    ws = load_workspace(tmp_path)
    legacy = tmp_path / ".planledger"
    if not legacy.exists():
        try:
            legacy.symlink_to(ws.data_root)
        except (OSError, NotImplementedError):
            pass
    bundle = {
        "schema": "planledger.structured_plan.v1",
        "operation": "create",
        "plan": {
            "title": "Bundle stdin",
            "request": "Create from stdin.",
            "components": {
                "summary": "Created through stdin bundle.",
            },
        },
    }
    apply = runner.invoke(
        app,
        ["--cwd", str(tmp_path), "plan", "apply", "--file", "-"],
        input=json.dumps(bundle),
    )

    assert init.exit_code == 0, init.stdout
    assert apply.exit_code == 0, apply.stdout
    assert (
        tmp_path
        / ".planledger"
        / "plans"
        / "plan-0001"
        / "components"
        / "10-executive-verdict.md"
    ).read_text() == "Created through stdin bundle."

    yaml_update = """\
schema: planledger.structured_plan.v1
operation: update
plan_id: plan-0001
reason: Update the stdin-created plan.
components:
  summary: |
    Updated through YAML stdin.
    This is the second line.
"""
    yaml_apply = runner.invoke(
        app,
        ["--cwd", str(tmp_path), "plan", "apply", "--file", "-"],
        input=yaml_update,
    )
    assert yaml_apply.exit_code == 0, yaml_apply.stdout
    updated_plan = load_plan(ws, "plan-0001")
    assert (
        load_component_content(updated_plan, "summary")
        == "Updated through YAML stdin.\nThis is the second line.\n"
    )


def test_bundle_update_accepts_global_ref_and_dry_run_returns_derived_ref(
    tmp_path: Path,
    invoke_json,
) -> None:
    workspace = initialize_project(tmp_path, "Test Project", create_sibling_store=True)
    create_bundle = {
        "schema": "planledger.structured_plan.v1",
        "operation": "create",
        "plan": {"title": "Bundle refs", "request": "Create a plan."},
    }
    create_path = tmp_path / "create-ref.json"
    create_path.write_text(json.dumps(create_bundle), encoding="utf-8")
    created, _ = invoke_json(tmp_path, "plan", "apply", "--file", str(create_path))
    assert created.exit_code == 0, created.stdout

    update_bundle = {
        "schema": "planledger.structured_plan.v1",
        "operation": "update",
        "plan_id": "pl:plan-0001",
        "reason": "Use a global selector.",
        "components": {"summary": "Updated through a global ref."},
    }
    update_path = tmp_path / "update-ref.json"
    update_path.write_text(json.dumps(update_bundle), encoding="utf-8")
    dry_run, payload = invoke_json(
        tmp_path,
        "plan",
        "apply",
        "--file",
        str(update_path),
        "--dry-run",
    )

    assert dry_run.exit_code == 0, dry_run.stdout
    assert payload["result"]["plan_id"] == "plan-0001"
    assert payload["result"]["global_ref"] == "pl:plan-0001"
    assert load_plan(workspace, "plan-0001").version == 1


def test_bundle_update_rejects_foreign_ref(tmp_path: Path, invoke_json) -> None:
    initialize_project(tmp_path, "Test Project", create_sibling_store=True)
    bundle = {
        "schema": "planledger.structured_plan.v1",
        "operation": "update",
        "plan_id": "tl:task-0001",
        "reason": "Invalid foreign ref.",
    }
    path = tmp_path / "foreign-ref.json"
    path.write_text(json.dumps(bundle), encoding="utf-8")

    result, payload = invoke_json(
        tmp_path,
        "plan",
        "apply",
        "--file",
        str(path),
        "--dry-run",
    )

    assert result.exit_code != 0
    assert payload["error"]["code"] == "invalid_bundle"


def test_yaml_bundle_update_preserves_multiline_values(tmp_path: Path, invoke) -> None:
    workspace = initialize_project(tmp_path, "Test Project", create_sibling_store=True)
    created = invoke(
        tmp_path,
        "plan",
        "create",
        "--title",
        "YAML update",
        "--request",
        "Create a plan for YAML testing.",
    )
    assert created.exit_code == 0, created.stdout

    bundle_path = tmp_path / "update.yaml"
    bundle_path.write_text(
        """schema: planledger.structured_plan.v1
operation: update
plan_id: plan-0001
reason: Preserve multiline component values.
components:
  summary: |
    First summary line.
    Second summary line.
  context: >
    Folded context line
    continues here.
""",
        encoding="utf-8",
    )
    updated = invoke(tmp_path, "plan", "apply", "--file", str(bundle_path))
    assert updated.exit_code == 0, updated.stdout

    plan = load_plan(workspace, "plan-0001")
    assert load_component_content(plan, "summary") == (
        "First summary line.\nSecond summary line.\n"
    )
    assert load_component_content(plan, "context") == (
        "Folded context line continues here.\n"
    )


def test_load_bundle_uses_json_then_yaml_for_unknown_extensions(tmp_path: Path) -> None:
    path = tmp_path / "bundle.data"
    json_bundle = {
        "schema": "planledger.structured_plan.v1",
        "operation": "update",
        "plan_id": "plan-0001",
        "reason": "JSON remains supported.",
    }
    path.write_text(json.dumps(json_bundle), encoding="utf-8")
    assert load_bundle(path) == json_bundle

    path.write_text(
        """schema: planledger.structured_plan.v1
operation: update
plan_id: plan-0001
reason: YAML fallback.
components:
  summary: |
    YAML first line.
    YAML second line.
""",
        encoding="utf-8",
    )
    loaded = load_bundle(path)
    assert loaded["components"]["summary"] == ("YAML first line.\nYAML second line.\n")

    yml_path = tmp_path / "bundle.yml"
    yml_path.write_text(
        "schema: planledger.structured_plan.v1\n"
        "operation: update\n"
        "plan_id: plan-0001\n"
        "reason: Test yml extension.\n",
        encoding="utf-8",
    )
    assert load_bundle(yml_path)["reason"] == "Test yml extension."


def test_malformed_yaml_bundle_has_a_clear_error(
    initialized_workspace: Path, invoke_json, tmp_path: Path
) -> None:
    bundle_path = tmp_path / "malformed.yaml"
    bundle_path.write_text("schema: [unterminated\n", encoding="utf-8")

    result, payload = invoke_json(
        initialized_workspace,
        "plan",
        "apply",
        "--file",
        str(bundle_path),
        "--dry-run",
    )
    assert result.exit_code != 0
    assert payload["error"]["code"] == "invalid_bundle"
    assert "Bundle is not valid YAML" in payload["error"]["message"]


def test_bundle_update_requires_a_reason(
    initialized_workspace: Path, invoke, invoke_json, tmp_path: Path
) -> None:
    created = invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "Reason validation",
        "--request",
        "Create a plan for reason validation.",
    )
    assert created.exit_code == 0, created.stdout

    bundle_path = tmp_path / "missing-reason.yaml"
    bundle_path.write_text(
        """schema: planledger.structured_plan.v1
operation: update
plan_id: plan-0001
components:
  summary: An update without a reason.
""",
        encoding="utf-8",
    )
    result, payload = invoke_json(
        initialized_workspace,
        "plan",
        "apply",
        "--file",
        str(bundle_path),
        "--dry-run",
    )
    assert result.exit_code != 0
    assert payload["error"]["code"] == "invalid_bundle"
    assert "Update bundles require reason." in payload["error"]["remediation"]


def test_readme_and_cli_bundle_examples_parse_with_production_loader(
    tmp_path: Path,
) -> None:
    repository = Path(__file__).parents[1]
    documentation = {
        repository / "README.md": re.compile(
            r"cat <<'(?P<format>JSON|YAML)' \| planledger plan apply --file "
            r"-(?: --dry-run)?\n"
            r"(?P<body>.*?)\n(?P=format)\b",
            re.DOTALL,
        ),
        repository / "docs" / "cli.md": re.compile(
            r"```(?P<format>json|yaml)\s*\n(?P<body>.*?)\n```",
            re.DOTALL | re.IGNORECASE,
        ),
    }
    examples: list[tuple[str, str]] = []
    for path, pattern in documentation.items():
        content = path.read_text(encoding="utf-8")
        for match in pattern.finditer(content):
            body = match.group("body")
            if "planledger.structured_plan.v1" in body:
                examples.append((match.group("format").lower(), body))

    assert len(examples) >= 4
    for index, (format_name, content) in enumerate(examples):
        bundle_path = tmp_path / f"documented-{index}.{format_name}"
        bundle_path.write_text(content, encoding="utf-8")
        bundle = load_bundle(bundle_path)
        assert bundle["operation"] == "update"
        assert bundle["reason"].strip()
        assert validate_structured_plan_bundle(bundle) == []
