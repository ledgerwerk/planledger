from __future__ import annotations

from pathlib import Path

from planledger.guardrails import (
    count_resolved_required_questions,
    infer_untagged_resolved_required_question_topics,
    resolved_required_question_topics,
    unresolved_required_question_topics,
    unresolved_required_questions,
    validate_handoff_contents,
)


def _valid_contents() -> dict[str, str]:
    return {
        "summary": "**Ready for implementation.**",
        "context": (
            "| Area | Finding | Evidence |\n|---|---|---|\n"
            "| CLI | Existing CLI. | `planledger/cli.py` |"
        ),
        "approach": "Use storage-level validation and keep rendering deterministic.",
        "todo_items": (
            "### TODO-001: Add guardrails\n\n"
            "**Target files**\n\n"
            "- [`planledger/storage.py`](planledger/storage.py)\n\n"
            "**Acceptance criteria**\n\n"
            "- [ ] Done plans without target files fail.\n"
            "- [ ] Done plans without acceptance criteria fail.\n\n"
            "**Validation**\n\n"
            "- `python -m pytest tests/test_plan_guardrails.py -q`\n"
            "### TODO-002: Wire into bundle\n\n"
            "**Target files**\n\n"
            "- [`planledger/bundle.py`](planledger/bundle.py)\n\n"
            "**Acceptance criteria**\n\n"
            "- [ ] Bundle done validation checks guardrails.\n\n"
            "**Validation**\n\n"
            "- `python -m pytest tests/test_plan_bundle.py -q`"
        ),
        "target_files": (
            "- [`planledger/storage.py`](planledger/storage.py) — validation wiring.\n"
            "- [`planledger/bundle.py`](planledger/bundle.py) — bundle updates."
        ),
        "validation": "- `python -m pytest tests/test_plan_guardrails.py -q`",
        "risks": (
            "- Risk: validators become too strict. "
            "Mitigation: validate only done handoffs."
        ),
    }


def test_valid_handoff_passes() -> None:
    errors = validate_handoff_contents(_valid_contents())
    assert errors == []


def test_done_rejects_duplicate_todo_identifiers() -> None:
    contents = _valid_contents()
    contents["todo_items"] = contents["todo_items"].replace("TODO-002", "TODO-001", 1)
    errors = validate_handoff_contents(contents)
    assert any("duplicate identifiers" in error for error in errors)


def test_done_rejects_out_of_order_todo_identifiers() -> None:
    contents = _valid_contents()
    todo_items = contents["todo_items"]
    todo_items = todo_items.replace("TODO-001", "TODO-003", 1)
    todo_items = todo_items.replace("TODO-002", "TODO-001", 1)
    contents["todo_items"] = todo_items.replace("TODO-003", "TODO-002", 1)
    errors = validate_handoff_contents(contents)
    assert any("monotonically increasing order" in error for error in errors)


def test_done_rejects_todo_target_missing_from_global_targets() -> None:
    contents = _valid_contents()
    contents["target_files"] = "- [`planledger/storage.py`](planledger/storage.py)"
    errors = validate_handoff_contents(contents)
    assert any(
        "planledger/bundle.py" in error and "not listed" in error for error in errors
    )


def test_done_rejects_missing_todo_items() -> None:
    contents = _valid_contents()
    contents["todo_items"] = ""
    errors = validate_handoff_contents(contents)
    assert any("todo_items" in e for e in errors)


def test_done_rejects_todo_without_acceptance_criteria() -> None:
    contents = _valid_contents()
    contents["todo_items"] = (
        "### TODO-001: Add guardrails\n\n"
        "**Target files**\n\n"
        "- [`planledger/storage.py`](planledger/storage.py)\n\n"
        "**Validation**\n\n"
        "- `python -m pytest -q`"
    )
    errors = validate_handoff_contents(contents)
    assert any("Acceptance criteria" in e for e in errors)


def test_done_rejects_todo_without_acceptance_checkboxes() -> None:
    contents = _valid_contents()
    contents["todo_items"] = (
        "### TODO-001: Add guardrails\n\n"
        "**Target files**\n\n"
        "- [`planledger/storage.py`](planledger/storage.py)\n\n"
        "**Acceptance criteria**\n\n"
        "All tests pass.\n\n"
        "**Validation**\n\n"
        "- `python -m pytest -q`"
    )
    errors = validate_handoff_contents(contents)
    assert any("acceptance checkbox" in e for e in errors)


def test_done_rejects_todo_without_target_files() -> None:
    contents = _valid_contents()
    contents["todo_items"] = (
        "### TODO-001: Add guardrails\n\n"
        "**Acceptance criteria**\n\n"
        "- [ ] Guardrails work.\n\n"
        "**Validation**\n\n"
        "- `python -m pytest -q`"
    )
    errors = validate_handoff_contents(contents)
    assert any("Target files" in e for e in errors)


def test_done_rejects_todo_without_file_references() -> None:
    contents = _valid_contents()
    contents["todo_items"] = (
        "### TODO-001: Add guardrails\n\n"
        "**Target files**\n\n"
        "None needed.\n\n"
        "**Acceptance criteria**\n\n"
        "- [ ] Guardrails work.\n\n"
        "**Validation**\n\n"
        "- `python -m pytest -q`"
    )
    errors = validate_handoff_contents(contents)
    assert any("target file" in e for e in errors)


def test_done_rejects_empty_target_files_component() -> None:
    contents = _valid_contents()
    contents["target_files"] = "No files."
    errors = validate_handoff_contents(contents)
    assert any("target_files" in e and "file path" in e for e in errors)


def test_done_rejects_empty_validation_component() -> None:
    contents = _valid_contents()
    contents["validation"] = "Manual inspection."
    errors = validate_handoff_contents(contents)
    assert any("validation" in e and "command" in e for e in errors)


def test_done_rejects_placeholder_content() -> None:
    contents = _valid_contents()
    contents["approach"] = "TBD"
    errors = validate_handoff_contents(contents)
    assert any("placeholder" in e for e in errors)


def test_todo_identifier_not_rejected_as_placeholder() -> None:
    contents = _valid_contents()
    contents["todo_items"] = (
        "### TODO-001: Add guardrails\n\n"
        "**Target files**\n\n"
        "- [`planledger/storage.py`](planledger/storage.py)\n\n"
        "**Acceptance criteria**\n\n"
        "- [ ] Guardrails work.\n\n"
        "**Validation**\n\n"
        "- `python -m pytest -q`"
    )
    errors = validate_handoff_contents(contents)
    assert not any("placeholder" in e for e in errors)


def test_checkbox_only_todos_pass() -> None:
    contents = _valid_contents()
    contents["todo_items"] = (
        "- [ ] Add guardrails to [`planledger/storage.py`](planledger/storage.py)\n"
        "- [ ] Wire validation in [`planledger/bundle.py`](planledger/bundle.py)"
    )
    errors = validate_handoff_contents(contents)
    # Checkbox-only todos do not have structured acceptance criteria sections,
    # so they will produce errors about missing acceptance criteria.
    # This is expected: structured TODO-NNN headings are the primary format.
    assert any("Acceptance criteria" in e for e in errors)


def test_done_rejects_unresolved_required_questions() -> None:
    contents = _valid_contents()
    contents["open_questions"] = (
        "- [ ] REQUIRED: Which API version must remain supported?\n"
        "- [ ] REQUIRED: Should migration be backward-compatible?"
    )
    errors = validate_handoff_contents(contents)
    assert any("unresolved required questions" in e for e in errors)


def test_done_accepts_resolved_required_questions() -> None:
    contents = _valid_contents()
    contents["open_questions"] = (
        "- [x] REQUIRED: Which API version must remain supported? Answer: Python 3.10+."
    )
    errors = validate_handoff_contents(contents)
    assert not any("unresolved required questions" in e for e in errors)


def test_done_accepts_empty_open_questions() -> None:
    contents = _valid_contents()
    contents["open_questions"] = ""
    errors = validate_handoff_contents(contents)
    assert not any("open_questions" in e for e in errors)


def test_done_accepts_non_required_open_questions() -> None:
    contents = _valid_contents()
    contents["open_questions"] = (
        "- [ ] OPTIONAL: Should we use asyncio?\n"
        "- [ ] DEFERRED: Should we revisit this later?"
    )
    errors = validate_handoff_contents(contents)
    assert not any("unresolved required questions" in e for e in errors)


def test_done_rejects_unchecked_unclassified_questions() -> None:
    contents = _valid_contents()
    contents["open_questions"] = "- [ ] Should we use asyncio?"
    errors = validate_handoff_contents(contents)
    assert any("unchecked unclassified questions" in error for error in errors)


def test_done_accepts_checked_decided_question() -> None:
    contents = _valid_contents()
    contents["open_questions"] = (
        "- [x] DECIDED: Should we use asyncio? Answer: no, keep it synchronous."
    )
    assert validate_handoff_contents(contents) == []


def test_done_rejects_unchecked_decided_question() -> None:
    contents = _valid_contents()
    contents["open_questions"] = "- [ ] DECIDED: Should we use asyncio?"
    errors = validate_handoff_contents(contents)
    assert any("unchecked DECIDED question" in error for error in errors)


def test_done_rejects_missing_todo_items_cli(
    initialized_workspace: Path, invoke
) -> None:
    create = invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "Add guardrails",
        "--request",
        "Please add planning guardrails.",
    )
    assert create.exit_code == 0, create.stdout

    from tests.test_plan_status import _fill_required_components

    _fill_required_components(initialized_workspace, invoke)

    clear = invoke(
        initialized_workspace,
        "plan",
        "component",
        "set",
        "todo_items",
        "--text",
        "",
    )
    assert clear.exit_code == 0, clear.stdout

    result = invoke(
        initialized_workspace,
        "plan",
        "status",
        "plan-0001",
        "done",
        "--reason",
        "Ready for handoff.",
    )

    assert result.exit_code != 0
    assert "todo_items" in result.stdout


def test_done_rejects_todo_without_acceptance_criteria_cli(
    initialized_workspace: Path, invoke
) -> None:
    create = invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "Add guardrails",
        "--request",
        "Please add planning guardrails.",
    )
    assert create.exit_code == 0, create.stdout

    from tests.test_plan_status import _fill_required_components

    _fill_required_components(initialized_workspace, invoke)
    bad_todo = """### TODO-001: Add guardrails

**Target files**

- [`planledger/storage.py`](planledger/storage.py)

**Validation**

- `python -m pytest tests/test_plan_guardrails.py -q`
"""
    result = invoke(
        initialized_workspace,
        "plan",
        "component",
        "set",
        "todo_items",
        "--text",
        bad_todo,
    )
    assert result.exit_code == 0, result.stdout

    done = invoke(
        initialized_workspace,
        "plan",
        "status",
        "plan-0001",
        "done",
        "--reason",
        "Ready for handoff.",
    )

    assert done.exit_code != 0
    assert "Acceptance criteria" in done.stdout


def test_done_accepts_complete_handoff_plan_cli(
    initialized_workspace: Path, invoke
) -> None:
    from tests.conftest import configure_prompt_profile

    configure_prompt_profile(initialized_workspace, required_question_topics=[])
    create = invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "Add guardrails",
        "--request",
        "Please add planning guardrails.",
    )
    assert create.exit_code == 0, create.stdout

    from tests.test_plan_status import _fill_required_components

    _fill_required_components(initialized_workspace, invoke)
    done = invoke(
        initialized_workspace,
        "plan",
        "status",
        "plan-0001",
        "done",
        "--reason",
        "Ready for handoff.",
    )

    assert done.exit_code == 0, done.stdout


def test_done_rejects_unclassified_open_question_cli(
    initialized_workspace: Path, invoke
) -> None:
    from tests.conftest import configure_prompt_profile
    from tests.test_plan_status import _fill_required_components

    configure_prompt_profile(initialized_workspace, required_question_topics=[])
    created = invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "Unclassified question",
        "--request",
        "Create a handoff with an unchecked question.",
    )
    assert created.exit_code == 0, created.stdout
    _fill_required_components(initialized_workspace, invoke)

    saved = invoke(
        initialized_workspace,
        "plan",
        "component",
        "set",
        "open_questions",
        "--text",
        "- [ ] Should we use asyncio?",
    )
    assert saved.exit_code == 0, saved.stdout

    done = invoke(
        initialized_workspace,
        "plan",
        "status",
        "plan-0001",
        "done",
        "--reason",
        "Ready for handoff.",
    )
    assert done.exit_code != 0
    assert "unchecked unclassified questions" in done.stdout


def test_min_resolved_required_questions_blocks_done_until_resolved(
    initialized_workspace: Path, invoke
) -> None:
    from tests.conftest import configure_prompt_profile
    from tests.test_plan_status import _fill_required_components

    configure_prompt_profile(
        initialized_workspace,
        name="planning_workshop",
        enabled=True,
        activation="always",
        required_question_topics=[],
        min_resolved_required_questions_before_done=1,
    )

    invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "Feature A",
        "--request",
        "Please plan feature A.",
    )
    _fill_required_components(initialized_workspace, invoke)

    blocked = invoke(
        initialized_workspace,
        "plan",
        "status",
        "plan-0001",
        "done",
        "--reason",
        "Ready.",
    )
    assert blocked.exit_code != 0
    assert "resolved required question" in blocked.stdout

    invoke(
        initialized_workspace,
        "plan",
        "component",
        "set",
        "open_questions",
        "--text",
        "- [x] REQUIRED: Opt-in first? Answer: yes, opt-in first.",
    )

    allowed = invoke(
        initialized_workspace,
        "plan",
        "status",
        "plan-0001",
        "done",
        "--reason",
        "Ready.",
    )
    assert allowed.exit_code == 0, allowed.stdout


def test_required_question_regex_accepts_topic_tags() -> None:
    text = (
        "- [ ] REQUIRED(scope): Should we limit scope?\n"
        "- [ ] REQUIRED: Plain unresolved?\n"
        "- [x] REQUIRED(tests): Which tests? Answer: full suite.\n"
        "- [x] REQUIRED: Plain resolved.\n"
    )
    assert unresolved_required_questions(text) == [
        "Should we limit scope?",
        "Plain unresolved?",
    ]
    assert count_resolved_required_questions(text) == 2
    assert unresolved_required_question_topics(text) == {"scope"}
    assert resolved_required_question_topics(text) == {"tests"}


def test_legacy_answer_topic_inference_requires_exact_match() -> None:
    inferred = infer_untagged_resolved_required_question_topics(
        "- [x] REQUIRED: Which API should remain stable? Answer: v2.\n",
        {"scope": "Which API should remain stable?"},
    )
    assert inferred == {"scope"}


def test_legacy_answer_topic_inference_ignores_nonmatching_question() -> None:
    inferred = infer_untagged_resolved_required_question_topics(
        "- [x] REQUIRED: Which API should change? Answer: v2.\n",
        {"scope": "Which API should remain stable?"},
    )
    assert inferred == set()


def test_legacy_answer_topic_inference_ignores_ambiguous_match() -> None:
    inferred = infer_untagged_resolved_required_question_topics(
        "- [x] REQUIRED: Which API should remain stable? Answer: v2.\n",
        {
            "scope": "Which API should remain stable?",
            "tests": "Which API should remain stable?",
        },
    )
    assert inferred == set()


def test_topic_tagged_required_questions_still_block_done() -> None:
    contents = _valid_contents()
    contents["open_questions"] = "- [ ] REQUIRED(scope): Should we limit scope?"
    errors = validate_handoff_contents(contents)
    assert any("unresolved required questions" in e for e in errors)


def test_resolved_topic_tagged_required_questions_pass_done() -> None:
    contents = _valid_contents()
    contents["open_questions"] = (
        "- [x] REQUIRED(scope): Should we limit scope? Answer: minimal only."
    )
    errors = validate_handoff_contents(contents)
    assert not any("unresolved required questions" in e for e in errors)


def test_done_rejects_todo_without_validation_section() -> None:
    contents = _valid_contents()
    contents["todo_items"] = (
        "### TODO-001: Add guardrails\n\n"
        "**Target files**\n\n"
        "- [`planledger/guardrails.py`](planledger/guardrails.py)\n\n"
        "**Acceptance criteria**\n\n"
        "- [ ] Guardrails work.\n\n"
        "No validation section."
    )

    errors = validate_handoff_contents(contents)
    assert any("Validation section" in error for error in errors)


def test_done_rejects_todo_validation_without_command() -> None:
    contents = _valid_contents()
    contents["todo_items"] = (
        "### TODO-001: Add guardrails\n\n"
        "**Target files**\n\n"
        "- [`planledger/guardrails.py`](planledger/guardrails.py)\n\n"
        "**Acceptance criteria**\n\n"
        "- [ ] Guardrails work.\n\n"
        "**Validation**\n\n"
        "Manual inspection only."
    )

    errors = validate_handoff_contents(contents)
    assert any("validation command" in error for error in errors)


def test_done_gate_names_each_missing_required_topic(
    initialized_workspace: Path, invoke
) -> None:
    from tests.conftest import configure_prompt_profile
    from tests.test_plan_status import _fill_required_components

    configure_prompt_profile(
        initialized_workspace,
        name="planning_workshop",
        enabled=True,
        activation="always",
        required_question_topics=["scope", "tests", "rollback"],
        min_resolved_required_questions_before_done=2,
    )
    created = invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "Topic-gated plan",
        "--request",
        "Please verify required topic gates.",
    )
    assert created.exit_code == 0, created.stdout
    _fill_required_components(initialized_workspace, invoke)
    answered_scope = invoke(
        initialized_workspace,
        "plan",
        "component",
        "set",
        "open_questions",
        "--text",
        "- [x] REQUIRED(scope): What is in scope? Answer: Minimal path.",
    )
    assert answered_scope.exit_code == 0, answered_scope.stdout

    done = invoke(
        initialized_workspace,
        "plan",
        "status",
        "plan-0001",
        "done",
        "--reason",
        "Ready for handoff.",
    )
    assert done.exit_code != 0
    assert "tests" in done.stdout
    assert "rollback" in done.stdout
    assert "configured required topic(s): tests, rollback" in done.stdout
    assert "requires 2 resolved required question(s)" in done.stdout


def test_done_gate_infers_exact_legacy_answer_for_configured_topic(
    initialized_workspace: Path, invoke
) -> None:
    from planledger.storage import _default_question_for_topic
    from tests.conftest import configure_prompt_profile
    from tests.test_plan_status import _fill_required_components

    configure_prompt_profile(
        initialized_workspace,
        name="planning_workshop",
        enabled=True,
        activation="always",
        required_question_topics=["scope"],
    )
    created = invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "Legacy answer plan",
        "--request",
        "Please accept an exact historical answer.",
    )
    assert created.exit_code == 0, created.stdout
    _fill_required_components(initialized_workspace, invoke)
    legacy_answer = invoke(
        initialized_workspace,
        "plan",
        "component",
        "set",
        "open_questions",
        "--text",
        f"- [x] REQUIRED: {_default_question_for_topic('scope')} "
        "Answer: Keep the implementation minimal.",
    )
    assert legacy_answer.exit_code == 0, legacy_answer.stdout

    done = invoke(
        initialized_workspace,
        "plan",
        "status",
        "plan-0001",
        "done",
        "--reason",
        "Ready for handoff.",
    )
    assert done.exit_code == 0, done.stdout
