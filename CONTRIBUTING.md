# Contributing to task-idea

Thanks for looking. This is a small, single-maintainer project: a
single-file Python 3 stdlib CLI (`tq`), a Taskwarrior on-modify hook,
and an Omarchy (Quickshell/QML) bar widget + capture panel, all over an
**unmodified Taskwarrior** backend. Read
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) first — the core decision
is *not* to build a task engine, and contributions that fork/patch
Taskwarrior or add a daemon/database of our own will be declined.

Good places to start are issues labelled `good first issue` /
`help wanted`.

## Dev setup

Requirements:

- Python 3 (stdlib only; developed on 3.14, no pip installs, no build
  step).
- Taskwarrior (Arch package `task`, 3.6.0-1 at setup; the binary
  reports 3.5.0). Needed for the integration tests and for running
  `tq` for real. Unit tests run without it.
- Omarchy (Arch + Hyprland + Quickshell) only if you touch
  `plugin/rubait.task/`. The `tq` core is portable Linux.

**Never develop against your real task database.** Use a scratch
`TASKDATA`/`TASKRC`/`TQ_TIME_LOG`:

```bash
git clone https://github.com/snowfox-rubait/task-idea.git
cd task-idea

export TASKDATA="$(mktemp -d)/data"
export TASKRC="$(dirname "$TASKDATA")/taskrc"
export TQ_TIME_LOG="$(dirname "$TASKDATA")/time_log.jsonl"
mkdir -p "$TASKDATA/hooks"
cp hooks/on-modify.tq-time-log "$TASKDATA/hooks/"
chmod +x "$TASKDATA/hooks/on-modify.tq-time-log"

./tq init        # appends the tq UDAs to $TASKRC (idempotent, backs up)
./tq doctor      # expect: no hierarchy problems found
./tq add "big idea" --purpose "why it matters"
./tq add p: the project --parent "big idea"
./tq add t: first task --parent "the project" priority:H
./tq next
./tq tree
```

`tq init` respects `TASKRC`, so the scratch run never touches
`~/.taskrc`. To reproduce the full installed system (plugin, keybind),
follow [docs/SETUP.md](docs/SETUP.md) — but only on a machine where you
mean it.

Environment variables: `TQ_TASK_BIN` (task binary path), `TASKRC`,
`TASKDATA`, `TQ_TIME_LOG`.

## Tests

```bash
# Unit only (integration tests skip without a task binary):
python3 -m unittest discover -s tests -v

# Full suite, integration included (throwaway TASKDATA/TASKRC,
# never touches real task data):
TQ_TEST_TASK_BIN="$(which task)" python3 -m unittest discover -s tests -v
```

Expected: 43 tests, all passing with integration enabled; unit-only
runs report 14 skipped. `TQ_TEST_THEME` may point at a `default.theme`
file for portable/extracted Taskwarrior builds that cannot find their
theme. CI (`.github/workflows/test.yml`) runs the full suite on push
and pull requests.

New behaviour needs a test. Pure model logic (next rule, hierarchy,
selectors) belongs in unit tests in `tests/test_tq.py` with synthetic
task dicts; anything that shells out to `task` belongs in the
integration class, which already sets up a throwaway data dir and the
time-log hook.

## Style / invariants

These are load-bearing, not preferences — see ARCHITECTURE.md for why:

- **Single-file, stdlib-only `tq`.** No dependencies, no build step.
  Same for the hook.
- **All writes go through the `task` CLI as argv arrays; all reads
  through `task export`.** Never a shell, never Taskwarrior storage
  files directly. Task titles are user input in an unsandboxed shell —
  the QML plugin likewise passes argv arrays and renders task text as
  `Text.PlainText`. Keep it that way.
- **The hook never blocks a task operation.** A non-zero hook exit
  rejects the modification, so logging errors are swallowed and the
  new task JSON is always echoed.
- Hierarchy lives in UDAs (`kind`, `parentuuid`, `purpose`,
  `estimate`); dependencies use native `depends:`. Note the verified
  quirks: a UDA named `parent` is forbidden, and `kind:project` is
  rejected when a `values` list is set (hence `kind:proj`).
- Match the existing code style: plain functions, `TqError` for
  user-facing failures, comments that explain *why* (especially
  Taskwarrior quirks and documented v1 limits).
- QML: after editing plugin files, the bar widget instance may keep
  running stale code despite hot-reload; `omarchy restart shell`
  forces fresh code. Verify plugin changes visually in a real Omarchy
  session and say so in the PR — headless checks cannot prove panel
  behaviour.

## Pull requests

- One topic per PR; branch from `main`.
- Run the full test suite (integration included) and paste the result
  in the PR. CI must be green.
- Update docs in the same PR when behaviour changes: README for
  user-visible changes, `docs/ARCHITECTURE.md` for design/limits,
  `docs/SETUP.md` for install changes. Documented limits are a feature
  of this repo — if your change adds one, write it down; if it removes
  one, delete the stale note.
- Say how you verified: tests, scratch-database run, live Omarchy
  session (for QML). "Implemented, pending visual check" is an
  acceptable, honest state — claiming more than you checked is not.
- No new dependencies, no paid services, no screenshots of anyone's
  real task data.

## Bug reports

Use the bug form — it asks for Omarchy/Taskwarrior versions and
`tq doctor` output. Check `tq doctor` first: hierarchy problems from
direct `task` UDA edits are a documented v1 limit, and doctor output
tells us which side of that line a report falls on.
