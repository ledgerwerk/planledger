from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import yaml

from planledger.plan_store import version_snapshot_dir
from planledger.project_context import load_workspace
from planledger.storage import list_versions, load_component_content, load_plan

_FIRST_WRITER_SCRIPT = """
import sys
import time
from pathlib import Path

from planledger import cli

entered = Path(sys.argv.pop(1))
release = Path(sys.argv.pop(1))
original_set_component = cli.set_component

def blocked_set_component(workspace, *args, **kwargs):
    entered.touch()
    while not release.exists():
        time.sleep(0.005)
    return original_set_component(workspace, *args, **kwargs)

cli.set_component = blocked_set_component
from planledger.launcher import main
main()
"""


def _cli_command(workspace: Path, component: str, text: str, reason: str) -> list[str]:
    return [
        sys.executable,
        "-c",
        "from planledger.launcher import main; main()",
        "--cwd",
        str(workspace),
        "--json",
        "plan",
        "component",
        "set",
        component,
        "--plan",
        "plan-0001",
        "--text",
        text,
        "--reason",
        reason,
    ]


def test_concurrent_component_writes_are_serialized(
    initialized_workspace: Path, invoke, tmp_path: Path
) -> None:
    created = invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "Concurrent writes",
        "--request",
        "Check write serialization.",
    )
    assert created.exit_code == 0, created.stdout

    entered = tmp_path / "first-writer-entered"
    release = tmp_path / "release-first-writer"
    first_command = [
        sys.executable,
        "-c",
        _FIRST_WRITER_SCRIPT,
        str(entered),
        str(release),
        "--cwd",
        str(initialized_workspace),
        "--json",
        "plan",
        "component",
        "set",
        "summary",
        "--plan",
        "plan-0001",
        "--text",
        "Concurrent summary.",
        "--reason",
        "first writer",
    ]
    repository_root = Path(__file__).resolve().parents[1]
    first = subprocess.Popen(
        first_command,
        cwd=repository_root,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.monotonic() + 15
        while not entered.exists() and first.poll() is None:
            if time.monotonic() >= deadline:
                raise AssertionError("first writer did not enter the mutation")
            time.sleep(0.01)
        assert entered.exists(), "first writer exited before entering the mutation"

        second = subprocess.run(
            _cli_command(
                initialized_workspace,
                "approach",
                "Concurrent approach.",
                "second writer",
            ),
            cwd=repository_root,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        assert second.returncode != 0
        assert json.loads(second.stdout)["error"]["code"] == "PLANLEDGER_ACTIVE_WRITER"
    finally:
        release.touch()
        first_stdout, first_stderr = first.communicate(timeout=30)

    assert first.returncode == 0, first_stdout + first_stderr

    retry = subprocess.run(
        _cli_command(
            initialized_workspace,
            "approach",
            "Concurrent approach.",
            "retry after first writer",
        ),
        cwd=repository_root,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert retry.returncode == 0, retry.stdout + retry.stderr

    workspace = load_workspace(initialized_workspace)
    plan = load_plan(workspace, "plan-0001")
    assert load_component_content(plan, "summary").strip() == "Concurrent summary."
    assert load_component_content(plan, "approach").strip() == "Concurrent approach."
    assert list_versions(plan) == ["v0001", "v0002", "v0003"]

    for label in list_versions(plan):
        snapshot = version_snapshot_dir(plan, int(label.removeprefix("v")))
        assert (snapshot / "plan.yaml").is_file()
        assert (snapshot / "manifest.yaml").is_file()
        assert (snapshot / "components").is_dir()
        manifest = yaml.safe_load((snapshot / "manifest.yaml").read_text())
        assert manifest["version"] == int(label.removeprefix("v"))
        for spec in plan.components.values():
            assert (snapshot / spec.path).is_file()

    validation = invoke(initialized_workspace, "plan", "validate", "plan-0001")
    assert validation.exit_code == 0, validation.stdout
    assert "valid" in validation.stdout.lower()
