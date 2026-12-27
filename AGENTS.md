# AGENTS.md — task-idea

For AI agents using or modifying this repo.

## Using `tq` as a tool

- Discover commands: `tq commands --json` (summary, args, examples
  per command). Human manual: `docs/MANUAL.md`.
- Always pass `--json` (or set `TQ_JSON=1`). Success is
  `{"ok": true, ...}` on stdout; failure is
  `{"ok": false, "error": "..."}` on stderr with exit code 1.
  Never parse the human-readable output.
- `tq add "<line>" --json` returns `.created` with `uuid` and
  `short_id`. Use those as selectors afterwards; description
  substrings can be ambiguous.
- Capture grammar: plain text = inbox idea, `p:` project, `t:`
  task, `i:` idea, `> subtask` under the active task,
  `p@<short_id>:` / `t@<short_id>:` / `@<short_id>:` under a parent.
  Taskwarrior tokens (`due:`, `priority:`, `recur:`, `depends:`,
  `+tag`) must trail the title.
- Hierarchy: idea under idea/root, project under idea/root, task
  under project/task/root. Task under idea is rejected.
- Guards: `done`/`delete` refuse open children (`--cascade` to
  override delete), `start` refuses dependency-blocked tasks
  (`--force` to override), plain `delete` of a recurring task
  removes one occurrence, `--series` removes template + instances.
- Read state with `tq status` (JSON), `tq tree --json`,
  `tq next --json`. Check integrity with `tq doctor --json`.
- Data is the user's real Taskwarrior database. Do not create test
  captures in it; use a throwaway `TASKDATA`/`TASKRC` for experiments.

## Modifying this repo

- `tq` is a single-file Python 3 stdlib CLI; the Omarchy panel in
  `plugin/rubait.task/` is a thin client. Keep rules in `tq`, not QML.
- Tests: `TQ_TEST_TASK_BIN=$(command -v task) python3 -m unittest
  discover -s tests` (integration tests use a throwaway database).
- `tq` and `hooks/on-modify.tq-time-log` must stay executable
  (mode 100755); a test enforces it. Do not push them through tools
  that strip file modes.
- Writes go through the `task` CLI argv arrays; never touch
  Taskwarrior storage directly. UDAs: `kind` (`idea,proj,task`),
  `purpose`, `parentuuid`, `estimate`.
