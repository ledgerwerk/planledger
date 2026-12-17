from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from planledger.bundle import load_bundle
from planledger.cli import app

REPO_ROOT = Path(__file__).resolve().parents[1]


def _documented_heredoc_bundle(relative_path: str) -> str:
    source = (REPO_ROOT / relative_path).read_text(encoding="utf-8")
    match = re.search(
        r"cat <<'YAML' \| planledger plan apply --file -\n(.*?)\nYAML",
        source,
        re.DOTALL,
    )
    assert match is not None, f"No documented YAML apply bundle in {relative_path}"
    return match.group(1)


def _documented_cli_yaml_bundle() -> str:
    source = (REPO_ROOT / "docs" / "cli.md").read_text(encoding="utf-8")
    match = re.search(r"```yaml\n(.*?)\n```", source, re.DOTALL)
    assert match is not None, "No YAML bundle example in docs/cli.md"
    return match.group(1)


def _create_scratch_workspace(tmp_path: Path, runner: CliRunner) -> Path:
    project = tmp_path / "project"
    project.mkdir()
    (tmp_path / "ledger").mkdir()
    result = runner.invoke(
        app,
        [
            "--cwd",
            str(project),
            "init",
            "--project-name",
            "Documentation contract",
            "--create-external-store",
        ],
    )
    assert result.exit_code == 0, result.stdout

    from tests.conftest import configure_prompt_profile

    configure_prompt_profile(
        project,
        enabled=False,
        required_question_topics=[],
    )
    return project


def _invoke(runner: CliRunner, project: Path, *args: str, input: str | None = None):
    return runner.invoke(app, ["--cwd", str(project), *args], input=input)


@pytest.mark.parametrize(
    ("relative_path", "request_args", "export_args"),
    [
        (
            "README.md",
            ("--request-file", "planning/review-request.md"),
            ("--out", "storage_migration_implementation_brief.md"),
        ),
        (
            "docs/quickstart.md",
            ("--request", "Please review how we can add feature A."),
            (),
        ),
    ],
)
def test_documented_batch_workflow_runs_to_export(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    runner: CliRunner,
    relative_path: str,
    request_args: tuple[str, ...],
    export_args: tuple[str, ...],
) -> None:
    project = _create_scratch_workspace(tmp_path, runner)
    monkeypatch.chdir(project)
    if "--request-file" in request_args:
        request_file = project / "planning" / "review-request.md"
        request_file.parent.mkdir()
        request_file.write_text("Review the storage migration.", encoding="utf-8")

    created = _invoke(
        runner,
        project,
        "plan",
        "create",
        "--title",
        "Documentation contract plan",
        *request_args,
    )
    assert created.exit_code == 0, created.stdout

    bundle = _documented_heredoc_bundle(relative_path)
    applied = _invoke(
        runner,
        project,
        "plan",
        "apply",
        "--file",
        "-",
        input=bundle,
    )
    assert applied.exit_code == 0, applied.stdout

    for command in (
        ("plan", "build"),
        ("plan", "validate"),
        ("plan", "status", "done", "--reason", "Ready for coding agent handoff."),
        ("plan", "export", *export_args),
    ):
        result = _invoke(runner, project, *command)
        assert result.exit_code == 0, result.stdout

    if export_args:
        assert (project / export_args[-1]).is_file()


def test_cli_reference_yaml_bundle_loads_and_dry_runs(
    tmp_path: Path,
    runner: CliRunner,
) -> None:
    project = _create_scratch_workspace(tmp_path, runner)
    created = _invoke(
        runner,
        project,
        "plan",
        "create",
        "--title",
        "CLI reference contract",
        "--request",
        "Review the migration path.",
    )
    assert created.exit_code == 0, created.stdout

    bundle_path = tmp_path / "cli-example.yaml"
    bundle_path.write_text(_documented_cli_yaml_bundle(), encoding="utf-8")
    bundle: dict[str, Any] = load_bundle(bundle_path)
    assert bundle["operation"] == "update"
    assert bundle["plan_id"] == "plan-0001"
    assert bundle["reason"]

    result = _invoke(
        runner,
        project,
        "plan",
        "apply",
        "--file",
        str(bundle_path),
        "--dry-run",
    )
    assert result.exit_code == 0, result.stdout


def test_cli_reference_component_set_signature_executes(
    tmp_path: Path,
    runner: CliRunner,
) -> None:
    project = _create_scratch_workspace(tmp_path, runner)
    created = _invoke(
        runner,
        project,
        "plan",
        "create",
        "--title",
        "Component command contract",
        "--request",
        "Review the migration path.",
    )
    assert created.exit_code == 0, created.stdout

    cli_reference = (REPO_ROOT / "docs" / "cli.md").read_text(encoding="utf-8")
    assert "planledger plan component set COMPONENT [--plan PLAN_ID]" in cli_reference
    result = _invoke(
        runner,
        project,
        "plan",
        "component",
        "set",
        "summary",
        "--plan",
        "plan-0001",
        "--text",
        "A documented component update.",
        "--reason",
        "Verify the documented component-first command.",
    )
    assert result.exit_code == 0, result.stdout

    shown = _invoke(
        runner,
        project,
        "plan",
        "component",
        "show",
        "summary",
        "--plan",
        "plan-0001",
    )
    assert shown.exit_code == 0, shown.stdout
    assert "A documented component update." in shown.stdout
