import importlib.machinery
import importlib.util
import json
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["CLAUDE_REAP_STATE_DIR"] = tempfile.mkdtemp()
_loader = importlib.machinery.SourceFileLoader("claude_reap", os.path.join(HERE, "..", "bin", "claude-reap"))
_spec = importlib.util.spec_from_loader("claude_reap", _loader)
cr = importlib.util.module_from_spec(_spec)
_loader.exec_module(cr)

HOUR = 3600.0
NOW = 1_800_000_000.0


def session(**kw):
    s = {
        "agent": "claude", "pid": 100, "key": "100:1", "name": "s", "kind": "interactive", "status": "idle",
        "alive": True, "identity_ok": True, "is_self": False, "child_active": None,
        "idle_secs": 5 * HOUR, "job_state": None, "job_inflight": None, "nested": [],
        "cwd": "/x", "session_id": "abc", "job_id": None,
        "config_dir": os.path.expanduser("~/.claude"),
    }
    s.update(kw)
    return s


def verdict(s, kept=False, first=NOW - 600):
    return cr.evaluate(s, NOW, 3 * HOUR, kept, first)


class EvaluateTests(unittest.TestCase):
    def test_reaps_long_idle_confirmed_session(self):
        self.assertEqual(verdict(session())[0], "reap")

    def test_first_sighting_only_marks_pending(self):
        self.assertEqual(verdict(session(), first=None)[0], "pending")
        self.assertEqual(verdict(session(), first=NOW - 10)[0], "pending")

    def test_never_touches_non_idle_status(self):
        for status in ("busy", "shell", "waiting", None, "something-new"):
            self.assertEqual(verdict(session(status=status))[0], "keep", status)

    def test_recent_activity_keeps(self):
        self.assertEqual(verdict(session(idle_secs=2 * HOUR))[0], "keep")

    def test_busy_children_keep(self):
        self.assertEqual(verdict(session(child_active="node (+30s cpu)"))[0], "keep")

    def test_keep_list_and_self(self):
        self.assertEqual(verdict(session(), kept=True)[0], "keep")
        self.assertEqual(verdict(session(is_self=True))[0], "keep")

    def test_stale_entries_are_never_acted_on(self):
        self.assertEqual(verdict(session(alive=False))[0], "stale")
        self.assertEqual(verdict(session(identity_ok=False))[0], "stale")

    def test_unknown_kind_is_kept(self):
        self.assertEqual(verdict(session(kind="sdk"))[0], "keep")

    def test_bg_requires_finished_job(self):
        bg = dict(kind="bg", job_id="j1")
        self.assertEqual(verdict(session(job_state="working", job_inflight=0, **bg))[0], "keep")
        self.assertEqual(verdict(session(job_state="done", job_inflight=1, **bg))[0], "keep")
        self.assertEqual(verdict(session(job_state=None, **bg))[0], "keep")
        self.assertEqual(verdict(session(job_state="done", job_inflight=0, **bg))[0], "reap")


class DecideAllTests(unittest.TestCase):
    def state(self, **eligible):
        return {"keep": {}, "eligible": {k: NOW - 600 for k in eligible}}

    def test_host_kept_while_nested_session_is_busy(self):
        host = session(pid=1, key="1:1", nested=[2])
        child = session(pid=2, key="2:1", kind="bg", job_id="j", status="busy")
        cr.decide_all([host, child], self.state(**{"1:1": 1}), NOW, 3 * HOUR)
        self.assertEqual(host["verdict"], "keep")
        self.assertIn("hosts live session", host["reason"])

    def test_host_reaped_alongside_reapable_nested_session(self):
        host = session(pid=1, key="1:1", nested=[2])
        child = session(pid=2, key="2:1", kind="bg", job_id="j", job_state="done", job_inflight=0)
        cr.decide_all([host, child], self.state(**{"1:1": 1, "2:1": 1}), NOW, 3 * HOUR)
        self.assertEqual((host["verdict"], child["verdict"]), ("reap", "reap"))


class HelperTests(unittest.TestCase):
    def test_parse_cputime(self):
        self.assertAlmostEqual(cr.parse_cputime("0:00.12"), 0.12)
        self.assertAlmostEqual(cr.parse_cputime("346:24.36"), 346 * 60 + 24.36)
        self.assertAlmostEqual(cr.parse_cputime("1:02:03.5"), 3723.5)
        self.assertAlmostEqual(cr.parse_cputime("2-01:00:00"), 2 * 86400 + 3600)

    def test_identity_requires_matching_start_time(self):
        proc = {"command": "claude --x", "lstart": "Mon Nov 16 18:54:42 2026"}
        self.assertTrue(cr.identity_ok({"procStart": "Mon Nov 16 18:54:42 2026"}, proc))
        self.assertFalse(cr.identity_ok({"procStart": "Mon Nov 16 18:54:43 2026"}, proc))
        self.assertFalse(cr.identity_ok({"procStart": "Mon Nov 16 18:54:42 2026"},
                                        dict(proc, command="/usr/bin/vim")))

    def test_resume_hint_puts_profile_on_claude(self):
        s = session(config_dir=os.path.expanduser("~/.claude-profiles/p"), cwd=os.path.expanduser("~/w"))
        self.assertEqual(cr.resume_hint(s), "cd ~/w && CLAUDE_CONFIG_DIR=~/.claude-profiles/p claude --resume abc")
        bg = session(kind="bg", job_id="j1")
        self.assertEqual(cr.resume_hint(bg), "claude attach j1")

    def test_resume_hints_for_codex_and_agy(self):
        w = os.path.expanduser("~/w")
        cx = session(agent="codex", cwd=w, session_id="t1", config_dir=os.path.expanduser("~/.codex"))
        self.assertEqual(cr.resume_hint(cx), "cd ~/w && codex resume t1")
        self.assertIn("codex resume  (pick", cr.resume_hint(dict(cx, session_id=None)))
        ag = session(agent="agy", cwd=w, session_id="c1")
        self.assertEqual(cr.resume_hint(ag), "cd ~/w && agy --conversation c1")

    def test_rollout_created(self):
        tid, created = cr.rollout_created("rollout-2026-11-19T19-44-31-01a1f632-8fd0-76c2-a430-1b6d9c4911f1.jsonl.zst")
        self.assertEqual(tid, "01a1f632-8fd0-76c2-a430-1b6d9c4911f1")
        self.assertIsNotNone(created)


class CodexTests(unittest.TestCase):
    def test_tui_detection(self):
        tui = lambda c: (cr.parse_codex_args(c) or {}).get("tui")
        self.assertTrue(tui("/x/bin/codex"))
        self.assertTrue(tui("codex resume --last"))
        self.assertTrue(tui("codex -m gpt-5 fix the bug"))
        self.assertTrue(tui("codex --dangerously-bypass-approvals-and-sandbox"))
        self.assertFalse(tui("codex exec do it"))
        self.assertFalse(tui("/x/codex app-server --listen unix://"))
        self.assertFalse(tui("codex -c a=b mcp-server"))
        self.assertIsNone(cr.parse_codex_args("node /x/bin/codex"))
        self.assertIsNone(cr.parse_codex_args("/x/codex-code-mode-host --listen"))
        self.assertEqual(cr.parse_codex_args("codex -C sub/dir")["cd"], "sub/dir")
        self.assertEqual(cr.parse_codex_args("codex --cd=/abs")["cd"], "/abs")

    def rollout(self, rid, cwd="/w", created=1000, mtime=2000):
        return {"id": rid, "cwd": cwd, "created": created, "mtime": mtime}

    def test_rollout_created_after_start_is_owned(self):
        a = {"key": "a", "cwd": "/w", "start": 990}
        b = {"key": "b", "cwd": "/w", "start": 500}
        out = cr.attribute_rollouts([a, b], [self.rollout("r")])
        self.assertEqual([(r["id"], strong) for r, strong in out["a"]], [("r", True)])
        self.assertEqual(out["b"], [])

    def test_later_thread_counts_for_every_candidate(self):
        a = {"key": "a", "cwd": "/w", "start": 100}
        b = {"key": "b", "cwd": "/w", "start": 200}
        out = cr.attribute_rollouts([a, b], [self.rollout("r", created=9000, mtime=9500)])
        self.assertEqual([strong for _, strong in out["a"]], [False])
        self.assertEqual([strong for _, strong in out["b"]], [False])

    def test_other_cwd_and_older_writes_are_ignored(self):
        a = {"key": "a", "cwd": "/w", "start": 5000}
        out = cr.attribute_rollouts([a], [self.rollout("r1", cwd="/other", created=5001, mtime=6000),
                                          self.rollout("r2", created=10, mtime=100)])
        self.assertEqual(out["a"], [])

    def test_turns_open(self):
        def ev(t, **p):
            p["type"] = t
            return json.dumps({"type": "event_msg", "payload": p}).encode()
        started_new = ev("task_started", turn_attribution={"turn_id": "t1"})
        self.assertTrue(cr.turns_open([started_new]))
        self.assertFalse(cr.turns_open([started_new, ev("task_complete", turn_id="t1")]))
        self.assertFalse(cr.turns_open([ev("task_started", turn_id="t2"), ev("turn_aborted", turn_id="t2")]))
        self.assertTrue(cr.turns_open([ev("task_started", turn_id="t1"), ev("task_complete", turn_id="t1"),
                                       ev("task_started", turn_id="t3")]))
        self.assertFalse(cr.turns_open([b'{"type":"session_meta"}']))
        self.assertIsNone(cr.turns_open([b'{"type":"response_item"}'], whole_file=False))

    def test_busy_codex_is_kept(self):
        self.assertEqual(verdict(session(agent="codex", status="busy"))[0], "keep")
        self.assertEqual(verdict(session(agent="codex", kind="codex-exec"))[0], "keep")


class AgyTests(unittest.TestCase):
    def test_tui_detection(self):
        tui = lambda c: (cr.parse_agy_args(c) or {}).get("tui")
        self.assertTrue(tui("agy --dangerously-skip-permissions"))
        self.assertTrue(tui("/Users/x/.local/bin/agy --model m"))
        self.assertTrue(tui("agy -i 'start here'"))
        self.assertFalse(tui("agy -p hello"))
        self.assertFalse(tui("agy acp"))
        self.assertFalse(tui("agy remote-control start"))
        self.assertIsNone(cr.parse_agy_args("agyx"))
        self.assertEqual(cr.parse_agy_args("agy --conversation abc")["conversation"], "abc")

    def test_conversation_from_presence_lock(self):
        cid = "866ef2ec-3f69-4309-b8d4-15740eaa787b"
        files = {7: [("cwd", "/w"), ("101u", "/h/.gemini/antigravity-cli/presence/%s.lock" % cid)]}
        self.assertEqual(cr.agy_conversation(files, 7), ("/h/.gemini/antigravity-cli", cid))
        self.assertEqual(cr.agy_conversation({7: [("cwd", "/w")]}, 7), (None, None))


if __name__ == "__main__":
    unittest.main()
