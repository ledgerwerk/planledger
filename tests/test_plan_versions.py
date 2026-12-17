from __future__ import annotations

from pathlib import Path

import pytest

from planledger import storage
from planledger.errors import PlanledgerError
from planledger.plan_store import version_snapshot_dir
from planledger.project_context import load_workspace
from planledger.storage import (
    load_plan,
    load_workshop,
    snapshot_version,
    snapshot_workshop_version,
)
from planledger.workshop_store import workshop_version_snapshot_dir


def test_versions_lists_snapshot_directories(
    initialized_workspace: Path, invoke
) -> None:
    create = invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "Add feature A",
        "--request",
        "Please review how we can add feature A.",
    )
    update = invoke(
        initialized_workspace,
        "plan",
        "component",
        "set",
        "summary",
        "--text",
        "Short summary.",
    )
    versions = invoke(initialized_workspace, "plan", "versions", "plan-0001")

    assert create.exit_code == 0, create.stdout
    assert update.exit_code == 0, update.stdout
    assert versions.exit_code == 0, versions.stdout
    assert "v0001" in versions.stdout
    assert "v0002" in versions.stdout


def test_versions_uses_active_plan(initialized_workspace: Path, invoke) -> None:
    invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "Active",
        "--request",
        "req",
    )
    result = invoke(
        initialized_workspace,
        "plan",
        "versions",
    )
    assert result.exit_code == 0, result.stdout
    assert "v0001" in result.stdout


def test_plan_and_workshop_snapshot_collisions_preserve_history(
    initialized_workspace: Path, invoke
) -> None:
    plan_result = invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "Snapshot collision",
        "--request",
        "Test immutable snapshots.",
    )
    workshop_result = invoke(
        initialized_workspace,
        "workshop",
        "create",
        "--title",
        "Workshop snapshot collision",
        "--request",
        "Test immutable workshop snapshots.",
    )
    assert plan_result.exit_code == 0, plan_result.stdout
    assert workshop_result.exit_code == 0, workshop_result.stdout

    workspace = load_workspace(initialized_workspace)
    plan = load_plan(workspace, "plan-0001")
    plan_snapshot = version_snapshot_dir(plan, plan.version)
    plan_before = {
        path.relative_to(plan_snapshot): path.read_bytes()
        for path in plan_snapshot.rglob("*")
        if path.is_file()
    }

    with pytest.raises(PlanledgerError) as plan_error:
        snapshot_version(plan)

    assert plan_error.value.code == "PLANLEDGER_VERSION_COLLISION"
    assert plan_before == {
        path.relative_to(plan_snapshot): path.read_bytes()
        for path in plan_snapshot.rglob("*")
        if path.is_file()
    }

    workshop = load_workshop(workspace, "workshop-0001")
    workshop_snapshot = workshop_version_snapshot_dir(workshop, workshop.version)
    workshop_before = {
        path.relative_to(workshop_snapshot): path.read_bytes()
        for path in workshop_snapshot.rglob("*")
        if path.is_file()
    }

    with pytest.raises(PlanledgerError) as workshop_error:
        snapshot_workshop_version(workshop)

    assert workshop_error.value.code == "PLANLEDGER_VERSION_COLLISION"
    assert workshop_before == {
        path.relative_to(workshop_snapshot): path.read_bytes()
        for path in workshop_snapshot.rglob("*")
        if path.is_file()
    }


def test_failed_snapshot_copy_cleans_temporary_directory(
    initialized_workspace: Path, invoke, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "Snapshot cleanup",
        "--request",
        "Test failed snapshot cleanup.",
    )
    assert result.exit_code == 0, result.stdout

    workspace = load_workspace(initialized_workspace)
    plan = load_plan(workspace, "plan-0001")
    plan.metadata["version"] = plan.version + 1
    target = version_snapshot_dir(plan, plan.version)
    assert not target.exists()

    def fail_manifest_write(_path: Path, _document: dict[str, object]) -> None:
        raise OSError("injected snapshot failure")

    monkeypatch.setattr(storage, "_write_yaml", fail_manifest_write)

    with pytest.raises(OSError, match="injected snapshot failure"):
        snapshot_version(plan)

    assert not target.exists()
    assert list(target.parent.glob(f".{target.name}.tmp-*")) == []
