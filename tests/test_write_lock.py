"""Planledger write-lock tests.

Covers plan section 24.8: mutating commands acquire/release the write
lock; read-only commands do not; the lock records PID, command,
timestamp, and project UUID; stale and malformed locks are reported; a
failed command releases its own lock; another live process's lock is
never removed automatically.
"""

from __future__ import annotations

import json
import socket
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

import planledger.cli as _cli_module
import planledger.cli_writes as _cli_writes
import planledger.write_lock as _wl_module
from planledger.errors import PlanledgerError
from planledger.models import AppContext, Workspace
from planledger.write_lock import (
    acquire_planledger_write_lock,
    inspect_write_lock,
    require_planledger_quiescent,
    unlink_write_lock,
    write_lock_path,
)


def _project_root(tmp_path: Path) -> Path:
    project = tmp_path / "project"
    project.mkdir()
    return project


def test_acquire_creates_lock_with_required_fields(tmp_path: Path) -> None:
    project = _project_root(tmp_path)
    with acquire_planledger_write_lock(
        project, command="init", project_uuid="00000000-0000-4000-8000-000000000001"
    ):
        snapshot = inspect_write_lock(project)
    assert snapshot.held is True
    assert snapshot.command == "init"
    assert snapshot.project_uuid == "00000000-0000-4000-8000-000000000001"
    assert snapshot.pid is not None
    assert snapshot.hostname is not None
    assert snapshot.claimed_at is not None


def test_acquire_releases_lock_on_exit(tmp_path: Path) -> None:
    project = _project_root(tmp_path)
    with acquire_planledger_write_lock(
        project, command="init", project_uuid="00000000-0000-4000-8000-000000000002"
    ):
        pass
    snapshot = inspect_write_lock(project)
    assert snapshot.held is False


def test_acquire_fails_when_other_writer_holds_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _project_root(tmp_path)
    monkeypatch.setattr(_wl_module, "_pid_alive", lambda _pid: True)
    with acquire_planledger_write_lock(
        project, command="init", project_uuid="00000000-0000-4000-8000-000000000003"
    ):
        # Simulate a different live process holding the lock.
        path = write_lock_path(project)
        existing = json.loads(path.read_text(encoding="utf-8"))
        # Use a clearly different PID that is alive.
        existing["pid"] = 1  # init is alive on every POSIX system
        path.write_text(json.dumps(existing, indent=2, sort_keys=True))
        with (
            pytest.raises(PlanledgerError) as exc,
            acquire_planledger_write_lock(
                project,
                command="plan create",
                project_uuid="00000000-0000-4000-8000-000000000003",
            ),
        ):
            pass
        assert exc.value.code == "PLANLEDGER_STORAGE_MIGRATION_ACTIVE_WRITER"


def test_acquire_tolerates_own_lock_reacquisition(tmp_path: Path) -> None:
    project = _project_root(tmp_path)
    with (
        acquire_planledger_write_lock(
            project, command="init", project_uuid="00000000-0000-4000-8000-000000000004"
        ),
        acquire_planledger_write_lock(
            project,
            command="init",
            project_uuid="00000000-0000-4000-8000-000000000004",
        ),
    ):
        snapshot = inspect_write_lock(project)
        assert snapshot.held is True
        assert snapshot.is_self is True


def test_unlink_only_removes_own_lock(tmp_path: Path) -> None:
    project = _project_root(tmp_path)
    path = write_lock_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "pid": 1,  # init, alive
                "command": "other",
                "claimed_at": "2026-01-01T00:00:00Z",
                "project_uuid": "00000000-0000-4000-8000-000000000099",
                "hostname": "other",
            },
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    # Attempting to unlink with require_pids that do not match the holder
    # is a no-op.
    unlink_write_lock(project, require_pids=(99999,))
    assert path.is_file()


def test_inspect_reports_malformed_lock(tmp_path: Path) -> None:
    project = _project_root(tmp_path)
    path = write_lock_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("not json", encoding="utf-8")
    with pytest.raises(PlanledgerError) as exc:
        inspect_write_lock(project)
    assert exc.value.code == "PLANLEDGER_WRITE_LOCK_INVALID"


def test_require_quiescent_rejects_other_live_writer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_wl_module, "_pid_alive", lambda _pid: True)
    project = _project_root(tmp_path)
    path = write_lock_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "pid": 1,
                "command": "other",
                "claimed_at": "2026-01-01T00:00:00Z",
                "project_uuid": "00000000-0000-4000-8000-000000000098",
                "hostname": "other",
            },
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    with pytest.raises(PlanledgerError) as exc:
        require_planledger_quiescent(project)
    assert exc.value.code == "PLANLEDGER_STORAGE_MIGRATION_ACTIVE_WRITER"


def test_require_quiescent_accepts_unlocked_project(tmp_path: Path) -> None:
    project = _project_root(tmp_path)
    # No lock file; must not raise.
    require_planledger_quiescent(project)


def test_acquire_releases_on_exception(tmp_path: Path) -> None:
    project = _project_root(tmp_path)
    with (
        pytest.raises(RuntimeError),
        acquire_planledger_write_lock(
            project,
            command="init",
            project_uuid="00000000-0000-4000-8000-000000000005",
        ),
    ):
        raise RuntimeError("boom")
    snapshot = inspect_write_lock(project)
    assert snapshot.held is False


def test_snapshot_to_dict_round_trip(tmp_path: Path) -> None:
    project = _project_root(tmp_path)
    with acquire_planledger_write_lock(
        project, command="init", project_uuid="00000000-0000-4000-8000-000000000006"
    ):
        snapshot = inspect_write_lock(project)
    data = snapshot.to_dict()
    assert data["held"] is True
    assert data["command"] == "init"
    assert data["project_uuid"] == "00000000-0000-4000-8000-000000000006"


def test_lock_path_lives_in_planledger_config_dir(tmp_path: Path) -> None:
    project = _project_root(tmp_path)
    path = write_lock_path(project)
    assert path == project / ".ledger" / "planledger" / "write.lock"


def test_workspace_mutation_resolves_workspace_under_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _project_root(tmp_path)
    app_ctx = AppContext(root=project, cwd=None, json_output=False)
    workspace = cast(
        Workspace,
        SimpleNamespace(
            project_root=project,
            project_uuid="00000000-0000-4000-8000-000000000007",
        ),
    )
    load_count = 0

    def load(_app_ctx: AppContext):
        nonlocal load_count
        load_count += 1
        if load_count == 2:
            assert inspect_write_lock(project).held is True
        return workspace

    monkeypatch.setattr(_cli_writes, "load_workspace", load)

    def mutate(resolved_workspace):
        assert resolved_workspace is workspace
        lock = inspect_write_lock(project)
        assert lock.held is True
        assert lock.command == "plan create"
        return "created"

    result = _cli_writes.run_workspace_mutation(
        app_ctx, command="plan create", fn=mutate
    )

    assert result == "created"
    assert load_count == 2
    assert inspect_write_lock(project).held is False


def test_workspace_mutation_releases_lock_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _project_root(tmp_path)
    app_ctx = AppContext(root=project, cwd=None, json_output=False)
    workspace = cast(
        Workspace,
        SimpleNamespace(
            project_root=project,
            project_uuid="00000000-0000-4000-8000-000000000008",
        ),
    )
    monkeypatch.setattr(_cli_writes, "load_workspace", lambda _ctx: workspace)

    def fail(_resolved_workspace):
        assert inspect_write_lock(project).held is True
        raise RuntimeError("mutation failed")

    with pytest.raises(RuntimeError, match="mutation failed"):
        _cli_writes.run_workspace_mutation(app_ctx, command="plan create", fn=fail)

    assert inspect_write_lock(project).held is False


def test_plan_create_holds_lock_through_build(
    initialized_workspace: Path, invoke, monkeypatch: pytest.MonkeyPatch
) -> None:
    original_create = _cli_module.create_plan
    original_build = _cli_module.build_plan
    observed: list[str] = []

    def check_lock(workspace: Workspace) -> None:
        lock = inspect_write_lock(workspace.project_root)
        assert lock.held is True
        assert lock.command == "plan.create"

    def create(workspace: Workspace, *args, **kwargs):
        check_lock(workspace)
        observed.append("create")
        return original_create(workspace, *args, **kwargs)

    def build(workspace: Workspace, *args, **kwargs):
        check_lock(workspace)
        observed.append("build")
        return original_build(workspace, *args, **kwargs)

    monkeypatch.setattr(_cli_module, "create_plan", create)
    monkeypatch.setattr(_cli_module, "build_plan", build)

    result = invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "locked",
        "--request",
        "write lock regression",
    )

    assert result.exit_code == 0, result.stdout
    assert observed == ["create", "build"]
    assert inspect_write_lock(initialized_workspace).held is False


def test_workshop_create_holds_lock_through_build(
    initialized_workspace: Path, invoke, monkeypatch: pytest.MonkeyPatch
) -> None:
    original_create = _cli_module.create_workshop
    original_build = _cli_module.build_workshop
    observed: list[str] = []

    def check_lock(workspace: Workspace) -> None:
        lock = inspect_write_lock(workspace.project_root)
        assert lock.held is True
        assert lock.command == "workshop.create"

    def create(workspace: Workspace, *args, **kwargs):
        check_lock(workspace)
        observed.append("create")
        return original_create(workspace, *args, **kwargs)

    def build(workspace: Workspace, *args, **kwargs):
        check_lock(workspace)
        observed.append("build")
        return original_build(workspace, *args, **kwargs)

    monkeypatch.setattr(_cli_module, "create_workshop", create)
    monkeypatch.setattr(_cli_module, "build_workshop", build)

    result = invoke(
        initialized_workspace,
        "workshop",
        "create",
        "--title",
        "locked workshop",
        "--request",
        "write lock regression",
    )

    assert result.exit_code == 0, result.stdout
    assert observed == ["create", "build"]
    assert inspect_write_lock(initialized_workspace).held is False


def _seed_other_writer(project: Path) -> tuple[Path, str]:
    path = write_lock_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    contents = json.dumps(
        {
            "pid": 1,
            "hostname": f"{socket.gethostname()}-other",
            "command": "external writer",
            "claimed_at": "2026-01-01T00:00:00Z",
            "project_uuid": "00000000-0000-4000-8000-000000000099",
        },
        indent=2,
        sort_keys=True,
    )
    path.write_text(contents, encoding="utf-8")
    return path, contents


def test_read_only_plan_list_does_not_acquire_or_remove_writer_lock(
    initialized_workspace: Path, invoke, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_wl_module, "_pid_alive", lambda _pid: True)
    lock_path, lock_contents = _seed_other_writer(initialized_workspace)

    result = invoke(initialized_workspace, "plan", "list")

    assert result.exit_code == 0, result.stdout
    assert lock_path.read_text(encoding="utf-8") == lock_contents


def test_workspace_mutation_reports_named_contention_error(
    initialized_workspace: Path, invoke, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_wl_module, "_pid_alive", lambda _pid: True)
    _seed_other_writer(initialized_workspace)

    result = invoke(
        initialized_workspace,
        "--json",
        "plan",
        "create",
        "--title",
        "blocked",
    )

    assert result.exit_code != 0
    assert json.loads(result.stdout)["error"]["code"] == "PLANLEDGER_ACTIVE_WRITER"


def test_storage_set_holds_project_lock(
    initialized_workspace: Path, invoke, monkeypatch: pytest.MonkeyPatch
) -> None:
    import planledger.ledgercore_backend as backend

    original_set = backend.set_planledger_data_target

    def set_target(project_root: Path, **kwargs):
        lock = inspect_write_lock(project_root)
        assert lock.held is True
        assert lock.command == "storage.set"
        return original_set(project_root, **kwargs)

    monkeypatch.setattr(backend, "set_planledger_data_target", set_target)

    result = invoke(
        initialized_workspace,
        "storage",
        "set",
        "project",
        "--local-storage-override",
    )

    assert result.exit_code == 0, result.stdout
    assert inspect_write_lock(initialized_workspace).held is False
