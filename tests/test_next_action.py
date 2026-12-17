from __future__ import annotations

from pathlib import Path

from planledger.storage import compute_next_action, initialize_project

_NEXT_ACTION_COMMON_KEYS = {
    "next_action_schema",
    "workspace_initialized",
    "plan_id",
    "status",
    "next_item",
    "next_command",
    "topic",
    "question",
    "agent_instruction",
    "missing_required_components",
    "resolved_required_questions_count",
    "questions_remaining_count",
    "blockers",
    "validation_errors",
    "prompt_profile",
}


def _assert_next_action_contract(result) -> None:
    assert _NEXT_ACTION_COMMON_KEYS <= result.keys()
    assert result["next_action_schema"] == "planledger.next_action.v2"
    assert isinstance(result["workspace_initialized"], bool)
    assert isinstance(result["missing_required_components"], list)
    assert isinstance(result["resolved_required_questions_count"], int)
    assert isinstance(result["questions_remaining_count"], int)
    assert isinstance(result["blockers"], list)
    assert isinstance(result["validation_errors"], list)


def test_next_action_uninitialized() -> None:
    result = compute_next_action(None)
    _assert_next_action_contract(result)
    assert result["workspace_initialized"] is False
    assert result["next_item"] == "init"
    assert result["plan_id"] is None


def test_next_action_accepts_command_local_json(
    initialized_workspace: Path, invoke
) -> None:
    import json

    create = invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "Test",
        "--request",
        "Test request.",
    )
    assert create.exit_code == 0, create.stdout

    # Command-local --json must work the same as root --json.
    result = invoke(initialized_workspace, "next-action", "--json")
    assert result.exit_code == 0, result.stdout

    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["command"] == "next-action"
    assert payload["result"]["next_item"] == "fill_components"
    _assert_next_action_contract(payload["result"])


def test_next_action_root_json_still_works(initialized_workspace: Path, invoke) -> None:
    import json

    create = invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "Test",
        "--request",
        "Test request.",
    )
    assert create.exit_code == 0, create.stdout

    result = invoke(initialized_workspace, "--json", "next-action")
    assert result.exit_code == 0, result.stdout

    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["command"] == "next-action"
    _assert_next_action_contract(payload["result"])


def test_next_action_no_plans(tmp_path: Path) -> None:
    workspace = initialize_project(
        root=tmp_path,
        project_name="test",
        create_sibling_store=True,
    )
    result = compute_next_action(workspace)
    _assert_next_action_contract(result)
    assert result["workspace_initialized"] is True
    assert result["next_item"] == "create_plan"
    assert result["plan_id"] is None


def test_next_action_empty_required_components(
    initialized_workspace: Path, invoke, monkeypatch
) -> None:
    create = invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "Test",
        "--request",
        "Test request.",
    )
    assert create.exit_code == 0, create.stdout

    from tests.test_plan_status import _fill_required_components

    _fill_required_components(initialized_workspace, invoke)
    clear = invoke(
        initialized_workspace,
        "plan",
        "component",
        "set",
        "summary",
        "--text",
        "",
    )
    assert clear.exit_code == 0, clear.stdout

    import json

    result = invoke(initialized_workspace, "--json", "next-action")
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["result"]["next_item"] == "fill_component"
    assert payload["result"]["plan_id"] == "plan-0001"
    _assert_next_action_contract(payload["result"])
    assert payload["result"]["missing_required_components"] == ["summary"]

    command = payload["result"]["next_command"]
    assert command == (
        "planledger plan component set summary --plan plan-0001 --file /tmp/summary.md"
    )

    import shlex

    from planledger import cli as cli_module

    monkeypatch.setattr(
        cli_module, "read_input_text", lambda *_args, **_kwargs: "Filled summary."
    )
    applied = invoke(initialized_workspace, *shlex.split(command)[1:])
    assert applied.exit_code == 0, applied.stdout


def test_next_action_with_explicit_plan_id(initialized_workspace: Path, invoke) -> None:
    create = invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "Test",
        "--request",
        "Test request.",
    )
    assert create.exit_code == 0, create.stdout

    import json

    result = invoke(initialized_workspace, "--json", "next-action", "plan-0001")
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["result"]["plan_id"] == "plan-0001"


def test_next_action_with_plan_option(initialized_workspace: Path, invoke) -> None:
    import json

    create = invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "Test",
        "--request",
        "Test request.",
    )
    assert create.exit_code == 0, create.stdout

    result = invoke(
        initialized_workspace,
        "--json",
        "next-action",
        "--plan",
        "plan-0001",
    )
    assert result.exit_code == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["result"]["plan_id"] == "plan-0001"


def test_next_action_done_plan(initialized_workspace: Path, invoke) -> None:
    _disable_contract_prompt_profile(initialized_workspace)
    from tests.test_plan_status import _fill_required_components

    create = invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "Test",
        "--request",
        "Test request.",
    )
    assert create.exit_code == 0, create.stdout
    _fill_required_components(initialized_workspace, invoke)

    done = invoke(
        initialized_workspace,
        "plan",
        "status",
        "plan-0001",
        "done",
        "--reason",
        "Ready.",
    )
    assert done.exit_code == 0, done.stdout

    import json

    result = invoke(initialized_workspace, "--json", "next-action")
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["result"]["next_item"] == "handoff_ready"
    _assert_next_action_contract(payload["result"])
    assert payload["result"]["plan_id"] == "plan-0001"


def test_next_action_prefers_active_plan(initialized_workspace: Path, invoke) -> None:
    for i in range(2):
        create = invoke(
            initialized_workspace,
            "plan",
            "create",
            "--title",
            f"Plan {i}",
            "--request",
            f"Request {i}.",
        )
        assert create.exit_code == 0, create.stdout

    import json

    result = invoke(initialized_workspace, "--json", "next-action")
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["result"]["plan_id"] == "plan-0002"


def test_next_action_explicit_plan_overrides_active(
    initialized_workspace: Path, invoke
) -> None:
    for i in range(2):
        create = invoke(
            initialized_workspace,
            "plan",
            "create",
            "--title",
            f"Plan {i}",
            "--request",
            f"Request {i}.",
        )
        assert create.exit_code == 0, create.stdout

    import json

    result = invoke(initialized_workspace, "--json", "next-action", "plan-0001")
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["result"]["plan_id"] == "plan-0001"


def test_next_action_is_read_only(initialized_workspace: Path, invoke) -> None:
    import json

    # Run twice, confirm no side effects
    result1 = invoke(initialized_workspace, "--json", "next-action")
    result2 = invoke(initialized_workspace, "--json", "next-action")
    p1 = json.loads(result1.stdout)
    p2 = json.loads(result2.stdout)
    assert p1["result"] == p2["result"]


def _enable_planning_interview(
    workspace: Path,
    *,
    activation: str = "always",
    phrases: list[str] | None = None,
    topics: list[str] | None = None,
) -> None:
    from tests.conftest import configure_prompt_profile

    configure_prompt_profile(
        workspace,
        name="planning_workshop",
        activation=activation,
        trigger_phrases=phrases,
        required_question_topics=topics,
    )


def test_next_action_ask_plan_question_when_profile_active(
    initialized_workspace: Path, invoke
) -> None:
    import json

    from tests.test_plan_status import _fill_required_components

    _enable_planning_interview(initialized_workspace)
    create = invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "Feature A",
        "--request",
        "Please plan feature A.",
    )
    assert create.exit_code == 0, create.stdout
    _fill_required_components(initialized_workspace, invoke)
    progress = invoke(
        initialized_workspace,
        "plan",
        "status",
        "plan-0001",
        "in_progress",
        "--reason",
        "Planning in progress.",
    )
    assert progress.exit_code == 0, progress.stdout

    result = invoke(initialized_workspace, "--json", "next-action")
    payload = json.loads(result.stdout)
    assert payload["result"]["next_item"] == "ask_plan_question"
    assert payload["result"]["plan_id"] == "plan-0001"
    profile = payload["result"]["prompt_profile"]
    assert profile["name"] == "planning_workshop"
    assert profile["enabled"] is True
    assert profile["active"] is True
    assert "agent_instruction" in payload["result"]


def test_next_action_answer_required_question_surfaces_first_one(
    initialized_workspace: Path, invoke
) -> None:
    import json

    from tests.test_plan_status import _fill_required_components

    _enable_planning_interview(initialized_workspace)
    created = invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "Feature A",
        "--request",
        "Please plan feature A.",
    )
    assert created.exit_code == 0, created.stdout
    _fill_required_components(initialized_workspace, invoke)
    questions = invoke(
        initialized_workspace,
        "plan",
        "component",
        "set",
        "open_questions",
        "--text",
        "- [ ] REQUIRED(scope): Should the new command preserve the "
        "existing output format?\n"
        "- [ ] REQUIRED(tests): Should migration be backward-compatible?",
    )
    assert questions.exit_code == 0, questions.stdout

    first = invoke(initialized_workspace, "--json", "next-action")
    first_payload = json.loads(first.stdout)
    assert first_payload["result"]["next_item"] == "answer_required_question"
    assert first_payload["result"]["question"] == (
        "Should the new command preserve the existing output format?"
    )
    _assert_next_action_contract(first_payload["result"])
    assert first_payload["result"]["prompt_profile"]["active"] is True

    answered = invoke(
        initialized_workspace,
        "plan",
        "question",
        "answer",
        "--plan",
        "plan-0001",
        "--topic",
        "scope",
        "--answer",
        "Keep the scope minimal.",
    )
    assert answered.exit_code == 0, answered.stdout

    stored = invoke(
        initialized_workspace,
        "plan",
        "component",
        "show",
        "open_questions",
        "--plan",
        "plan-0001",
    )
    assert stored.exit_code == 0, stored.stdout
    assert (
        "- [x] REQUIRED(scope): Should the new command preserve the "
        "existing output format? "
        "Answer: Keep the scope minimal."
    ) in stored.stdout

    following = invoke(initialized_workspace, "--json", "next-action")
    following_payload = json.loads(following.stdout)
    assert following_payload["result"]["next_item"] == "answer_required_question"
    assert following_payload["result"]["question"] == (
        "Should migration be backward-compatible?"
    )
    _assert_next_action_contract(following_payload["result"])

    duplicate = invoke(
        initialized_workspace,
        "plan",
        "question",
        "answer",
        "--plan",
        "plan-0001",
        "--topic",
        "scope",
        "--answer",
        "Duplicate answer.",
    )
    assert duplicate.exit_code != 0
    assert "No unresolved REQUIRED(scope) question" in duplicate.stdout


def test_next_action_triggered_profile_without_trigger_is_normal(
    initialized_workspace: Path, invoke
) -> None:
    import json

    from tests.test_plan_status import _fill_required_components

    _enable_planning_interview(
        initialized_workspace,
        activation="triggered",
        phrases=["grill me"],
        topics=[],
    )
    invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "Feature A",
        "--request",
        "Please plan feature A normally.",
    )
    _fill_required_components(initialized_workspace, invoke)

    result = invoke(initialized_workspace, "--json", "next-action")
    payload = json.loads(result.stdout)
    assert payload["result"]["next_item"] == "mark_done_after_human_approval"
    _assert_next_action_contract(payload["result"])
    profile = payload["result"]["prompt_profile"]
    assert profile["enabled"] is True
    assert profile["active"] is False


def test_next_action_fill_component_beats_ask_plan_question(
    initialized_workspace: Path, invoke
) -> None:
    import json

    _enable_planning_interview(initialized_workspace)
    create = invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "Feature A",
        "--request",
        "Please plan feature A.",
    )
    assert create.exit_code == 0, create.stdout

    result = invoke(initialized_workspace, "--json", "next-action")
    payload = json.loads(result.stdout)
    assert payload["result"]["next_item"] == "fill_components"


def _enable_planning_workshop_with_topics(
    workspace: Path,
    *,
    topics: list[str] | None = None,
    min_resolved: int = 0,
    max_required: int = 20,
) -> None:
    from tests.conftest import configure_prompt_profile

    configure_prompt_profile(
        workspace,
        name="planning_workshop",
        activation="always",
        required_question_topics=topics,
        min_resolved_required_questions_before_done=min_resolved,
        max_required_questions=max_required,
        question_policy="ask_one_at_a_time",
    )


def test_next_action_infers_exact_legacy_answer_topic(
    initialized_workspace: Path, invoke
) -> None:
    import json

    from tests.test_plan_status import _fill_required_components

    _enable_planning_workshop_with_topics(
        initialized_workspace,
        topics=["scope", "tests"],
    )
    created = invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "Feature A",
        "--request",
        "Please plan feature A.",
    )
    assert created.exit_code == 0, created.stdout
    _fill_required_components(initialized_workspace, invoke)

    first = invoke(initialized_workspace, "--json", "next-action")
    first_payload = json.loads(first.stdout)
    assert first_payload["result"]["topic"] == "scope"
    exact_legacy_answer = (
        f"- [x] REQUIRED: {first_payload['result']['question']} "
        "Answer: Keep the implementation minimal."
    )
    saved = invoke(
        initialized_workspace,
        "plan",
        "component",
        "set",
        "open_questions",
        "--text",
        exact_legacy_answer,
    )
    assert saved.exit_code == 0, saved.stdout

    following = invoke(initialized_workspace, "--json", "next-action")
    following_payload = json.loads(following.stdout)
    assert following_payload["result"]["next_item"] == "ask_plan_question"
    assert following_payload["result"]["topic"] == "tests"


def test_next_action_surfaces_first_required_topic_question(
    initialized_workspace: Path, invoke
) -> None:
    import json

    from tests.test_plan_status import _fill_required_components

    _enable_planning_workshop_with_topics(
        initialized_workspace,
        topics=["scope", "tests"],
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

    result = invoke(initialized_workspace, "--json", "next-action")
    payload = json.loads(result.stdout)
    res = payload["result"]
    _assert_next_action_contract(res)
    assert res["next_item"] == "ask_plan_question"
    assert res["topic"] == "scope"
    assert res.get("question")
    assert res["questions_remaining_count"] == 2
    assert res["prompt_profile"]["required_question_topics"] == ["scope", "tests"]


def test_next_action_advances_after_topic_resolved(
    initialized_workspace: Path, invoke
) -> None:
    import json

    from tests.test_plan_status import _fill_required_components

    _enable_planning_workshop_with_topics(
        initialized_workspace,
        topics=["scope", "tests"],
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
    # Resolve the first topic.
    invoke(
        initialized_workspace,
        "plan",
        "component",
        "set",
        "open_questions",
        "--text",
        "- [x] REQUIRED(scope): Should we limit scope? Answer: minimal only.",
    )

    result = invoke(initialized_workspace, "--json", "next-action")
    payload = json.loads(result.stdout)
    res = payload["result"]
    _assert_next_action_contract(res)
    assert res["next_item"] == "ask_plan_question"
    assert res["topic"] == "tests"
    assert res["questions_remaining_count"] == 1


def test_next_action_stops_asking_once_topics_resolved(
    initialized_workspace: Path, invoke
) -> None:
    import json

    from tests.test_plan_status import _fill_required_components

    _enable_planning_workshop_with_topics(
        initialized_workspace,
        topics=["scope"],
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
    invoke(
        initialized_workspace,
        "plan",
        "component",
        "set",
        "open_questions",
        "--text",
        "- [x] REQUIRED(scope): Should we limit scope? Answer: minimal only.",
    )

    result = invoke(initialized_workspace, "--json", "next-action")
    payload = json.loads(result.stdout)
    res = payload["result"]
    _assert_next_action_contract(res)
    # Topic queue exhausted and not in done state -> mark-done readiness.
    assert res["next_item"] in {
        "mark_done_after_human_approval",
        "fix_validation",
        "handoff_ready",
    }
    assert res["topic"] is None


def test_next_action_topic_queue_beats_generic_ask(
    initialized_workspace: Path, invoke
) -> None:
    import json

    from tests.test_plan_status import _fill_required_components

    # The canonical profile explicitly disables topic prompts for this test.
    _enable_planning_interview(initialized_workspace, topics=[])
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

    result = invoke(initialized_workspace, "--json", "next-action")
    payload = json.loads(result.stdout)
    res = payload["result"]
    _assert_next_action_contract(res)
    assert res["next_item"] == "ask_plan_question"
    assert res["topic"] is None


def _execute_generated_command(workspace: Path, command: str, invoke):
    import shlex

    parts = shlex.split(command)
    assert parts[0] == "planledger"
    result = invoke(workspace, *parts[1:])
    assert result.exit_code == 0, result.stdout
    return result


def _contract_plan_component_values() -> dict[str, str]:
    return {
        "summary": "Summary text.",
        "context": "Repository context.",
        "approach": "Recommended approach.",
        "todo_items": (
            "### TODO-001: Implement the feature\n\n"
            "**Target files**\n\n"
            "- `planledger/storage.py`\n\n"
            "**Acceptance criteria**\n\n"
            "- [ ] Feature works.\n\n"
            "**Validation**\n\n"
            "- `python -m pytest -q`"
        ),
        "target_files": "- `planledger/storage.py` storage changes.",
        "validation": "Run `python -m pytest -q`.",
        "risks": "- Risk: scope creep. Mitigation: keep changes focused.",
    }


def _install_contract_input_reader(monkeypatch) -> None:
    from planledger import cli as cli_module

    values = _contract_plan_component_values()
    values["request"] = "Please implement the CLI contract exercise."
    values["examples"] = (
        "### EXAMPLE-001: Add an example\n"
        "Given a prepared workshop\n"
        "When the example is recorded\n"
        "Then the workshop can be shaped."
    )

    def read_contract_input(
        text=None,
        file_path=None,
        *,
        stdin: bool = False,
        text_option: str = "--text",
        file_option: str = "--file",
        stdin_option: str = "--stdin",
    ):
        if text is not None:
            return text
        if file_path is not None:
            return values.get(Path(file_path).stem, "Contract test content.")
        return ""

    monkeypatch.setattr(cli_module, "read_input_text", read_contract_input)


def _disable_contract_prompt_profile(workspace: Path) -> None:
    from tests.conftest import configure_prompt_profile

    configure_prompt_profile(
        workspace,
        enabled=False,
        activation="never",
        required_question_topics=[],
    )


def test_generated_plan_commands_execute_through_cli(
    tmp_path: Path, invoke, runner, monkeypatch
) -> None:
    from planledger.ledgercore_backend import initialize_planledger_external_store
    from planledger.project_context import load_workspace
    from planledger.storage import compute_next_action

    project = tmp_path / "project"
    project.mkdir()
    external_store = tmp_path / "ledger"
    external_store.mkdir()
    initialize_planledger_external_store(external_store)

    action = compute_next_action(None)
    assert action["next_item"] == "init"
    _assert_next_action_contract(action)
    _execute_generated_command(project, action["next_command"], invoke)
    _disable_contract_prompt_profile(project)
    _install_contract_input_reader(monkeypatch)

    action = compute_next_action(load_workspace(project))
    assert action["next_item"] == "create_plan"
    _assert_next_action_contract(action)
    _execute_generated_command(project, action["next_command"], invoke)

    action = compute_next_action(load_workspace(project))
    assert action["next_item"] == "fill_components"
    _assert_next_action_contract(action)
    assert set(action["missing_required_components"]) == set(
        _contract_plan_component_values()
    )
    command = action["next_command"]
    assert command == "planledger plan apply --file -"

    import shlex

    import yaml

    from planledger.cli import app

    bundle = {
        "schema": "planledger.structured_plan.v1",
        "operation": "update",
        "plan_id": "plan-0001",
        "reason": "Populate required components in one batch.",
        "components": _contract_plan_component_values(),
    }
    result = runner.invoke(
        app,
        ["--cwd", str(project), *shlex.split(command)[1:]],
        input=yaml.safe_dump(bundle, sort_keys=False),
    )
    assert result.exit_code == 0, result.stdout
    action = compute_next_action(load_workspace(project))
    _assert_next_action_contract(action)
    assert action["missing_required_components"] == []

    assert action["next_item"] == "mark_done_after_human_approval"
    _assert_next_action_contract(action)
    _execute_generated_command(project, action["next_command"], invoke)

    action = compute_next_action(load_workspace(project))
    assert action["next_item"] == "handoff_ready"
    _assert_next_action_contract(action)
    rendered = _execute_generated_command(project, action["next_command"], invoke)
    assert "plan-0001" in rendered.stdout


def test_generated_workshop_commands_execute_through_cli(
    initialized_workspace: Path, invoke, monkeypatch
) -> None:
    from planledger.project_context import load_workspace
    from planledger.storage import compute_next_action

    _disable_contract_prompt_profile(initialized_workspace)
    _install_contract_input_reader(monkeypatch)
    created = invoke(
        initialized_workspace,
        "workshop",
        "create",
        "--title",
        "Contract workshop",
        "--request",
        "Build a contract test.",
        "--status",
        "exploring",
    )
    assert created.exit_code == 0, created.stdout

    action = compute_next_action(load_workspace(initialized_workspace))
    assert action["next_item"] == "add_concrete_example"
    _assert_next_action_contract(action)
    _execute_generated_command(initialized_workspace, action["next_command"], invoke)

    workshop_values = {
        "story": "A user needs the behavior to be testable.",
        "decisions": "Use the existing CLI for the workflow.",
        "scope": (
            "# In scope\n- Execute generated commands.\n\n"
            "# Out of scope\n- Other projects."
        ),
        "acceptance_scenarios": (
            "### SCENARIO-001: Execute a generated command\n"
            "Given a valid workshop\n"
            "When the command is run\n"
            "Then the workflow advances."
        ),
    }
    for component, content in workshop_values.items():
        result = invoke(
            initialized_workspace,
            "workshop",
            "component",
            "set",
            component,
            "--workshop",
            "workshop-0001",
            "--text",
            content,
        )
        assert result.exit_code == 0, result.stdout

    action = compute_next_action(load_workspace(initialized_workspace))
    assert action["next_item"] == "mark_workshop_shaped"
    _assert_next_action_contract(action)
    _execute_generated_command(initialized_workspace, action["next_command"], invoke)

    action = compute_next_action(load_workspace(initialized_workspace))
    assert action["next_item"] == "create_plan_from_workshop"
    _assert_next_action_contract(action)
    _execute_generated_command(initialized_workspace, action["next_command"], invoke)
    action = compute_next_action(load_workspace(initialized_workspace))
    assert action["plan_id"] == "plan-0001"
    _assert_next_action_contract(action)


def test_generated_validation_command_executes_through_cli(
    initialized_workspace: Path, invoke
) -> None:
    from planledger.project_context import load_workspace
    from planledger.storage import compute_next_action

    _disable_contract_prompt_profile(initialized_workspace)
    create = invoke(
        initialized_workspace,
        "plan",
        "create",
        "--title",
        "Invalid handoff",
        "--request",
        "Test validation remediation.",
    )
    assert create.exit_code == 0, create.stdout

    from tests.test_plan_status import _fill_required_components

    _fill_required_components(initialized_workspace, invoke)
    invalid = invoke(
        initialized_workspace,
        "plan",
        "component",
        "set",
        "todo_items",
        "--text",
        "Not a structured task list.",
    )
    assert invalid.exit_code == 0, invalid.stdout

    from planledger.storage import _write_plan_metadata, load_plan

    plan = load_plan(load_workspace(initialized_workspace), "plan-0001")
    plan.metadata["status"] = "done"
    _write_plan_metadata(plan)

    action = compute_next_action(load_workspace(initialized_workspace))
    assert action["next_item"] == "fix_validation"
    _assert_next_action_contract(action)
    result = _execute_generated_command(
        initialized_workspace, action["next_command"], invoke
    )
    assert "todo-001" in result.stdout.lower()


def test_generated_plan_list_command_executes_when_plan_is_unspecified(
    initialized_workspace: Path, invoke
) -> None:
    from planledger.project_context import load_workspace
    from planledger.storage import compute_next_action, save_storage_data, storage_data

    _disable_contract_prompt_profile(initialized_workspace)
    for index in range(2):
        created = invoke(
            initialized_workspace,
            "plan",
            "create",
            "--title",
            f"Plan {index + 1}",
            "--request",
            f"Request {index + 1}.",
        )
        assert created.exit_code == 0, created.stdout

    workspace = load_workspace(initialized_workspace)
    data = storage_data(workspace)
    data["active_plan_id"] = None
    save_storage_data(workspace, data)

    action = compute_next_action(load_workspace(initialized_workspace))
    assert action["next_item"] == "specify_plan"
    _assert_next_action_contract(action)
    result = _execute_generated_command(
        initialized_workspace, action["next_command"], invoke
    )
    assert "plan-0001" in result.stdout
    assert "plan-0002" in result.stdout


def test_workshop_question_states_expose_common_schema(
    initialized_workspace: Path, invoke
) -> None:
    from planledger.project_context import load_workspace
    from planledger.storage import compute_next_action

    _enable_planning_interview(
        initialized_workspace,
        activation="always",
        topics=[],
    )
    created = invoke(
        initialized_workspace,
        "workshop",
        "create",
        "--title",
        "Question contract",
        "--request",
        "Check workshop question states.",
        "--status",
        "exploring",
    )
    assert created.exit_code == 0, created.stdout

    action = compute_next_action(load_workspace(initialized_workspace))
    assert action["next_item"] == "ask_workshop_question"
    _assert_next_action_contract(action)

    saved = invoke(
        initialized_workspace,
        "workshop",
        "component",
        "set",
        "open_questions",
        "--workshop",
        "workshop-0001",
        "--text",
        "- [ ] REQUIRED(scope): What remains uncertain?",
    )
    assert saved.exit_code == 0, saved.stdout

    action = compute_next_action(load_workspace(initialized_workspace))
    assert action["next_item"] == "answer_required_workshop_question"
    assert action["topic"] == "scope"
    _assert_next_action_contract(action)
