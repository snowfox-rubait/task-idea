# task-idea user manual

Complete guide to using `tq` and the Omarchy capture panel: every
command, the capture grammar, and the workflows they support.
For installation see [SETUP.md](SETUP.md); for design rationale see
[ARCHITECTURE.md](ARCHITECTURE.md).

## 1. The model

Three kinds of node, one hierarchy:

```
idea                  why something might exist
└── project           a concrete effort spawned by an idea
    └── task          something you can actually do
        └── task      subtasks nest without limit
```

Rules enforced by `tq`:

- An **idea** sits at the root or under another idea.
- A **project** sits at the root or under an idea.
- A **task** sits at the root, under a project, or under another task
  (a subtask). A task directly under an idea is rejected — put a
  project between them, or promote the idea.
- Standalone tasks and projects with no idea are fine. One idea can
  spawn many projects.
- **Dependencies are not hierarchy.** "B cannot start until A is
  done" is a Taskwarrior `depends:` edge, separate from the tree.
- Every node can carry a one-line **purpose** ("why this exists").
  `tq next` shows the nearest purpose found up the ancestry chain,
  so a small task always answers "why am I doing this?".

Storage, recurrence, dependencies, urgency, and undo belong to
**Taskwarrior** (unmodified). `tq` adds the hierarchy, purpose,
ancestry, and the `next` rule. Your data is ordinary Taskwarrior
data; `task` commands keep working on it.

## 2. The panel (Omarchy, `Super+N`)

Press `Super+N` anywhere. The capture field is focused; type one
line and press **Enter**. The panel stays open with the field
cleared, ready for the next capture. **Esc** closes it. Empty Enter
also closes.

The bar widget shows, in order of preference: the active task with
elapsed time (`▶ name 12m`), else the next task (`○ name`), else
the inbox count (`? N`), else `✓`. Clicking it toggles the panel.

Panel sections:

- **Active / Next** — current task and what `tq next` picks, with
  ancestry and purpose. Buttons: **Start next**, **Done**, **Stop**.
- **Inbox** — untriaged ideas, each with **+** (capture under it),
  **→ project**, **→ task**, **✕** (delete).
- **Projects** — open projects with open-child counts, **+ task**
  (capture under it) and **→ task** (promote; hidden when the
  project sits under an idea, where promoting would break the
  hierarchy rule).
- **Tasks** — pending tasks with **+ subtask** and **▶** (start).

The **+** buttons set a *capture parent*: the next line you type is
created under that node (default kind: under an idea → project,
otherwise → task; an explicit `p:`/`t:`/`i:`/`>` prefix in your line
overrides the default). The hint line shows the current parent;
**Esc** clears the parent first, closes the panel second.

## 3. Capture grammar

One line in, one node out. Plain text is an inbox idea — capture
never requires deciding structure up front.

| Line | Creates |
|---|---|
| `big idea` | idea (inbox) |
| `i: big idea` | idea (explicit) |
| `p: the project` | project, standalone |
| `t: first task` | task, standalone |
| `> subtask` | task under the **active** task |
| `p@a1b2c3: the project` | project under node `a1b2c3` |
| `t@d4e5f6: first task` | task under node `d4e5f6` |
| `i@a1b2c3: sub-idea` | idea under idea `a1b2c3` |
| `@d4e5f6: first task` | under `d4e5f6`, kind inferred (idea→project, else task) |
| `>9a8b7c: subtask` | subtask of task `9a8b7c`, active or not, any depth |

Attached forms count too: `t:bruh`, `>subtask`, `p@a1b2c3:project`.
The `@` selector is a short id (see §5) or a numeric id.

Options can appear anywhere in the line:

```bash
tq add "big idea" --purpose "why it matters"
tq add t: write docs --parent "the project" --estimate 45
tq add --kind task --parent a1b2c3 "explicit form"
```

`--estimate` is minutes. `--purpose "two words"` quoting works, and
apostrophes in titles are plain text: `don't forget the dog's bowl`
captures verbatim, with or without a quoted purpose after it.

### Taskwarrior tokens (must come last)

Trailing tokens pass through to Taskwarrior untouched:

```bash
tq add t: pay rent due:tomorrow +home
tq add t: weekly report due:friday recur:weekly priority:H
tq add t: deploy depends:a1b2c3 wait:tomorrow
```

Recognised: `due:`, `wait:`, `scheduled:`, `recur:`, `priority:`
(`H`/`M`/`L`), `project:`, `depends:`, `until:`, `estimate:`, and
`+tag`. They must form the trailing run of words, after the title —
that is what keeps title words like `read about project: apollo` or
`set wait:times in config` as title text instead of attributes.
`t: due:tomorrow pay rent` therefore keeps `due:tomorrow` in the
title. Put tokens last.

## 4. Commands

### `tq add <line> [--kind K] [--parent SEL] [--purpose TEXT] [--estimate MIN]`

Capture, per §3. Prints the created node with ancestry and due date.

### `tq next [--limit N] [--json]`

"What should I work on?" Pending tasks only; excludes blocked
(open `depends:`), tasks with unfinished children (do the child
first), waiting, and future-scheduled. Ordered by priority
(H > M > L > none), then due date (none last), then age. Prints
ancestry and inherited purpose:

```text
$ tq next
task: first task <- project: the project <- idea: big idea
  purpose: why it matters
```

### `tq tree [--all]`

Bird's-eye hierarchy with short ids. `--all` includes done/deleted.

### `tq start <selector> [--force]` / `tq stop [selector]`

Start a task; any other active task is stopped first (one active
task at a time). Starting a dependency-blocked task is refused,
naming the blocker; `--force` overrides. `stop` defaults to the
active task. Start/stop/done transitions are appended to the time
log (§6) by the hook.

### `tq done <selector>`

Complete a task, then print the new `next`. Refuses while the task
has open children, naming them — finish or delete the children
first, so nothing is silently orphaned.

### `tq promote <selector> [--to proj|task] [--purpose TEXT]`

Triage in place: idea → project (default) or `--to task`;
project → task. The parent link and every existing child must stay
legal under the hierarchy rules, otherwise the promotion is
rejected with the reason.

### `tq delete <selector> [--cascade] [--series]`

Delete a node. Refuses with open children unless `--cascade`
deletes the whole subtree, descendants first. For recurring tasks,
plain delete removes one occurrence; `--series` removes the
template and all instances — including a template left behind by
an earlier plain delete, matched by name or short id. `--series`
on a non-recurring task is an error, not a delete.

### `tq status`

JSON for the bar widget: active task, next task, recent inbox
ideas, projects (with open-child counts), tasks, and counts. Also
useful for scripting your own widgets.

### `tq doctor`

Health check: Taskwarrior binary/version, orphaned parents, cycles,
hierarchy-rule violations, multiple active tasks, time-log path.

### `tq init [--taskrc PATH]`

Append the `tq` UDA definitions (`kind`, `purpose`, `parentuuid`,
`estimate`) to a taskrc, with a `.bak-tq` backup. Idempotent.

## 5. Selectors and short ids

Every command that takes a `<selector>` accepts:

- a **short id** — first 6 chars of the uuid, shown in `tq tree`
  and the panel; any unique 4+ char prefix works. Stable forever,
  unlike Taskwarrior numeric ids, which shift as tasks complete.
- a full uuid;
- a numeric id (pending tasks);
- a unique case-insensitive substring of the description.
  Ambiguous substrings error and list the candidates.

## 6. Time tracking

The `on-modify.tq-time-log` hook appends every start/stop/done/
delete-while-active transition as JSON Lines to
`~/.local/share/task-idea/time_log.jsonl` (override with
`$TQ_TIME_LOG`), with uuid, description, timestamps, and
`duration_sec`. It never blocks a task operation. Estimates are
`--estimate MIN` at capture, stored as a UDA.

## 7. Workflows

**Capture now, structure later.** `Super+N`, type the thought,
Enter. It lands in the inbox as an idea. Triage when you choose:
panel **→ project** / **→ task** / **✕**, or `tq promote`.

**Plan a tree with nothing active.** Read short ids from `tq tree`
or the panel, then build top-down:

```bash
tq add "rewrite the downloader"          # idea, say a1b2c3
tq add p@a1b2c3: core engine             # project under the idea
tq add @d4e5f6: design the queue         # task under the project
tq add >9a8b7c: sketch the state machine # subtask, any depth
```

**Daily loop.** `tq next` → `tq start <id>` → work → `tq done <id>`
prints the next task. Or entirely from the panel: **Start next**,
**Done**. Break something down mid-flight with `> subtask` while
it's active.

**Dependencies.** `tq add t: deploy depends:<short-id>` — `next`
skips it and `start` refuses it until the blocker is done.

**Recurring.** `tq add t: weekly report due:friday recur:weekly`.
Done advances to the next occurrence. Delete one occurrence with
plain `tq delete`, the whole series with `--series`.

**Why am I doing this?** Put `--purpose` on the idea or project;
every descendant's `tq next` inherits the nearest one.

**Undo / backup.** It's Taskwarrior data: `task undo` reverses the
last change; back up `~/.task` (and the time log) like any other
data. Don't put the live data directory in a sync folder.

## 8. Environment

| Variable | Meaning |
|---|---|
| `TQ_TASK_BIN` | Taskwarrior binary (default `task`) |
| `TASKRC` / `TASKDATA` | Taskwarrior config / data locations |
| `TQ_TIME_LOG` | Time-log JSONL path |

## 9. Troubleshooting

- **Panel opens but capture fails / bar stale** — run `tq doctor`;
  check `~/.local/bin/tq` is executable and points at the repo.
  After updating the plugin files, `omarchy restart shell` (hot
  reload can keep stale QML alive). CLI changes made outside the
  panel can leave the bar stale until the panel opens; that is by
  design (no idle polling).
- **`no pending task matches`** — the selector matched nothing
  pending. For a leftover recurring template use
  `tq delete <name> --series`.
- **Token ended up in the title** — tokens must trail the title
  (§3). `t: pay rent due:tomorrow`, not `t: due:tomorrow pay rent`.
- **Hierarchy rejection** — task under idea, idea under project,
  etc. (§1). Promote the parent or insert the missing level.
- **Two tasks active** — only possible by starting tasks with raw
  `task start`, bypassing `tq`. `tq doctor` reports it; `tq stop`
  the extra one.

## 10. AI agents / scripting

`tq` is agent-friendly: every command is non-interactive, exits
non-zero on error, and speaks JSON.

- **Discovery:** `tq commands --json` lists every command with
  summary, argument shape, and examples (same convention as
  `omarchy commands --json`). `tq <command> --help` also works.
- **JSON output:** add `--json` to `add`, `next`, `tree`, `start`,
  `stop`, `done`, `promote`, `delete`, `doctor` (`status` is always
  JSON). Or set `TQ_JSON=1` for a whole session. Success envelopes
  are `{"ok": true, ...}`; node objects carry `uuid`, `short_id`,
  `kind`, `description`, `status`, `parent_uuid`, `purpose`,
  `inherited_purpose`, `priority`, `due`, `estimate_min`, `tags`,
  `depends`, `blocked`, `active`, and `ancestry`. `add --json`
  returns the created node, so agents never parse human text or
  guess ids. `tree --json` nests `children` under `roots`.
- **JSON errors:** with `--json` (or `TQ_JSON=1`), failures print
  `{"ok": false, "error": "..."}` to stderr and exit 1.
- **Selectors:** prefer `short_id` or `uuid` from JSON output over
  description substrings, which can be ambiguous.
- **Safety:** `done`/`delete` refuse open children; `start` refuses
  blocked tasks. Deleting is soft (Taskwarrior status), and
  `task undo` reverses the last change.
- Repo root `AGENTS.md` summarises this for coding agents.

```bash
tq commands --json
id=$(tq add "t: write the report due:tomorrow" --json | jq -r .created.short_id)
tq start "$id" --json
tq done "$id" --json        # includes the next task
tq next --json | jq .next[0]
```

## 11. Known limits

- Single-active is enforced by `tq start`; raw `task start` bypasses
  it. Hooks can be bypassed with `rc.hooks=off`.
- No sync, mobile, or web UI; the core is Linux + Taskwarrior, the
  panel is Omarchy-specific.
- Planned but not built: capture autocomplete/fuzzy parent
  selection, sticky-descend panel context, chain one-liners.
