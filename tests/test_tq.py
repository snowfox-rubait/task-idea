"""Unit tests for tq's pure model + integration tests against a real
Taskwarrior binary (set TQ_TEST_TASK_BIN; skipped otherwise).

Run: python3 -m unittest discover -s tests -v
"""

import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
loader = importlib.machinery.SourceFileLoader("tq", os.path.join(ROOT, "tq"))
spec = importlib.util.spec_from_loader("tq", loader)
tq = importlib.util.module_from_spec(spec)
loader.exec_module(tq)

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)


def mk(uuid, desc, kind="task", status="pending", parent=None, **kw):
    t = {"uuid": uuid, "description": desc, "kind": kind, "status": status,
         "entry": "20261201T000000Z"}
    if parent:
        t["parentuuid"] = parent
    t.update(kw)
    return t


class TestDescribe(unittest.TestCase):
    def test_chain_order_and_own_purpose_wins(self):
        idea = mk("i1", "Big idea", kind="idea", purpose="idea purpose")
        proj = mk("p1", "Ship v1", kind="proj", parent="i1", purpose="proj purpose")
        task = mk("t1", "Write docs", kind="task", parent="p1", purpose="task purpose")
        by_uuid = tq.index([idea, proj, task])
        self.assertEqual(
            tq.describe(task, by_uuid),
            "task: Write docs <- project: Ship v1 <- idea: Big idea\n  purpose: task purpose",
        )

    def test_nearest_ancestor_purpose_wins_with_attribution(self):
        idea = mk("i1", "Big idea", kind="idea", purpose="idea purpose")
        proj = mk("p1", "Ship v1", kind="proj", parent="i1", purpose="proj purpose")
        task = mk("t1", "Write docs", kind="task", parent="p1")
        by_uuid = tq.index([idea, proj, task])
        self.assertEqual(
            tq.describe(task, by_uuid),
            "task: Write docs <- project: Ship v1 <- idea: Big idea\n"
            "  purpose: proj purpose (from proj)",
        )
        proj_no_purpose = mk("p1", "Ship v1", kind="proj", parent="i1")
        by_uuid_idea = tq.index([idea, proj_no_purpose, task])
        self.assertEqual(
            tq.describe(task, by_uuid_idea),
            "task: Write docs <- project: Ship v1 <- idea: Big idea\n"
            "  purpose: idea purpose (from idea)",
        )

    def test_no_purpose_anywhere(self):
        idea = mk("i1", "Big idea", kind="idea")
        task = mk("t1", "Sketch", kind="task", parent="i1")
        by_uuid = tq.index([idea, task])
        self.assertEqual(tq.describe(task, by_uuid), "task: Sketch <- idea: Big idea")

    def test_meta_line_combinations(self):
        task = mk(
            "t1",
            "Release",
            priority="H",
            due="20261231T000000Z",
            estimate=45,
            start="20261217T100000Z",
        )
        self.assertEqual(
            tq.describe(task, tq.index([task])),
            "task: Release\n  priority H, due 2026-12-31, estimate 45m, ACTIVE",
        )
        partial = mk("t2", "Draft", priority="M", estimate=15)
        self.assertEqual(
            tq.describe(partial, tq.index([partial])),
            "task: Draft\n  priority M, estimate 15m",
        )

    def test_unparseable_due_omits_due_fragment_without_crashing(self):
        task = mk("t1", "Check due", priority="L", due="not-a-date", estimate=10)
        self.assertEqual(
            tq.describe(task, tq.index([task])),
            "task: Check due\n  priority L, estimate 10m",
        )
        only_bad_due = mk("t2", "Only bad due", due="garbage")
        self.assertEqual(tq.describe(only_bad_due, tq.index([only_bad_due])), "task: Only bad due")


class TestResolveSelector(unittest.TestCase):
    def test_exact_uuid_can_select_a_completed_task(self):
        done = mk("3b416ebb-1b1b-478a-b86a-02c34d266495", "Send invoice", status="completed")
        other = mk("other", done["uuid"])
        self.assertIs(tq.resolve_selector([other, done], done["uuid"]), done)

    def test_numeric_id_requires_a_pending_task(self):
        done = mk("old", "Previous task", id=7, status="completed")
        pending = mk("new", "Check invoice 7", id=9)
        tasks = [done, pending]
        self.assertIs(tq.resolve_selector(tasks, "9"), pending)
        with self.assertRaisesRegex(tq.TqError, "no pending task with id 7"):
            tq.resolve_selector(tasks, "7")

    def test_substring_only_matches_pending_tasks_ignoring_case(self):
        pending = mk("open", "Review Invoice")
        tasks = [mk("old", "Invoice", status="completed"),
                 mk("gone", "Invoice", status="deleted"), pending]
        self.assertIs(tq.resolve_selector(tasks, "iNVo"), pending)

    def test_ambiguous_substring_names_both_matches(self):
        tasks = [mk("a", "Buy tea", id=1), mk("b", "Buy coffee", id=2)]
        with self.assertRaisesRegex(tq.TqError, "ambiguous") as err:
            tq.resolve_selector(tasks, "buy")
        self.assertIn("1: Buy tea", str(err.exception))
        self.assertIn("2: Buy coffee", str(err.exception))

    def test_no_matching_description(self):
        with self.assertRaisesRegex(tq.TqError, "no pending task matches"):
            tq.resolve_selector([mk("a", "Buy tea")], "coffee")


class TestNextRule(unittest.TestCase):
    def test_blocked_and_parent_with_unfinished_children_excluded(self):
        tasks = [
            mk("i1", "idea", "idea"),
            mk("p1", "proj", "proj", parent="i1"),
            mk("a", "blocker", parent="p1", priority="L"),
            mk("b", "blocked", parent="p1", priority="H", depends=["a"]),
            mk("c", "parent task", parent="p1", priority="H"),
            mk("d", "child", parent="c", priority="M"),
        ]
        got = [t["uuid"] for t in tq.next_candidates(tasks, NOW)]
        # b blocked by a; c has unfinished child d; order by priority: d, a
        self.assertEqual(got, ["d", "a"])

    def test_wait_and_scheduled_future_excluded(self):
        tasks = [
            mk("a", "waiting", wait="20261220T000000Z"),
            mk("b", "scheduled future", scheduled="20261220T000000Z"),
            mk("c", "ready"),
        ]
        got = [t["uuid"] for t in tq.next_candidates(tasks, NOW)]
        self.assertEqual(got, ["c"])

    def test_priority_then_due_then_age(self):
        tasks = [
            mk("a", "low due soon", priority="L", due="20261218T000000Z"),
            mk("b", "high no due", priority="H"),
            mk("c", "high due later", priority="H", due="20261225T000000Z"),
        ]
        got = [t["uuid"] for t in tq.next_candidates(tasks, NOW)]
        self.assertEqual(got, ["c", "b", "a"])


class TestHierarchy(unittest.TestCase):
    def test_ancestry_chain(self):
        tasks = [mk("i", "idea", "idea"), mk("p", "proj", "proj", parent="i"),
                 mk("t", "task", parent="p")]
        chain = tq.ancestry(tasks[2], tq.index(tasks))
        self.assertEqual([c["uuid"] for c in chain], ["i", "p", "t"])

    def test_cycle_raises(self):
        tasks = [mk("a", "a", parent="b"), mk("b", "b", parent="a")]
        with self.assertRaises(tq.TqError):
            tq.ancestry(tasks[0], tq.index(tasks))

    def test_validate_parent(self):
        idea = mk("i", "idea", "idea")
        proj = mk("p", "proj", "proj")
        task = mk("t", "task")
        tq.validate_parent("proj", idea)
        tq.validate_parent("task", proj)
        tq.validate_parent("task", task)
        tq.validate_parent("idea", None)
        with self.assertRaises(tq.TqError):
            tq.validate_parent("idea", task)
        with self.assertRaises(tq.TqError):
            tq.validate_parent("proj", proj)

    def test_validate_parent_full_matrix(self):
        # Pins ALLOWED_PARENTS exactly (issue #5): every child kind x
        # every parent kind + root. Docs in ARCHITECTURE.md must match.
        parents = {k: mk(k, k, k) for k in ("idea", "proj", "task")}
        allowed = {
            "idea": {"idea", None},
            "proj": {"idea", None},
            "task": {"proj", "task", None},
        }
        for child, ok_parents in allowed.items():
            for parent_kind in ("idea", "proj", "task", None):
                parent = parents[parent_kind] if parent_kind else None
                with self.subTest(child=child, parent=parent_kind):
                    if parent_kind in ok_parents:
                        tq.validate_parent(child, parent)
                    else:
                        with self.assertRaises(tq.TqError):
                            tq.validate_parent(child, parent)


class TestExecutableBits(unittest.TestCase):
    def test_tq_and_hook_are_executable(self):
        # Connector snapshot pushes strip file modes (2026-12-27);
        # this fails CI if the bits are lost again.
        for rel in ("tq", os.path.join("hooks", "on-modify.tq-time-log")):
            self.assertTrue(os.access(os.path.join(ROOT, rel), os.X_OK), rel)


class TestDescribeDueLocalDate(unittest.TestCase):
    def test_due_uses_local_date(self):
        # 2027-01-05T00:00 in Dhaka (UTC+6) is stored as
        # 2027-01-04T18:00Z; describe must show the 5th there.
        if not hasattr(time, "tzset"):
            self.skipTest("tzset unavailable")
        old = os.environ.get("TZ")
        os.environ["TZ"] = "Asia/Dhaka"
        time.tzset()
        try:
            task = mk("t", "dated", due="20270104T180000Z")
            out = tq.describe(task, {"t": task})
            self.assertIn("due 2027-01-05", out)
        finally:
            if old is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = old
            time.tzset()


class TestDoctor(unittest.TestCase):
    def doctor(self, tasks):
        version = subprocess.CompletedProcess([], 0, stdout="3.6.0\n")
        with (patch.object(tq.subprocess, "run", return_value=version),
              patch.object(tq, "export_tasks", return_value=tasks),
              patch.dict(os.environ, TQ_TIME_LOG=os.devnull),
              redirect_stdout(io.StringIO()) as output):
            code = tq.cmd_doctor(None)
        return code, output.getvalue()

    def test_clean_hierarchy(self):
        code, out = self.doctor([mk("i", "Idea", "idea"),
                                 mk("p", "Project", "proj", parent="i"),
                                 mk("t", "Task", parent="p", start="20261217T110000Z")])
        self.assertEqual(code, 0, out)
        self.assertIn("no hierarchy problems found", out)
        self.assertNotIn("problems:", out)

    def test_missing_parent(self):
        code, out = self.doctor([mk("t", "Draft", parent="missing")])
        self.assertEqual(code, 1, out)
        self.assertIn("orphan: 'Draft' parentuuid missing not found", out)

    def test_invalid_parent_kind(self):
        code, out = self.doctor([mk("p", "Draft", "proj"),
                                 mk("q", "Review", "proj", parent="p")])
        self.assertEqual(code, 1, out)
        self.assertIn("a proj cannot sit under a proj ('Draft')", out)

    def test_parent_cycle(self):
        code, out = self.doctor([mk("a", "First", parent="b"),
                                 mk("b", "Second", parent="a")])
        self.assertEqual(code, 1, out)
        self.assertIn("parent cycle detected at a ('First')", out)
        self.assertIn("parent cycle detected at b ('Second')", out)

    def test_only_pending_tasks_count_as_active(self):
        start = "20261217T110000Z"
        code, out = self.doctor([mk("a", "First", start=start),
                                 mk("b", "Second", start=start),
                                 mk("c", "Done", status="completed", start=start)])
        self.assertEqual(code, 1, out)
        self.assertIn("2 tasks active at once (single-active violated)", out)

    def test_identical_problems_are_reported_once(self):
        code, out = self.doctor([mk("a", "Draft", parent="gone"),
                                 mk("b", "Draft", parent="gone"),
                                 mk("c", "Review", parent="gone")])
        self.assertEqual(code, 1, out)
        self.assertEqual(out.count("orphan: 'Draft' parentuuid gone not found"), 1)
        self.assertEqual(out.count("orphan: 'Review' parentuuid gone not found"), 1)


class TestHookStdin(unittest.TestCase):
    """The on-modify hook must never reject a modification: whatever
    arrives on stdin, it exits 0 and echoes a task line back. Needs no
    Taskwarrior; the hook is installed into a scratch hooks dir and
    run as a subprocess, as Taskwarrior would."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="tq-hook-test-")
        self.hook = os.path.join(self.dir, "on-modify.tq-time-log")
        shutil.copy(os.path.join(ROOT, "hooks", "on-modify.tq-time-log"),
                    self.hook)
        os.chmod(self.hook, 0o755)
        self.log = os.path.join(self.dir, "time_log.jsonl")
        self.env = dict(os.environ, TQ_TIME_LOG=self.log)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def run_hook(self, stdin):
        return subprocess.run([sys.executable, self.hook], input=stdin,
                              capture_output=True, env=self.env)

    def assert_passed_through(self, stdin, echoed):
        r = self.run_hook(stdin)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, echoed)
        self.assertEqual(r.stderr, b"")
        self.assertFalse(os.path.exists(self.log))

    def test_malformed_first_line(self):
        self.assert_passed_through(b'not json\n{"uuid":"x"}\n',
                                   b'{"uuid":"x"}\n')

    def test_malformed_second_line(self):
        self.assert_passed_through(b'{"uuid":"x"}\n{"uuid": tru\n',
                                   b'{"uuid": tru\n')

    def test_invalid_utf8(self):
        self.assert_passed_through(b'{"uuid":"x"}\n{"description":"\xff"}\n',
                                   b'{"description":"\xff"}\n')

    def test_single_line(self):
        self.assert_passed_through(b'{"uuid":"x"}\n', b'{"uuid":"x"}\n')

    def test_empty_stdin(self):
        self.assert_passed_through(b"", b"")

    def test_valid_start_still_logged(self):
        old = {"uuid": "x", "description": "d", "status": "pending"}
        new = dict(old, start="20261217T120000Z")
        stdin = (json.dumps(old) + "\n" + json.dumps(new) + "\n").encode()
        r = self.run_hook(stdin)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), new)
        with open(self.log) as f:
            events = [json.loads(line) for line in f]
        self.assertEqual(events, [{"event": "start", "uuid": "x",
                                   "description": "d",
                                   "ts": "20261217T120000Z"}])


TASK_BIN = os.environ.get("TQ_TEST_TASK_BIN")


@unittest.skipUnless(TASK_BIN, "set TQ_TEST_TASK_BIN to a task binary")
class TestIntegration(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="tq-test-")
        self.data = os.path.join(self.dir, "data")
        os.makedirs(os.path.join(self.data, "hooks"))
        theme = os.environ.get("TQ_TEST_THEME")
        if theme and os.path.exists(theme):
            shutil.copy(theme, os.path.join(self.dir, "default.theme"))
        self.rc = os.path.join(self.dir, "taskrc")
        with open(self.rc, "w") as f:
            f.write(f"data.location={self.data}\nconfirmation=off\nverbose=nothing\n")
            f.write(tq.UDA_BLOCK)
        self.log = os.path.join(self.dir, "time_log.jsonl")
        hook_src = os.path.join(ROOT, "hooks", "on-modify.tq-time-log")
        hook_dst = os.path.join(self.data, "hooks", "on-modify.tq-time-log")
        shutil.copy(hook_src, hook_dst)
        os.chmod(hook_dst, 0o755)
        self.env = dict(os.environ, TQ_TASK_BIN=TASK_BIN, TASKRC=self.rc,
                        TASKDATA=self.data, TQ_TIME_LOG=self.log)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def tq_run(self, *args):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tq")] + list(args),
                           capture_output=True, text=True, env=self.env,
                           cwd=self.dir)
        return r

    def test_full_flow(self):
        r = self.tq_run("add", "big", "idea", "--purpose", "why it matters")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("idea: big idea", r.stdout)

        r = self.tq_run("add", "p:", "the", "project", "--parent", "big idea")
        self.assertEqual(r.returncode, 0, r.stderr)

        r = self.tq_run("add", "t:", "first", "task", "--parent", "the project",
                        "priority:H")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.tq_run("add", "t:", "second", "task", "--parent", "the project")
        self.assertEqual(r.returncode, 0, r.stderr)

        r = self.tq_run("next")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("task: first task <- project: the project <- idea: big idea",
                      r.stdout)
        self.assertIn("purpose: why it matters", r.stdout)

        r = self.tq_run("start", "first task")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.tq_run("status")
        status = json.loads(r.stdout)
        self.assertEqual(len(status["active"]), 1)
        self.assertEqual(status["active"][0]["description"], "first task")
        self.assertEqual(status["counts"]["ideas"], 1)

        # Single-active: starting second stops first; hook logs both.
        r = self.tq_run("start", "second task")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("stopped: first task", r.stdout)
        status = json.loads(self.tq_run("status").stdout)
        self.assertEqual([a["description"] for a in status["active"]],
                         ["second task"])

        r = self.tq_run("done", "second task")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("next:", r.stdout)

        with open(self.log) as f:
            events = [json.loads(line) for line in f if line.strip()]
        kinds = [(e["event"], e["description"]) for e in events]
        self.assertIn(("start", "first task"), kinds)
        self.assertIn(("stop", "first task"), kinds)
        self.assertIn(("start", "second task"), kinds)
        done_stop = [e for e in events
                     if e["event"] == "stop" and e["description"] == "second task"]
        self.assertTrue(done_stop and done_stop[0]["reason"] == "done")

        r = self.tq_run("doctor")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("no hierarchy problems", r.stdout)

    def export(self):
        r = subprocess.run([TASK_BIN, "export"], capture_output=True,
                           text=True, env=self.env, cwd=self.dir)
        self.assertEqual(r.returncode, 0, r.stderr)
        return {t["description"]: t for t in json.loads(r.stdout)}

    def ok(self, *args):
        r = self.tq_run(*args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def make_hierarchy(self):
        self.ok("add", "big", "idea", "--purpose", "why it matters")
        self.ok("add", "p:", "the", "project", "--parent", "big idea")
        self.ok("add", "t:", "first", "task", "--parent", "the project",
                "priority:H")

    def test_tree(self):
        self.make_hierarchy()
        first_id = self.export()["first task"]["id"]
        self.ok("add", "t:", "second", "task", "--parent", "the project",
                f"depends:{first_id}")
        self.ok("add", "t:", "finished", "task", "--parent", "the project")
        self.ok("done", "finished task")
        self.ok("start", "first task")
        ids = {d: t["uuid"][:6] for d, t in self.export().items()}

        out = self.ok("tree").stdout.splitlines()
        self.assertEqual(out, [
            f"? {ids['big idea']} big idea  -- why it matters",
            f"  # {ids['the project']} the project",
            f"    - {ids['first task']} first task  [ACTIVE]",
            f"    - {ids['second task']} second task  [blocked]",
        ])

        out = self.ok("tree", "--all").stdout
        self.assertIn("finished task  [completed]", out)
        # Completed tasks have no working-set id; they nest like the rest.
        self.assertRegex(out, r"    - [0-9a-f]{6} finished task")

    def test_stop_without_selector(self):
        r = self.ok("stop")
        self.assertEqual(r.stdout.strip(), "nothing active")

        self.make_hierarchy()
        self.ok("start", "first task")
        r = self.ok("stop")
        self.assertEqual(r.stdout.strip(), "stopped: first task")
        status = json.loads(self.ok("status").stdout)
        self.assertEqual(status["active"], [])
        self.assertEqual(self.ok("stop").stdout.strip(), "nothing active")

        with open(self.log) as f:
            events = [json.loads(line) for line in f if line.strip()]
        self.assertEqual([(e["event"], e.get("reason")) for e in events],
                         [("start", None), ("stop", "stop")])

    def test_next_json_and_limit(self):
        self.make_hierarchy()
        self.ok("add", "t:", "medium", "task", "--parent", "the project",
                "priority:M")
        self.ok("add", "t:", "plain", "task", "--parent", "the project")

        r = self.ok("next", "--json", "--limit", "2")
        shown = json.loads(r.stdout)["next"]
        self.assertEqual([t["description"] for t in shown],
                         ["first task", "medium task"])
        first = shown[0]
        self.assertEqual(set(first), {
            "uuid", "short_id", "id", "kind", "description", "purpose", "priority",
            "due", "estimate_min", "active", "elapsed_sec", "ancestry",
            "status", "parent_uuid", "tags", "depends", "recur",
            "blocked", "inherited_purpose"})
        self.assertEqual(first["kind"], "task")
        self.assertEqual(first["priority"], "H")
        self.assertFalse(first["active"])
        self.assertIsNone(first["elapsed_sec"])
        self.assertEqual(
            [(a["kind"], a["description"]) for a in first["ancestry"]],
            [("idea", "big idea"), ("proj", "the project"),
             ("task", "first task")])
        self.assertEqual(first["ancestry"][0]["purpose"], "why it matters")

        self.assertEqual(len(json.loads(self.ok("next", "--json").stdout)["next"]), 1)
        r = self.ok("next", "--limit", "3")
        self.assertEqual(r.stdout.count("task: "), 3)

    def test_init(self):
        rc = os.path.join(self.dir, "fresh-taskrc")
        original = f"data.location={self.data}\nconfirmation=off"  # no final newline
        with open(rc, "w") as f:
            f.write(original)
        env = dict(self.env, TASKRC=rc)

        def init():
            r = subprocess.run([sys.executable, os.path.join(ROOT, "tq"), "init"],
                               capture_output=True, text=True, env=env,
                               cwd=self.dir)
            self.assertEqual(r.returncode, 0, r.stderr)
            return r.stdout

        out = init()
        self.assertIn(f"backed up existing taskrc to {rc}.bak-tq", out)
        self.assertIn(f"{rc}: appended tq UDA definitions", out)
        with open(rc + ".bak-tq") as f:
            self.assertEqual(f.read(), original)
        with open(rc) as f:
            appended = f.read()
        self.assertEqual(appended, original + "\n" + tq.UDA_BLOCK)

        out = init()
        self.assertIn(f"{rc}: tq UDAs already present, left unchanged", out)
        self.assertNotIn("backed up", out)
        with open(rc) as f:
            self.assertEqual(f.read(), appended)
        with open(rc + ".bak-tq") as f:
            self.assertEqual(f.read(), original)

        # No taskrc yet: created from scratch, nothing to back up.
        new_rc = os.path.join(self.dir, "new-taskrc")
        env["TASKRC"] = new_rc
        out = init()
        self.assertNotIn("backed up", out)
        self.assertFalse(os.path.exists(new_rc + ".bak-tq"))
        with open(new_rc) as f:
            self.assertEqual(f.read(), tq.UDA_BLOCK)

    def test_nest_under_active(self):
        self.make_hierarchy()
        r = self.tq_run("add", ">", "orphan", "subtask")
        self.assertEqual(r.returncode, 1)
        self.assertIn("none is active", r.stderr)
        self.assertNotIn("orphan subtask", self.export())

        self.ok("start", "first task")
        r = self.ok("add", ">", "sub", "step")
        self.assertIn("task: sub step <- task: first task <- project: the project"
                      " <- idea: big idea", r.stdout)
        tasks = self.export()
        self.assertEqual(tasks["sub step"]["kind"], "task")
        self.assertEqual(tasks["sub step"]["parentuuid"],
                         tasks["first task"]["uuid"])

    def test_passthrough_tokens_and_estimate(self):
        self.env["TZ"] = "UTC"
        self.make_hierarchy()
        r = self.ok("add", "t:", "errand", "due:2027-01-15", "+home",
                    "priority:M", "--parent", "the project", "--estimate", "30")
        self.assertIn("task: errand <- project: the project", r.stdout)
        self.assertIn("priority M, due 2027-01-15, estimate 30m", r.stdout)
        t = self.export()["errand"]
        self.assertEqual(t["description"], "errand")
        due_local = tq.parse_tw_date(t["due"]).astimezone().date().isoformat()
        self.assertEqual(due_local, "2027-01-15")
        self.assertEqual(t["tags"], ["home"])
        self.assertEqual(t["priority"], "M")
        self.assertEqual(t["estimate"], 30)

    def test_single_argument_capture_line(self):
        # The capture panel passes the whole line as one argv entry.
        self.make_hierarchy()
        self.ok("add", 't: write docs --parent "the project" --purpose "two words"')
        t = self.export()["write docs"]
        self.assertEqual(t["kind"], "task")
        self.assertEqual(t["purpose"], "two words")
        self.assertEqual(t["parentuuid"], self.export()["the project"]["uuid"])

        # A lone apostrophe is text, not quoting (review 2026-12-27 #1).
        self.ok("add", "don't forget milk")
        self.assertIn("don't forget milk", self.export())
        # Apostrophe and real quoting in the same line.
        self.ok("add", "don't stop --purpose \"two words\"")
        self.assertEqual(self.export()["don't stop"]["purpose"], "two words")
        # Trailing possessive apostrophe plus single-quoted purpose.
        self.ok("add", "dogs' bowl --purpose 'two words'")
        self.assertEqual(self.export()["dogs' bowl"]["purpose"], "two words")

    def test_illegal_parent_rejected(self):
        self.tq_run("add", "t:", "lonely", "task")
        r = self.tq_run("add", "i:", "bad", "idea", "--parent", "lonely task")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("cannot sit under", r.stderr)

    def test_promote_idea_to_project_to_task(self):
        self.ok("add", "rough", "idea")
        r = self.ok("promote", "rough idea")
        self.assertIn("project: rough idea", r.stdout)
        self.assertEqual(self.export()["rough idea"]["kind"], "proj")
        # status lists it as a project with no open children
        status = json.loads(self.ok("status").stdout)
        self.assertEqual([p["description"] for p in status["projects"]],
                         ["rough idea"])
        self.assertEqual(status["projects"][0]["open_children"], 0)
        r = self.ok("promote", "rough idea", "--purpose", "ship it")
        self.assertIn("task: rough idea", r.stdout)
        t = self.export()["rough idea"]
        self.assertEqual(t["kind"], "task")
        self.assertEqual(t["purpose"], "ship it")

    def test_promote_rejected_when_children_would_break(self):
        self.make_hierarchy()  # idea > project > tasks
        r = self.tq_run("promote", "big idea")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("cannot promote", r.stderr)
        self.assertEqual(self.export()["big idea"]["kind"], "idea")

    def test_delete_refuses_open_children_then_cascade(self):
        self.make_hierarchy()
        r = self.tq_run("delete", "the project")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--cascade", r.stderr)
        r = self.ok("delete", "the project", "--cascade")
        self.assertIn("deleted: the project", r.stdout)
        remaining = self.export()
        self.assertEqual(remaining["the project"]["status"], "deleted")
        self.assertEqual(remaining["first task"]["status"], "deleted")
        self.assertEqual(remaining["big idea"]["status"], "pending")

    def test_attached_capture_prefixes(self):
        self.ok("add", "t:bruh")
        self.assertEqual(self.export()["bruh"]["kind"], "task")
        self.ok("add", "p:sidequest")
        self.assertEqual(self.export()["sidequest"]["kind"], "proj")
        self.ok("start", "bruh")
        self.ok("add", ">sub-bruh")
        sub = self.export()["sub-bruh"]
        self.assertEqual(sub["kind"], "task")
        self.assertEqual(sub["parentuuid"], self.export()["bruh"]["uuid"])

    def test_parent_grammar_and_short_ids(self):
        self.ok("add", "root", "idea")
        idea = self.export()["root idea"]
        sid = idea["uuid"][:6]
        # p@SEL: project under the idea, by short id
        self.ok("add", f"p@{sid}:", "child", "project")
        proj = self.export()["child project"]
        self.assertEqual(proj["kind"], "proj")
        self.assertEqual(proj["parentuuid"], idea["uuid"])
        # @SEL: kind inferred (project -> task), numeric id selector
        self.ok("add", f"@{proj['id']}:", "first", "job")
        job = self.export()["first job"]
        self.assertEqual(job["kind"], "task")
        self.assertEqual(job["parentuuid"], proj["uuid"])
        # >SEL: subtask of a non-active task, then nest one deeper
        self.ok("add", f">{job['uuid'][:6]}:", "sub", "job")
        sub = self.export()["sub job"]
        self.assertEqual(sub["parentuuid"], job["uuid"])
        self.ok("add", f">{sub['uuid'][:6]}:deep", "job")
        self.assertEqual(self.export()["deep job"]["parentuuid"], sub["uuid"])
        # short id works as a selector everywhere; promoting the root
        # idea must fail because it has a project child
        r = self.tq_run("promote", sid)
        self.assertNotEqual(r.returncode, 0)

    def test_panel_parent_line_tokens(self):
        # Panel passes one line plus --parent; trailing tokens must
        # still parse (review #3), title colon-words stay title (#4).
        self.make_hierarchy()
        proj = self.export()["the project"]["uuid"]
        self.ok("add", "t: ship it due:2027-01-15 priority:H +home",
                "--parent", proj)
        t = self.export()["ship it"]
        due_local = tq.parse_tw_date(t["due"]).astimezone().date().isoformat()
        self.assertEqual(due_local, "2027-01-15")
        self.assertEqual(t["priority"], "H")
        self.assertEqual(t["tags"], ["home"])
        self.ok("add", "read about project: apollo")
        self.assertIn("read about project: apollo", self.export())
        self.ok("add", "set wait:times in config")
        self.assertIn("set wait:times in config", self.export())

    def test_done_refuses_open_children(self):
        self.make_hierarchy()
        r = self.tq_run("done", "the project")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("open child", r.stderr)
        self.ok("done", "first task")
        self.ok("done", "the project")

    def test_start_blocked_refused_unless_force(self):
        self.make_hierarchy()
        first_id = self.export()["first task"]["id"]
        self.ok("add", "t:", "blocked", "job", "--parent", "the project",
                f"depends:{first_id}")
        r = self.tq_run("start", "blocked job")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("blocked by: first task", r.stderr)
        self.ok("start", "blocked job", "--force")

    def test_delete_while_active_closes_time_log(self):
        self.make_hierarchy()
        self.ok("start", "first task")
        self.ok("delete", "first task")
        with open(self.log) as f:
            events = [json.loads(line) for line in f if line.strip()]
        stops = [e for e in events if e["event"] == "stop"]
        self.assertEqual(len(stops), 1)
        self.assertEqual(stops[0]["reason"], "deleted")


    def test_delete_series_removes_template_and_instances(self):
        self.ok("add", "t:", "weekly", "report", "due:tomorrow", "recur:weekly")
        # export() keys by description, collapsing template+instance;
        # read the raw list for series assertions.
        def series(desc):
            r = subprocess.run([TASK_BIN, "export"], capture_output=True,
                               text=True, env=self.env, cwd=self.dir)
            return [t for t in json.loads(r.stdout)
                    if t["description"] == desc]
        self.assertTrue(any(t.get("status") == "recurring"
                            for t in series("weekly report")))
        # Plain delete removes one instance, template survives.
        self.ok("delete", "weekly report")
        self.assertTrue(any(t.get("status") == "recurring"
                            for t in series("weekly report")))
        # Leftover template (instance plain-deleted above) is still
        # reachable by name and by short id via --series.
        template = [t for t in series("weekly report")
                    if t.get("status") == "recurring"][0]
        self.ok("delete", template["uuid"][:6], "--series")
        self.assertEqual(
            [t for t in series("weekly report")
             if t.get("status") in ("pending", "recurring")], [])
        # --series on a fresh series removes template + instances.
        self.ok("add", "t:", "daily", "standup", "due:tomorrow", "recur:daily")
        self.ok("delete", "daily standup", "--series")
        remaining = [t for t in series("daily standup")
                     if t.get("status") in ("pending", "recurring")]
        self.assertEqual(remaining, [])
        # --series on a non-recurring task is an error, not a delete.
        self.ok("add", "t:", "one", "off")
        r = self.tq_run("delete", "one off", "--series")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.export()["one off"]["status"], "pending")

    def test_json_agent_interface(self):
        # add --json returns the created node with stable ids.
        r = self.ok("add", "agent idea", "--json")
        created = json.loads(r.stdout)["created"]
        self.assertEqual(created["kind"], "idea")
        self.assertEqual(len(created["short_id"]), 6)
        # tree --json nests children.
        self.ok("add", f"p@{created['short_id']}:", "agent project", "--json")
        tree = json.loads(self.ok("tree", "--json").stdout)
        root = [n for n in tree["roots"]
                if n["description"] == "agent idea"][0]
        self.assertEqual(root["children"][0]["description"], "agent project")
        self.assertEqual(root["children"][0]["parent_uuid"], created["uuid"])
        # next/doctor/commands --json envelopes.
        self.ok("add", "t:", "agent task", "--json")
        nxt = json.loads(self.ok("next", "--json").stdout)
        self.assertTrue(nxt["ok"])
        self.assertEqual(nxt["next"][0]["description"], "agent task")
        doc = json.loads(self.ok("doctor", "--json").stdout)
        self.assertTrue(doc["ok"], doc)
        cmds = json.loads(self.ok("commands", "--json").stdout)
        self.assertIn("add", [c["name"] for c in cmds["commands"]])
        # start/done/delete --json; errors are JSON on stderr, exit 1.
        started = json.loads(self.ok("start", "agent task", "--json").stdout)
        self.assertTrue(started["node"]["active"])
        done = json.loads(self.ok("done", "agent task", "--json").stdout)
        self.assertEqual(done["node"]["status"], "completed")
        err = self.tq_run("delete", "no such node xyz", "--json")
        self.assertEqual(err.returncode, 1)
        self.assertFalse(json.loads(err.stderr)["ok"])
        deleted = json.loads(self.ok(
            "delete", created["short_id"], "--cascade", "--json").stdout)
        self.assertEqual(deleted["count"], 2)

if __name__ == "__main__":
    unittest.main()
