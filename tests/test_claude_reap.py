import importlib.machinery
import importlib.util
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
        "pid": 100, "key": "100:1", "name": "s", "kind": "interactive", "status": "idle",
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


if __name__ == "__main__":
    unittest.main()
