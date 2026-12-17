# Quick start

The CLI is the only supported mutation path. The rendered Markdown artifact is
the deliverable.

```bash
# Check workspace state and resolved paths
planledger --json status
planledger storage where

# Initialize with the default external target ../ledger
planledger init --project-name "Demo" --create-external-store

# Create a new independent plan
planledger plan create --title "Add feature A" \
    --request "Please review how we can add feature A."

# Populate required components in one batch after repository inspection
cat <<'YAML' | planledger plan apply --file -
schema: planledger.structured_plan.v1
operation: update
plan_id: plan-0001
reason: Populate repository-backed implementation components.
components:
  summary: "Implement feature A with a reviewable handoff."
  context: "Record repository evidence and constraints."
  approach: "Use the existing project patterns for the smallest source-backed change."
  todo_items: |
    ### TODO-001: Implement feature A

    **Target files**

    - `src/feature.py`
    - `tests/test_feature.py`

    **Acceptance criteria**

    - [ ] Feature A works and has a regression test.

    **Validation**

    - `python -m pytest -q tests/test_feature.py`
  target_files: |
    - `src/feature.py`
    - `tests/test_feature.py`
  validation: |
    - `python -m pytest -q tests/test_feature.py`
  risks: "Risk: scope expansion. Mitigation: keep the change bounded."
YAML

# Build, validate, and complete the handoff
planledger plan build plan-0001
planledger plan validate plan-0001
planledger plan status done --plan plan-0001 --reason "Ready for coding agent handoff."
```

After `done`, the rendered Markdown artifact is stored below
`../ledger/planledger/<project-uuid>/data/plans/plan-0001/rendered/`.

Export the rendered plan to the workspace root:

```bash
planledger plan export
```

A new planning request creates a new independent plan unless the user names an
existing `plan-000X`. The `done` status means the handoff artifact is
structurally ready, not that implementation tests have passed.

Legacy layouts are migration inputs only. Inspect them with `planledger migrate`
and apply a reviewed migration with `planledger migrate apply`.
