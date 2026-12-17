# ruff: noqa: E501
from __future__ import annotations

import re

PLACEHOLDER_RE = re.compile(
    r"(?im)^\s*(?:TBD|TODO:|FIXME|N/A|NONE|UNKNOWN|<[^>]+>)\s*$"
)
TODO_HEADING_RE = re.compile(r"(?im)^###\s+TODO-(?P<id>\d+)\b")
CHECKBOX_ITEM_RE = re.compile(r"(?im)^[-*]\s+\[[ xX]\]")
MARKDOWN_FILE_LINK_RE = re.compile(r"\[[^\]]+\]\((?!https?://)(?P<path>[^)]+)\)")
BACKTICK_FILE_PATH_RE = re.compile(r"`(?P<path>[A-Za-z0-9_./-]+\.[A-Za-z0-9]+)`")
TARGET_FILES_HEADING_RE = re.compile(
    r"(?im)^\s*(?:\*\*Target files\*\*|#{1,6}\s+Target files)\s*$"
)
TODO_SECTION_HEADING_RE = re.compile(r"(?im)^\s*(?:\*\*[^*\n]+\*\*|#{1,6}\s+.+?)\s*$")
COMMAND_RE = re.compile(
    r"(?im)(?:`(?:python|pytest|ruff|mypy)\s+[^`]+`|"
    r"`planledger(?:\s+[^`]+)?`|"
    r"^\s*(?:python|pytest|ruff|mypy)\b|"
    r"^\s*planledger(?:\s|$))",
)
UNRESOLVED_REQUIRED_QUESTION_RE = re.compile(
    r"(?im)^[-*]\s+\[\s\]\s+REQUIRED(?:\((?P<topic>[a-z0-9_-]+)\))?:\s*(?P<question>.+?)\s*$"
)
RESOLVED_REQUIRED_QUESTION_RE = re.compile(
    r"(?im)^[-*]\s+\[[xX]\]\s+REQUIRED(?:\([a-z0-9_-]+\))?:"
)

QUESTION_CHECKBOX_RE = re.compile(
    r"(?im)^[-*]\s+\[(?P<checked>[ xX])\]\s+(?P<body>.+?)\s*$"
)
QUESTION_CLASSIFICATION_RE = re.compile(
    r"(?i)^(?P<classification>REQUIRED(?:\([a-z0-9_-]+\))?|OPTIONAL|DEFERRED|DECIDED):"
    r"\s*\S.*$"
)


def resolved_required_question_topics(text: str) -> set[str]:
    """Return the set of topics from resolved ``- [x] REQUIRED(topic):`` lines.

    Resolved required questions without a topic tag are ignored here, because the
    topic queue only tracks explicitly-tagged topics. Plain ``- [x] REQUIRED:``
    lines still count toward ``count_resolved_required_questions``.
    """
    topics: set[str] = set()
    for match in RESOLVED_REQUIRED_QUESTION_RE.finditer(text or ""):
        topic = _required_topic_from_line(match.group(0))
        if topic is not None:
            topics.add(topic)
    return topics


RESOLVED_REQUIRED_LINE_RE = re.compile(
    r"(?im)^[-*]\s+\[[xX]\]\s+REQUIRED(?:\((?P<topic>[a-z0-9_-]+)\))?:\s*(?P<body>.+?)\s*$"
)


def infer_untagged_resolved_required_question_topics(
    text: str,
    topic_questions: dict[str, str],
    *,
    resolved_topics: set[str] | None = None,
) -> set[str]:
    """Infer legacy answer topics only from one exact configured question match."""
    known_resolved = {topic.lower() for topic in resolved_topics or set()}
    inferred: set[str] = set()
    answer_suffix = re.compile(
        r"^(?P<question>.+?)\s+Answer:\s*(?P<answer>\S.*)$", re.IGNORECASE
    )
    for match in RESOLVED_REQUIRED_LINE_RE.finditer(text or ""):
        if match.group("topic") is not None:
            continue
        answered = answer_suffix.fullmatch(match.group("body"))
        if answered is None:
            continue
        question = answered.group("question")
        candidates = {
            topic.lower()
            for topic, configured_question in topic_questions.items()
            if topic.lower() not in known_resolved and configured_question == question
        }
        if len(candidates) == 1:
            topic = candidates.pop()
            inferred.add(topic)
            known_resolved.add(topic)
    return inferred


def unresolved_required_question_topics(text: str) -> set[str]:
    """Return the set of topics from unresolved ``- [ ] REQUIRED(topic):`` lines."""
    topics: set[str] = set()
    for match in UNRESOLVED_REQUIRED_QUESTION_RE.finditer(text or ""):
        topic = match.group("topic")
        if topic is not None:
            topics.add(topic)
    return topics


def _required_topic_from_line(line: str) -> str | None:
    """Extract a topic tag from a required-question line, or None when untagged."""
    match = re.search(r"REQUIRED\(([a-z0-9_-]+)\):", line or "", flags=re.IGNORECASE)
    if match is None:
        return None
    return match.group(1).lower()


def split_todo_blocks(text: str) -> list[str]:
    heading_matches = list(TODO_HEADING_RE.finditer(text))
    if heading_matches:
        blocks: list[str] = []
        for index, match in enumerate(heading_matches):
            start = match.start()
            end = (
                heading_matches[index + 1].start()
                if index + 1 < len(heading_matches)
                else len(text)
            )
            blocks.append(text[start:end].strip())
        return blocks
    checkbox_matches = list(CHECKBOX_ITEM_RE.finditer(text))
    if not checkbox_matches:
        return []
    blocks = []
    for index, match in enumerate(checkbox_matches):
        start = match.start()
        end = (
            checkbox_matches[index + 1].start()
            if index + 1 < len(checkbox_matches)
            else len(text)
        )
        blocks.append(text[start:end].strip())
    return blocks


def _file_reference_paths(text: str) -> set[str]:
    paths = {
        match.group("path").strip().removeprefix("./")
        for match in MARKDOWN_FILE_LINK_RE.finditer(text)
    }
    paths.update(
        match.group("path").strip().removeprefix("./")
        for match in BACKTICK_FILE_PATH_RE.finditer(text)
    )
    return paths


def _todo_target_file_paths(block: str) -> set[str]:
    target_lines: list[str] = []
    in_target_section = False
    for line in block.splitlines():
        if not in_target_section:
            if TARGET_FILES_HEADING_RE.match(line):
                in_target_section = True
            continue
        if TODO_SECTION_HEADING_RE.match(line):
            break
        target_lines.append(line)
    return _file_reference_paths("\n".join(target_lines))


def _validate_todo_items(
    todo_text: str,
    target_files: str,
    errors: list[str],
) -> None:
    todo_identifiers = [
        int(match.group("id")) for match in TODO_HEADING_RE.finditer(todo_text)
    ]
    duplicate_identifiers = sorted(
        {
            identifier
            for identifier in todo_identifiers
            if todo_identifiers.count(identifier) > 1
        }
    )
    if duplicate_identifiers:
        labels = ", ".join(
            f"TODO-{identifier:03d}" for identifier in duplicate_identifiers
        )
        errors.append(
            f"Component 'todo_items' contains duplicate identifiers: {labels}."
        )
    if todo_identifiers != sorted(todo_identifiers):
        errors.append(
            "Component 'todo_items' identifiers must be in monotonically increasing order."
        )

    todo_blocks = split_todo_blocks(todo_text)
    if not todo_blocks:
        errors.append(
            "Component 'todo_items' must contain at least one "
            "TODO-001 style item or checkbox item."
        )
    global_target_paths = _file_reference_paths(target_files)
    for index, block in enumerate(todo_blocks, start=1):
        label = f"todo item {index}"
        if not re.search(
            r"(?im)^\*\*Acceptance criteria\*\*|^#+\s+Acceptance criteria",
            block,
        ):
            errors.append(f"{label} must contain an Acceptance criteria section.")
        if not re.search(r"(?m)^\s*- \[[ xX]\]\s+\S+", block):
            errors.append(f"{label} must contain at least one acceptance checkbox.")
        if not re.search(r"(?im)^\*\*Target files\*\*|^#+\s+Target files", block):
            errors.append(f"{label} must contain a Target files section.")
        target_paths = _todo_target_file_paths(block)
        if not target_paths:
            errors.append(f"{label} must reference at least one target file.")
        for path in sorted(target_paths - global_target_paths):
            errors.append(
                f"{label} target file {path!r} is not listed in component 'target_files'."
            )

        if not re.search(
            r"(?im)^\*\*Validation\*\*|^#+\s+Validation",
            block,
        ):
            errors.append(f"{label} must contain a Validation section.")
        if not COMMAND_RE.search(block):
            errors.append(f"{label} must contain at least one validation command.")
    if not global_target_paths:
        errors.append(
            "Component 'target_files' must contain at least one "
            "repo-relative Markdown link or backticked file path."
        )


def validate_handoff_contents(contents: dict[str, str]) -> list[str]:
    errors: list[str] = []

    for key in (
        "summary",
        "context",
        "approach",
        "todo_items",
        "target_files",
        "validation",
        "risks",
    ):
        value = contents.get(key, "")
        if PLACEHOLDER_RE.search(value):
            errors.append(f"Component {key!r} contains unresolved placeholder content.")

    _validate_todo_items(
        contents.get("todo_items", ""),
        contents.get("target_files", ""),
        errors,
    )

    if not COMMAND_RE.search(contents.get("validation", "")):
        errors.append(
            "Component 'validation' must contain at least one validation command."
        )

    open_questions = contents.get("open_questions", "")
    if UNRESOLVED_REQUIRED_QUESTION_RE.search(open_questions):
        errors.append(
            "Component 'open_questions' contains unresolved required questions; "
            "answer them or keep the plan out of done."
        )

    for match in QUESTION_CHECKBOX_RE.finditer(open_questions):
        if match.group("checked").lower() == "x":
            continue
        classification = QUESTION_CLASSIFICATION_RE.match(match.group("body"))
        if classification is None:
            errors.append(
                "Component 'open_questions' contains unchecked unclassified questions; "
                "classify them as REQUIRED(topic), OPTIONAL, or DEFERRED."
            )
        elif classification.group("classification").upper() == "DECIDED":
            errors.append(
                "Component 'open_questions' contains an unchecked DECIDED question; "
                "mark resolved decisions as checked."
            )

    return errors


def unresolved_required_questions(text: str) -> list[str]:
    """Return the unresolved (``- [ ] REQUIRED:``) question strings in order."""
    return [
        match.group("question").strip()
        for match in UNRESOLVED_REQUIRED_QUESTION_RE.finditer(text or "")
    ]


def unresolved_required_question_topic(text: str, question: str) -> str | None:
    topics = {
        match.group("topic").lower()
        for match in UNRESOLVED_REQUIRED_QUESTION_RE.finditer(text or "")
        if match.group("question").strip() == question
        and match.group("topic") is not None
    }
    return next(iter(topics)) if len(topics) == 1 else None


def count_resolved_required_questions(text: str) -> int:
    """Count resolved (``- [x] REQUIRED:``) questions in the text."""
    return len(RESOLVED_REQUIRED_QUESTION_RE.findall(text or ""))


EXAMPLE_HEADING_RE = re.compile(r"(?im)^###\s+EXAMPLE-\d+")
SCENARIO_HEADING_RE = re.compile(r"(?im)^###\s+SCENARIO-\d+")
GIVEN_RE = re.compile(r"(?im)^\s*Given\b")
WHEN_RE = re.compile(r"(?im)^\s*When\b")
THEN_RE = re.compile(r"(?im)^\s*Then\b")
IN_SCOPE_RE = re.compile(r"(?im)^#+\s+In scope\b")
OUT_OF_SCOPE_RE = re.compile(r"(?im)^#+\s+Out of scope\b")


def split_example_blocks(text: str) -> list[str]:
    matches = list(EXAMPLE_HEADING_RE.finditer(text or ""))
    blocks: list[str] = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        blocks.append(text[match.start() : end].strip())
    return blocks


def split_scenario_blocks(text: str) -> list[str]:
    matches = list(SCENARIO_HEADING_RE.finditer(text or ""))
    blocks: list[str] = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        blocks.append(text[match.start() : end].strip())
    return blocks


def _has_placeholder_only(value: str) -> bool:
    stripped = (value or "").strip()
    return not stripped or bool(PLACEHOLDER_RE.fullmatch(stripped))


def validate_workshop_contents(contents: dict[str, str]) -> list[str]:
    errors: list[str] = []
    for key in ("story", "examples", "decisions", "scope", "acceptance_scenarios"):
        if _has_placeholder_only(contents.get(key, "")):
            errors.append(
                f"Component {key!r} must be non-empty and not placeholder-only."
            )
    examples = split_example_blocks(contents.get("examples", ""))
    if not examples:
        errors.append(
            "Component 'examples' must contain at least one EXAMPLE-001 style example."
        )
    for index, block in enumerate(examples, start=1):
        if not (
            GIVEN_RE.search(block) and WHEN_RE.search(block) and THEN_RE.search(block)
        ):
            errors.append(f"example {index} must contain Given, When, and Then steps.")
    scope = contents.get("scope", "")
    if not IN_SCOPE_RE.search(scope):
        errors.append("Component 'scope' must contain an In scope section.")
    if not OUT_OF_SCOPE_RE.search(scope):
        errors.append("Component 'scope' must contain an Out of scope section.")
    scenarios = split_scenario_blocks(contents.get("acceptance_scenarios", ""))
    if not scenarios:
        errors.append(
            "Component 'acceptance_scenarios' must contain at least one SCENARIO-001 style scenario."
        )
    for index, block in enumerate(scenarios, start=1):
        if not (
            GIVEN_RE.search(block) and WHEN_RE.search(block) and THEN_RE.search(block)
        ):
            errors.append(f"scenario {index} must contain Given, When, and Then steps.")
    if unresolved_required_questions(contents.get("open_questions", "")):
        errors.append("open_questions contains unresolved required questions.")
    return errors
