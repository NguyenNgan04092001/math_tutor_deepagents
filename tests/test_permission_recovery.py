"""Offline-only checks for the five-session permission-denied incident amendment."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from experiments import formal
from experiments.test_dataset import load_test, session_inputs
from test_formal import FakeSession, factory


class PermissionRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.data = load_test()
        self.protocol = formal.load_protocol(formal.V2_PROTOCOL_PATH, protocol_version=2)
        self.deps = {"python": "mock"}
        self.old = "7e109ce8fabfe4de5349489dc0744c932367dfbb"
        self.new = "new-permission-recovery-revision"
        self.record = formal.new_record(self.data, self.protocol, self.old, self.deps)
        self.day = formal.PERMISSION_DAY
        scenarios = {s["scenario_id"]: s for s in self.data["scenarios"]}
        for s in self.record["sessions"]:
            config, learners = session_inputs(scenarios[s["scenario_id"]])
            fake = FakeSession(config, s["condition"])
            if s["session_id"] not in formal.PERMISSION_SESSIONS:
                earlier = "2026-12-20T10:00:00+00:00"
                s["attempts"].append({
                    "attempt_id": s["session_id"] + ":completed",
                    "status": "completed", "started_at": earlier, "ended_at": earlier,
                    "run_id": fake.run_id,
                    "turns": [fake.chat(x) for x in learners], "error": None,
                })
                continue
            t = fake.chat(learners[0])
            t["reply"] = None
            t["turn_status"] = "failed"
            t["error"] = {"code": "agent_invoke_failed", "type": "PermissionDeniedError"}
            t["memory_update"] = {"status": "skipped_tutor_failed", "events": [], "error": None}
            t["model_trace"]["model_calls"] = [{
                "agent_role": "orchestrator", "status": "error",
                "error_type": "PermissionDeniedError", "status_code": 403,
                "generations": [],
            }]
            s["attempts"].append({
                "attempt_id": s["session_id"] + ":a1",
                "status": "tutor_failed",
                "started_at": self.day + "T11:15:00+00:00",
                "ended_at": self.day + "T11:15:01+00:00",
                "run_id": fake.run_id,
                "turns": [t], "error": deepcopy(t["error"]),
            })

    def amend(self, path):
        return formal.amend_permission_recovery(path, self.data, self.protocol,
                                               self.new, self.deps)

    def test_backup_audit_and_preserve_every_failed_attempt(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            formal.save_json(path, self.record)
            raw = path.read_bytes()
            old = deepcopy(self.record)
            before = formal.daily_usage(old, self.day)
            amended = self.amend(path)
            self.assertEqual(path.with_name("trace.before_permission_recovery_amendment.json").read_bytes(), raw)
            self.assertEqual(formal.daily_usage(amended, self.day), before)
            self.assertEqual(set(amended["permission_recovery_amendment"]["recovery_attempts"]),
                             formal.PERMISSION_SESSIONS)
            for original, updated in zip(old["sessions"], amended["sessions"]):
                if original["session_id"] in formal.PERMISSION_SESSIONS:
                    self.assertEqual(original["attempts"][0]["turns"],
                                     updated["attempts"][0]["turns"])
                    self.assertEqual(original["attempts"][0]["status"], "tutor_failed")
                    self.assertEqual(formal.session_state(updated), "retry_pending")
                else:
                    self.assertEqual(original, updated)
            formal.check_record(amended, self.data, self.protocol, self.new, self.deps)
            self.assertEqual(self.amend(path), amended)

    def test_invalid_incidents_rejected_without_writing(self):
        for kind in ("wrong_http", "wrong_day", "reply", "extra_call", "wrong_error", "missing_session"):
            with self.subTest(kind=kind), TemporaryDirectory() as tmp:
                record = deepcopy(self.record)
                target = next(s for s in record["sessions"] if s["session_id"] == "TEST-C01:correct")
                a = target["attempts"][0]
                c = a["turns"][0]["model_trace"]["model_calls"][0]
                if kind == "wrong_http":
                    c["status_code"] = 429
                elif kind == "wrong_day":
                    a["started_at"] = "2026-12-20T11:15:00+00:00"
                elif kind == "reply":
                    a["turns"][0]["reply"] = "Some answer"
                elif kind == "extra_call":
                    a["turns"][0]["model_trace"]["model_calls"].append(deepcopy(c))
                elif kind == "wrong_error":
                    c["error_type"] = "APIConnectionError"
                else:
                    target["attempts"].clear()
                path = Path(tmp) / "trace.json"
                formal.save_json(path, record)
                raw = path.read_bytes()
                with self.assertRaises(ValueError):
                    self.amend(path)
                self.assertEqual(path.read_bytes(), raw)
                self.assertFalse(path.with_name("trace.before_permission_recovery_amendment.json").exists())

    def test_one_fresh_run_without_combining_turns(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            formal.save_json(path, self.record)
            amended = self.amend(path)
            prior = {s["session_id"]: deepcopy(s["attempts"][0]) for s in amended["sessions"]
                     if s["session_id"] in formal.PERMISSION_SESSIONS}
            formal.run_batch(amended, self.data, path, lambda _: None,
                             factory=factory, pause=lambda _: None,
                             clock=lambda: "2026-12-22T12:00:00+00:00")
            self.assertGreater(sum(len(s["attempts"]) == 2 for s in amended["sessions"]
                                   if s["session_id"] in formal.PERMISSION_SESSIONS), 0)
            for s in amended["sessions"]:
                if s["session_id"] not in prior:
                    continue
                a = s["attempts"][0]
                self.assertEqual(a["status"], "tutor_failed")
                self.assertEqual(a["turns"], prior[s["session_id"]]["turns"])
                if len(s["attempts"]) == 2:
                    self.assertEqual(s["attempts"][1]["status"], "completed")
                    self.assertNotEqual(a["run_id"], s["attempts"][1]["run_id"])
            formal.check_record(amended, self.data, self.protocol, self.new, self.deps)

    def test_tampered_audit_rejected(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            formal.save_json(path, self.record)
            amended = self.amend(path)
            amended["permission_recovery_amendment"]["recovery_attempts"]["TEST-C01:correct"] = "fake"
            with self.assertRaises(ValueError):
                formal.check_record(amended, self.data, self.protocol, self.new, self.deps)


if __name__ == "__main__":
    unittest.main()
