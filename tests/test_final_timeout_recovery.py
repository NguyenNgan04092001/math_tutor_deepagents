"""Offline-only checks for the last baseline's audited infrastructure retry."""
from copy import deepcopy
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from experiments import formal
from experiments.test_dataset import session_inputs
from test_formal import FakeSession, factory
import test_permission_recovery


class FinalTimeoutRecoveryTests(unittest.TestCase):
    def setUp(self):
        fixture = test_permission_recovery.PermissionRecoveryTests()
        fixture.setUp()
        self.data, self.protocol, self.deps = fixture.data, fixture.protocol, fixture.deps
        self.old = formal.FINAL_TIMEOUT_PREVIOUS_REVISION
        self.new = "new-final-recovery-revision"
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            formal.save_json(path, fixture.record)
            self.record = formal.amend_permission_recovery(path, self.data, self.protocol, self.old, self.deps)
        scenarios = {s["scenario_id"]: s for s in self.data["scenarios"]}
        for s in self.record["sessions"]:
            if s["session_id"] == "TEST-R01:wrong_cross":
                a = s["attempts"][0]
                a["turns"] = a["turns"][:1]
                a["turns"][0]["memory_update"] = {"status": "invalid_assessment", "events": [],
                    "error": {"code": "evidence_not_in_current_learner_input"}}
                a["status"] = "assessment_incomplete"
                a["error"] = {"code": "evidence_not_in_current_learner_input"}
            if s["session_id"] not in formal.PERMISSION_SESSIONS:
                continue
            config, learners = session_inputs(scenarios[s["scenario_id"]])
            fake = FakeSession(config, s["condition"])
            t = [fake.chat(x) for x in learners]
            day = "2026-12-22"
            status, error = "completed", None
            if s["session_id"] == formal.FINAL_TIMEOUT_SESSION:
                day = formal.FINAL_TIMEOUT_DAY
                status = "tutor_failed"
                error = {"code": "agent_invoke_failed", "type": "APITimeoutError"}
                t = t[:1]
                t[0].update(reply=None, turn_status="failed", error=deepcopy(error))
                t[0]["memory_update"] = {"status": "skipped_tutor_failed", "events": [], "error": None}
                t[0]["model_trace"]["model_calls"] = [{"agent_role": "orchestrator", "status": "error",
                    "error_type": "APITimeoutError", "status_code": None, "generations": [],
                    "duration_seconds": 120.03}]
            s["attempts"].append({"attempt_id": s["session_id"] + ":a2", "status": status,
                "started_at": day + "T10:00:00+00:00", "ended_at": day + "T10:03:00+00:00",
                "run_id": fake.run_id, "turns": t, "error": error})
        formal.check_record(self.record, self.data, self.protocol, self.old, self.deps)

    def target(self, record):
        return next(s for s in record["sessions"] if s["session_id"] == formal.FINAL_TIMEOUT_SESSION)

    def amend(self, path):
        return formal.amend_final_timeout_recovery(path, self.data, self.protocol, self.new, self.deps)

    def run_day(self, record, path, **kwargs):
        return formal.run_batch(record, self.data, path, lambda _: None,
            factory=kwargs.pop("factory", factory), pause=lambda _: None,
            clock=lambda: "2026-12-23T12:00:00+00:00", **kwargs)

    def test_exact_backup_and_unchanged_history(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            formal.save_json(path, self.record)
            raw = path.read_bytes()
            updated = self.amend(path)
            self.assertEqual(path.with_name("trace.before_final_timeout_recovery_amendment.json").read_bytes(), raw)
            self.assertEqual(updated["permission_recovery_amendment"], self.record["permission_recovery_amendment"])
            self.assertEqual(formal.daily_usage(updated, formal.FINAL_TIMEOUT_DAY),
                             formal.daily_usage(self.record, formal.FINAL_TIMEOUT_DAY))
            self.assertEqual(Counter(formal.session_state(s) for s in updated["sessions"]),
                             {"completed": 22, "assessment_incomplete": 1, "retry_pending": 1})
            clean = deepcopy(updated["sessions"])
            next(s for s in clean if s["session_id"] == formal.FINAL_TIMEOUT_SESSION)["attempts"][1].pop("final_timeout_recovery")
            self.assertEqual(clean, self.record["sessions"])
            self.assertEqual(self.amend(path), updated)

    def test_same_day_single_fresh_attempt_and_selection(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            formal.save_json(path, self.record)
            updated = self.amend(path)
            before = deepcopy(self.target(updated)["attempts"])
            self.run_day(updated, path)
            a = self.target(updated)["attempts"]
            self.assertEqual(len(a), 3)
            self.assertEqual(a[:2], before)
            self.assertEqual(a[2]["status"], "completed")
            self.assertEqual(len({x["run_id"] for x in a}), 3)
            self.assertIs(formal.selected_attempt(self.target(updated)), a[2])
            formal.check_record(updated, self.data, self.protocol, self.new, self.deps)
            self.run_day(updated, path)
            self.assertEqual(len(a), 3)

    def test_third_failure_cannot_create_fourth(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            formal.save_json(path, self.record)
            updated = self.amend(path)
            self.run_day(updated, path, factory=lambda c,k,p,g: FakeSession(c,k,failure=503))
            target = self.target(updated)
            self.assertEqual(len(target["attempts"]), 3)
            self.assertEqual(formal.session_state(target), "tutor_failed")
            self.run_day(updated, path)
            self.assertEqual(len(target["attempts"]), 3)
            formal.check_record(updated, self.data, self.protocol, self.new, self.deps)

    def test_no_retry_when_quota_insufficient(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            formal.save_json(path, self.record)
            updated = self.amend(path)
            self.run_day(updated, path, other_tokens=190000)
            self.assertEqual(len(self.target(updated)["attempts"]), 2)
            self.assertEqual(formal.session_state(self.target(updated)), "retry_pending")

    def test_invalid_failure_rejected(self):
        for kind in ("reply", "extra_call", "wrong_day", "wrong_role", "generated", "wrong_error"):
            with self.subTest(kind=kind), TemporaryDirectory() as tmp:
                r = deepcopy(self.record)
                a = self.target(r)["attempts"][1]
                t = a["turns"][0]
                call = t["model_trace"]["model_calls"][0]
                if kind == "reply":
                    t["reply"] = "not eligible"
                elif kind == "extra_call":
                    t["model_trace"]["model_calls"].append(deepcopy(call))
                elif kind == "wrong_day":
                    a["ended_at"] = "2026-12-24T11:00:00+00:00"
                elif kind == "wrong_role":
                    call["agent_role"] = "diagnostic"
                elif kind == "generated":
                    call["generations"] = [{"content": "not eligible"}]
                else:
                    call["error_type"] = "PermissionDeniedError"
                path = Path(tmp) / "trace.json"
                formal.save_json(path, r)
                raw = path.read_bytes()
                with self.assertRaises(ValueError):
                    self.amend(path)
                self.assertEqual(path.read_bytes(), raw)
                self.assertFalse(path.with_name("trace.before_final_timeout_recovery_amendment.json").exists())

    def test_audit_and_third_attempt_cannot_be_forged(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            formal.save_json(path, self.record)
            updated = self.amend(path)
            for key, value in (("timeout_attempt_id", "bogus"), ("old_git_revision", "bogus"),
                               ("attempts_at_amendment", 0), ("session_id", "TEST-R02:correct")):
                falsified = deepcopy(updated)
                falsified["final_timeout_recovery_amendment"][key] = value
                with self.assertRaises(ValueError):
                    formal.check_record(falsified, self.data, self.protocol, self.new, self.deps)
            unaudited = deepcopy(self.record)
            self.target(unaudited)["attempts"].append(deepcopy(self.target(unaudited)["attempts"][1]))
            with self.assertRaises(ValueError):
                formal.check_record(unaudited, self.data, self.protocol, self.old, self.deps)

if __name__ == "__main__":
    unittest.main()
