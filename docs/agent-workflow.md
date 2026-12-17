# Agent workflow

Planledger is designed for coding-agent use. The typical workflow follows this
loop.

## Step 1: Check status and initialize

```bash
planledger --json status
planledger init
# Create the default external root when it is absent
planledger init --create-external-store
```

This creates or validates the canonical `.ledger` project metadata and resolves
Planledger data through Ledgercore at `../ledger/planledger/<project-uuid>/data`.

## Step 2: Route to workshop or plan

Use a **workshop** when the request is about shaping a feature, finding
examples, clarifying behavior, product rules, BDD scenarios, acceptance
scenarios, or requirement exploration. Prefer workshop-first when the
`planning_workshop` prompt profile is enabled and the request is product or
behavior shaping.

Use a **plan** directly when the request is already implementation-oriented,
asks for a coding-agent handoff, names target files, asks to revise an existing
`plan-000X`, or explicitly says "create/update PLAN.md". Do not ask the user
which mode to use unless both paths are equally valid and the request cannot be
safely interpreted.

```bash
# Requirement shaping path
planledger workshop create --title "Shape: <feature>" --request "Full request text"
planledger workshop component set story --stdin --reason "Capture user intent."
planledger workshop component set examples --stdin --reason "Capture concrete examples."
planledger workshop status workshop-000X shaped --reason "Scope and examples are clear."
planledger plan create --from-workshop workshop-000X --title "Implement: <feature>"
```

```bash
# Direct implementation-handoff path
planledger plan create --title "Short description" \
    --request "Full request text"
```

Use local ids in normal CLI examples. Global selectors such as

If the request already exists on disk, use the file as the input transport instead of copying its contents into `--request`:

```bash
planledger plan create --title "Review storage migration" \
    --request-file planning/review-request.md
```

Planledger snapshots the exact UTF-8 content into the `request` component. The
source file can be deleted or changed after creation without changing the plan.

For implementation reviews and failing-test recovery, inspect the repository before writing conclusions. Establish a practical baseline, record exact commands and counts, separate production defects from stale tests, inspect call sites before dead-code claims, prioritize P0/P1/P2 findings, and stage file-level TODOs. Keep observed evidence separate from proposed changes. Export direct handoffs with an explicit descriptive path:

```bash
planledger plan export --out ledgercore_0_5_review_implementation_brief.md
```

`pl:plan-0001` are accepted when a plan is referenced across ledgers. The
canonical global ref is derived and does not create task-manager integration.

## Step 3: Populate components

Inspect the repository and collect evidence before writing components. Initial
population should use one structured batch update rather than multiple
component-set writes. Planledger mutations are serialized: do not launch writes
concurrently or chain several mutating heredocs in one shell command. Wait for
each mutation to finish, then refresh `next-action` before deciding on another
write.

```bash
cat <<'YAML' | planledger plan apply --file -
schema: planledger.structured_plan.v1
operation: update
plan_id: plan-0001
reason: Populate repository-backed implementation components.
components:
  summary: |
    Implement the requested change with a clear, reviewable handoff.
  context: |
    Record repository findings and source evidence.
  approach: |
    Choose one evidence-backed implementation path; do not leave "if needed" branches.
  todo_items: |
    ### TODO-001: Implement the requested behavior

    **Target files**

    - `src/example.py`
    - `tests/test_example.py`

    **Acceptance criteria**

    - [ ] The requested behavior is implemented and regression-tested.

    **Validation**

    - `python -m pytest -q tests/test_example.py`
  target_files: |
    - `src/example.py`
    - `tests/test_example.py`
  validation: |
    - `python -m pytest -q tests/test_example.py`
  risks: |
    - Risk: scope expansion. Mitigation: keep the change within the accepted request.
YAML
```

Update bundles require a non-empty `reason`. JSON is also supported. Use
`planledger plan component set COMPONENT --plan PLAN_ID ...` for an isolated
single-component correction, not initial population.

## Step 4: Build and validate

```bash
planledger plan build plan-0001
planledger plan validate plan-0001
```

Plan validation means the plan artifact is structurally ready for handoff.
It does not mean implementation tests have passed.

If validation fails, fix the reported issues and re-run.

## Step 5: Mark done and hand off

```bash
planledger plan status plan-0001 done --reason "Ready for implementation."
```

The `done` status means the handoff artifact is structurally ready.
The rendered Markdown artifact is the handoff deliverable.

## Step 6: Export the rendered plan

Export the rendered plan to a workspace-root-relative path so the
coding harness can find it without knowing the Planledger storage directory:

```bash
planledger plan export --plan plan-0001
# writes: ./plan-0001.md
```

## Structured bundle workflow

Structured plan bundles accept JSON or safe YAML. Every update bundle requires a non-empty `reason`; use `--dry-run` to check a hand-written bundle before applying it. Prefer one batch update for initial component population, as shown in Step 3.

## Step 7: Optional planning interview

When the project enables the `planning_workshop` prompt profile, the coding
agent (driven by the Planledger skill) asks one plan-quality question at a
time, includes a recommended answer, inspects the repository first when
possible, records required questions in `open_questions`, and stops after
each question. Planledger itself only parses and exposes the policy; it does
not interview the user.

```toml
# .ledger/planledger/config.toml
[prompt_profiles.planning_workshop]
enabled = true
activation = "always"   # or "triggered"
trigger_phrases = ["shape", "shape this feature", "shape this feature"]
```

```bash
planledger --json next-action
# next_item == "ask_plan_question" or "answer_required_question"
# result.prompt_profile.active == true
```

Required questions use `- [ ] REQUIRED(topic): ...` and must preserve the topic
when answered. Use the first-class answer command:

```bash
planledger plan question answer --plan plan-0001 --topic scope --answer "Keep the scope minimal."
```

This records a checked `REQUIRED(scope)` answer. Use `OPTIONAL` or `DEFERRED`
for intentionally open non-blocking questions, and checked `DECIDED` lines for
resolved decisions. An unchecked unclassified question blocks `done`.

## Storage and migration

Ledgercore owns the manifest, optional local override, bindings, external marker,
and resolved paths. Use `planledger --json status` or `planledger storage where`
instead of calculating paths. For legacy layouts, run `planledger migrate` first
and apply only after reviewing the read-only report with `planledger migrate apply`.
The source is preserved by default and other ledger data is never modified.
