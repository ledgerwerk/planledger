"""Wire the Planledger write lock into mutating CLI commands.

Read-only commands (``status``, ``info``, ``doctor``, ``storage where``,
``storage validate``, bare ``migrate``, ``plan list``, ``plan show``,
``plan versions``, ``plan diff``, ``workshop list``, ``workshop show``)
must not acquire the lock. All other mutating commands wrap their body in
``with_planledger_write_lock`` so concurrent writers block before the
mutation begins and the lock releases on exit.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TypeVar

from planledger.errors import PlanledgerError
from planledger.models import AppContext
from planledger.project_context import Workspace
from planledger.storage import (
    load_workspace,
    workspace_root_from_context,
)
from planledger.write_lock import acquire_planledger_write_lock

T = TypeVar("T")


@contextmanager
def with_planledger_write_lock(
    project_root: Path,
    *,
    command: str,
    project_uuid: str,
) -> Iterator[None]:
    """Acquire the Planledger write lock for the duration of the body.

    See plan section 15. The context manager releases the lock on exit and
    does not delete another live process's lock.
    """
    with acquire_planledger_write_lock(
        project_root, command=command, project_uuid=project_uuid
    ):
        yield


def _run_locked_mutation(
    project_root: Path,
    *,
    command: str,
    project_uuid: str,
    fn: Callable[[], T],
) -> T:
    try:
        with with_planledger_write_lock(
            project_root, command=command, project_uuid=project_uuid
        ):
            return fn()
    except PlanledgerError as exc:
        if exc.code != "PLANLEDGER_STORAGE_MIGRATION_ACTIVE_WRITER":
            raise
        raise PlanledgerError(
            "PLANLEDGER_ACTIVE_WRITER",
            "Another Planledger writer is active.",
            remediation=["Wait for the active writer to finish and retry."],
            details=exc.details,
        ) from exc


def run_workspace_mutation(
    app_ctx: AppContext,
    *,
    command: str,
    fn: Callable[[Workspace], T],
) -> T:
    """Run a mutation with a freshly resolved workspace under the write lock.

    Resolve the project identity first so the lock can be attributed, then
    reload the workspace after acquiring the lock and pass that instance to
    the mutation body.
    """
    initial_workspace = load_workspace(app_ctx)
    return _run_locked_mutation(
        initial_workspace.project_root,
        command=command,
        project_uuid=initial_workspace.project_uuid,
        fn=lambda: fn(load_workspace(app_ctx)),
    )


def run_project_mutation(
    app_ctx: AppContext,
    *,
    command: str,
    fn: Callable[[], T],
) -> T:
    """Run a project-configuration mutation under the write lock."""
    project_root = workspace_root_from_context(app_ctx)
    try:
        workspace = load_workspace(app_ctx)
    except PlanledgerError:
        project_uuid = "pending"
    else:
        project_root = workspace.project_root
        project_uuid = workspace.project_uuid
    return _run_locked_mutation(
        project_root,
        command=command,
        project_uuid=project_uuid,
        fn=fn,
    )


def require_quiescent(project_root: Path) -> None:
    """Reject mutating flows when another live writer holds the lock.

    Used by ``migrate apply`` before copy and immediately before activation.
    """
    from planledger.write_lock import require_planledger_quiescent

    try:
        require_planledger_quiescent(project_root)
    except PlanledgerError:
        raise
    except Exception as exc:  # pragma: no cover - defensive
        raise PlanledgerError(
            "PLANLEDGER_STORAGE_MIGRATION_ACTIVE_WRITER",
            "Planledger quiescence check failed.",
            details={"reason": str(exc)},
        ) from exc


__all__ = [
    "require_quiescent",
    "run_project_mutation",
    "run_workspace_mutation",
    "with_planledger_write_lock",
]
