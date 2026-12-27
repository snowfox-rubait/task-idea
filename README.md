# task-idea (`tq`)

Keyboard-first idea / project / task capture for Omarchy/Hyprland users:
press `Super+N`, type one line, and every task stays connected to the
idea and purpose it came from — a thin layer over an **unmodified
Taskwarrior** backend, not a new task engine.

Taskwarrior owns storage, dependencies, recurrence, urgency, and undo.
`tq` owns what Taskwarrior does not understand: the idea -> project ->
task hierarchy, purpose, ancestry, and the `next` rule. Not a
conventional to-do list. The `tq` core (Python 3 stdlib + Taskwarrior)
runs on any Linux; the bar widget / capture panel is Omarchy-specific.

**Status (2026-12-18):** working v1, live and installed on the owner's
Omarchy PC. `Super+N` capture panel + bar widget, `tq` CLI, time-log
hook; 51/51 tests passing with Taskwarrior integration enabled (31 unit +
20 integration; unit-only runs skip the integration tests).
Capture is confirmed in daily use; the panel also triages the inbox
(promote idea -> project/task, delete, add task under a project). See [docs/HISTORY.md](docs/HISTORY.md) for
verification detail.

## Quickstart

Full walkthrough with gotchas: [docs/SETUP.md](docs/SETUP.md).

```bash
# 1. Install Taskwarrior (Arch; pkexec = graphical dialog, never sudo)
pkexec pacman -S task

# 2. Clone and initialise (tq init adds the UDAs to ~/.taskrc,
#    backs it up first, and is idempotent)
git clone https://github.com/snowfox-rubait/task-idea.git ~/Projects/task-idea
cd ~/Projects/task-idea
./tq init

# 3. Install the time-log hook
mkdir -p ~/.task/hooks
cp hooks/on-modify.tq-time-log ~/.task/hooks/
chmod +x ~/.task/hooks/on-modify.tq-time-log

# 4. Put tq on PATH and verify
ln -sf ~/Projects/task-idea/tq ~/.local/bin/tq
tq doctor

# 5. First capture
tq add "big idea" --purpose "why it matters"   # plain capture = inbox idea
tq add p: the project --parent "big idea"
tq add t: first task --parent "the project" priority:H
tq next    # first task, with ancestry + inherited purpose
tq tree    # bird's-eye hierarchy
```

For the Omarchy bar widget, capture panel, and `Super+N` keybind, see
[docs/SETUP.md](docs/SETUP.md) sections 4-6.

Example output (sample data, scratch database):

```text
$ tq next
task: first task <- project: the project <- idea: big idea
  purpose: why it matters (from idea)
  priority H

$ tq tree
? 1 big idea  -- why it matters
  # 2 the project
    - 3 first task
```

## Screenshots

<!-- TODO(owner): capture on the live Omarchy desktop and drop the
     files in docs/images/, then replace this section's list with
     image links. No placeholder/fake images on purpose. -->

Not captured yet. To add (real captures from a running Omarchy
session, sample or real data with anything private cropped out):

1. `docs/images/bar-widget.png` — the Omarchy top bar showing the
   `rubait.task` widget in `centerEnd` with an active task and elapsed
   time (and, if easy, a second crop showing the `? N` inbox state).
2. `docs/images/capture-panel.png` — the `Super+N` capture panel open:
   capture field, active/next task with ancestry + purpose, recent
   inbox ideas, Start next / Done / Stop buttons. Ideally right after
   pressing Enter on a capture, showing the panel staying open with
   the updated inbox list (the capture-feedback behaviour).
3. `docs/images/tq-terminal.png` — a terminal running `tq next` and
   `tq tree` on a small idea -> project -> task hierarchy (the text
   version is in Quickstart above).

## Documentation

- [docs/MANUAL.md](docs/MANUAL.md) — full user manual: model, panel,
  capture grammar, every command, workflows, troubleshooting.
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — the idea, why no new
  task engine was built, data model, components, limits, performance.
- [docs/SETUP.md](docs/SETUP.md) — reproduce the working system from
  scratch, including the gotchas (pkexec/polkit, stale QML, keybinds).
- [docs/HISTORY.md](docs/HISTORY.md) — timeline, the TaskFrame vs
  Taskwarrior comparison with measurements, rejected alternatives,
  problems and fixes.
- [docs/handover-2026-12-17.md](docs/handover-2026-12-17.md) — the
  original planning handover (its Tasc fork base is dead; see HISTORY).
- [CONTRIBUTING.md](CONTRIBUTING.md) — dev setup in a scratch
  Taskwarrior data dir, test commands, PR expectations.

## Repository layout

```
tq                              single-file Python CLI (stdlib only)
hooks/on-modify.tq-time-log     Taskwarrior hook -> JSONL time log
plugin/rubait.task/             Omarchy bar widget + capture panel (QML)
tests/test_tq.py                unit + integration tests
docs/                           manual, architecture, setup, history, handover
```

## Design

- Hierarchy lives in UDAs: `kind` (`idea|proj|task`), `parentuuid`,
  `purpose`, `estimate` (minutes). Dependencies use native `depends:`.
- All writes go through the `task` CLI as argv arrays. All reads go
  through `task export`. `tq` never touches Taskwarrior storage.
- Single-file Python 3 stdlib CLI. No build step, no dependencies.
- `hooks/on-modify.tq-time-log` appends start/stop transitions to a
  JSONL time log (`$TQ_TIME_LOG`, default
  `~/.local/share/task-idea/time_log.jsonl`) — the time history
  Taskwarrior itself does not keep. The hook never blocks a task
  operation; logging errors are swallowed.

### Verified Taskwarrior quirks (2026-12-17, Arch `task` 3.6.0-1)

- A UDA named `parent` is forbidden (core recurrence attribute) —
  hence `parentuuid`.
- `kind:project` is rejected when a `values` list is set — hence
  `kind:proj`.
- Recurring instances inherit UDAs, including `parentuuid`.
- Capture latency at ~500 tasks: `task add` median ~34ms. Instant
  enough for a capture overlay calling the binary directly.

### Known v1 limits (documented, not hidden)

- Single-active-task is enforced in `tq start` only. Direct
  `task start` bypasses it; `tq doctor` reports violations.
- Hierarchy integrity (kind ordering, orphans, cycles) is enforced by
  `tq` on write and checked by `tq doctor`. Direct `task` edits with
  UDAs can create states `tq` would reject.
- Hooks can be bypassed with `rc.hooks=off`; time log then has gaps.

## Setup

```bash
# 1. Install Taskwarrior (Arch)
pkexec pacman -S task

# 2. Add the UDAs to ~/.taskrc (backs up first, idempotent)
./tq init

# 3. Install the time-log hook
mkdir -p ~/.task/hooks
cp hooks/on-modify.tq-time-log ~/.task/hooks/
chmod +x ~/.task/hooks/on-modify.tq-time-log

# 4. Verify
./tq doctor
```

Environment: `TQ_TASK_BIN` (task binary path), `TASKRC`, `TASKDATA`,
`TQ_TIME_LOG`.

## Usage

```bash
tq add "big idea" --purpose "why it matters"   # plain capture = inbox idea
tq add p: the project --parent "big idea"
tq add t: first task --parent "the project" priority:H due:tomorrow
tq add > subtask of the active task
tq next            # highest-ranked unblocked task, with ancestry + purpose
tq next --limit 5 --json
tq tree            # bird's-eye hierarchy
tq start "first task"   # stops any other active task
tq stop
tq done "first task"    # completes, then shows next
tq promote "big idea"   # triage: idea -> project (again -> task)
tq promote "big idea" --to task --purpose "ship it"
tq delete "stale idea"  # refuses open children unless --cascade
tq delete "weekly report" --series  # template + all instances
tq status          # active + next + counts as JSON (bar widget feed)
tq doctor          # hierarchy integrity check
tq commands --json # machine-readable command list (AI agents)
```

Every command accepts `--json` (or `TQ_JSON=1`): `{"ok": true, ...}`
envelopes, created-node ids from `add`, JSON errors on stderr.
See [docs/MANUAL.md](docs/MANUAL.md) section 10 and `AGENTS.md`.

Selectors are a uuid, a numeric id, or a unique description substring.
Capture grammar: plain text = idea, `p:` project, `t:` task, `i:` idea,
`>` nest under the active task. Attached forms (`t:bruh`, `>subtask`)
count too.

Every node has a git-style **short id** (first 6 chars of its uuid,
shown in `tq tree` and the panel; any unique 4+ char prefix works as
a selector everywhere, unlike Taskwarrior's shifting numeric ids).
Parent grammar — build a whole tree with nothing active:

```bash
tq add "big idea"            # idea a1b2c3
tq add p@a1b2c3: the project # project under that idea
tq add @d4e5f6: first task   # kind inferred from parent (proj -> task)
tq add >9a8b7c: subtask      # subtask of any task, active or not,
tq add >6f5e4d: deeper       # nested without limit
tq add t@a1b2c3: nope        # rejected: task cannot sit under idea
```

In the panel, the `+` button on any idea/project/task row sets it as
the capture parent (default kind: idea -> project, else task). Taskwarrior tokens (`due:`, `wait:`,
`scheduled:`, `recur:`, `priority:`, `project:`, `depends:`, `+tag`)
pass through untouched, but must come last, after the title:
`t: pay rent due:tomorrow +home` works, `t: due:tomorrow pay rent`
keeps `due:tomorrow` as title text.

### The `next` rule

Pending tasks only; blocked (open `depends:`) excluded; tasks with
unfinished children excluded (do the child first); waiting and
future-scheduled excluded. Ordered by priority, then due date, then age.

## Tests

```bash
python3 -m unittest discover -s tests -v                 # unit only
TQ_TEST_TASK_BIN=/path/to/task \
  python3 -m unittest discover -s tests -v               # + integration
```

Integration tests use a throwaway `TASKDATA`/`TASKRC` and never touch
real task data. `TQ_TEST_THEME` may point at a `default.theme` file for
portable/extracted Taskwarrior builds that cannot find their theme.
CI (`.github/workflows/test.yml`) runs the same suite, integration
included, on every push and pull request.

## Omarchy plugin (`plugin/rubait.task`)

Bar widget (active task, else next, else check) + capture panel.
Installed 2026-12-17 on the target machine:

```bash
ln -sf ~/Projects/task-idea/tq ~/.local/bin/tq
mkdir -p ~/.config/omarchy/plugins/rubait.task
cp -r plugin/rubait.task/* ~/.config/omarchy/plugins/rubait.task/
omarchy plugin validate ~/.config/omarchy/plugins/rubait.task
omarchy bar put rubait.task --section centerEnd
```

Keybind in `~/.config/hypr/bindings.lua` (Firefox Neovim moved to
`Super+Alt+N` the same day; backups `bindings.lua.bak-task-idea`,
`shell.json.bak-task-idea`):

```lua
o.bind("SUPER + N", "Task capture", "omarchy-shell shell toggle rubait.task")
```

Panel: capture field (Enter saves via `tq add` argv array and stays
open with the inbox list updated, Esc closes), active/next with
ancestry + purpose, recent inbox ideas, Start next / Done / Stop
buttons. Bar shows `? N` when only inbox ideas exist. Status refreshes on open, after actions, and every 30s
only while a task is active — idle widget spawns no processes, so CLI
changes outside the panel can leave the bar label stale until the
panel opens. All task text renders `Text.PlainText`.
Note: after editing plugin QML, the bar widget instance may keep
running stale code despite hot-reload/reloadPlugins (observed
2026-12-17: label frozen while panel updated); `omarchy restart
shell` forces fresh code. `omarchy agent look plugin` reports `KeyboardPanel unavailable`
for this plugin and for built-in weather alike — a look-tool limit,
not a plugin error; verified by screenshot of the live panel instead.

## Roadmap

- Break reminders (check Omarchy's built-in reminders first),
  scheduling views, Obsidian import, tree navigation in the panel.
