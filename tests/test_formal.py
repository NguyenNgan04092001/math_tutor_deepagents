import json
from collections import Counter
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from experiments.formal import (load_protocol, build_schedule, new_record, check_record,
    run_batch, daily_usage, can_start, selected_attempt, session_state, make_review_packet,
    retryable, main, amend_daily_schedule, ORIGINAL_FREEZE_REVISION, amend_quota_schedule,
    FIRST_SCHEDULING_REVISION, PREVIOUS_BUDGET)
from experiments.test_dataset import load_test
from experiments.diagnostic_conditions import CONDITIONS
from experiments.research_session import ResearchTutorSession, ResearchTurnError


class FakeTutor:
    def invoke(self, payload):
        return {"messages": payload["messages"] + [{"role": "assistant", "content": "Проверим решение."}]}


class FakeSession:
    def __init__(self, config, condition, failure=None):
        self.base = ResearchTutorSession(agent=FakeTutor(), scenario=config, condition=condition,
            memory_assessor=lambda payload: [
                {"diagnosis_id": r["diagnosis_id"], "verdict": "insufficient",
                 "evidence": "", "reason": "Mock only"} for r in payload["learner_memory"]])
        self.run_id = self.base.run_id
        self.failure = failure

    def chat(self, learner):
        t = self.base.chat(learner)
        t["model_trace"] = {"model_calls": [{"status": "completed", "generations": [
            {"usage_metadata": {"total_tokens": 3500}}]} for _ in range(4)]}
        if self.failure:
            t["reply"] = None
            t["turn_status"] = "failed"
            t["error"] = {"code": "agent_invoke_failed", "type": "FakeProviderError"}
            t["memory_update"] = {"status": "skipped_tutor_failed", "events": [], "error": None}
            t["model_trace"]["model_calls"].append({"status": "error",
                "status_code": self.failure, "generations": []})
            raise ResearchTurnError(t)
        return t


def factory(config, condition, protocol, progress):
    return FakeSession(config, condition)


class FormalTests(unittest.TestCase):
    def setUp(self):
        self.data = load_test()
        self.protocol = load_protocol()
        self.protocol["status"] = "frozen"
        self.record = new_record(self.data, self.protocol, "fake-sha", {"python": "mock"})
        self.day = "2026-12-19"

    def run_day(self, path, **kwargs):
        return run_batch(self.record, self.data, path, lambda _: None,
                         factory=kwargs.pop("factory", factory), pause=lambda _: None,
                         clock=lambda: self.day + "T12:00:00+00:00", **kwargs)

    def test_schedule_deterministic_balanced_and_complete(self):
        a = build_schedule(self.data, 42)
        self.assertEqual(a, build_schedule(self.data, 42))
        self.assertEqual(len(a), 24)
        self.assertEqual(len({s["session_id"] for s in a}), 24)
        for offset in range(0, 24, 4):
            chunk = a[offset:offset+4]
            self.assertEqual(len({s["scenario_id"] for s in chunk}), 1)
            self.assertEqual({s["condition"] for s in chunk}, set(CONDITIONS))
        for pos in range(4):
            counts = Counter(s["condition"] for s in a[pos::4])
            self.assertEqual(set(counts), set(CONDITIONS))
            self.assertLessEqual(max(counts.values()) - min(counts.values()), 1)

    def test_dry_and_draft_live_never_call_model(self):
        with patch("sys.argv", ["formal"]), patch("builtins.print"), \
                patch("experiments.formal.ResearchTutorSession.from_model") as model:
            self.assertEqual(main(), 0)
            model.assert_not_called()
        draft = deepcopy(self.protocol)
        draft["status"] = "draft"
        with patch("sys.argv", ["formal", "--live"]), patch("sys.stderr"), \
                patch("experiments.formal.load_protocol", return_value=draft), \
                patch("experiments.formal.ResearchTutorSession.from_model") as model:
            with self.assertRaises(SystemExit):
                main()
            model.assert_not_called()

    def test_daily_cap_survives_reload_and_resumes(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            self.run_day(path)
            self.assertEqual(daily_usage(self.record, self.day), {"attempts": 4, "tokens": 168000, "requests": 48})
            self.record = json.loads(path.read_text())
            check_record(self.record, self.data, self.protocol, "fake-sha", {"python": "mock"})
            self.run_day(path)
            self.assertEqual(len([s for s in self.record["sessions"] if s["attempts"]]), 4)
            self.day = "2026-12-20"
            self.run_day(path)
            self.assertEqual(len([s for s in self.record["sessions"] if s["attempts"]]), 8)
            ids = [s["attempts"][0]["run_id"] for s in self.record["sessions"] if s["attempts"]]
            self.assertEqual(len(set(ids)), 8)

    def test_amend_schedule_preserves_trace_and_uses_fourth_attempt(self):
        class LowUsageSession(FakeSession):
            def chat(self, learner):
                t = super().chat(learner)
                for call in t["model_trace"]["model_calls"]:
                    call["generations"][0]["usage_metadata"]["total_tokens"] = 1000
                return t
        low = lambda c,k,p,g: LowUsageSession(c,k)
        self.protocol = {**self.protocol, **PREVIOUS_BUDGET}
        old = {**self.protocol, "daily_attempt_cap": 3}
        deps = {"python": "mock"}
        self.record = new_record(self.data, old, ORIGINAL_FREEZE_REVISION, deps)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            self.run_day(path, factory=low)
            previous = deepcopy(self.record)
            raw = path.read_bytes()
            self.assertEqual(daily_usage(previous, self.day)["attempts"], 3)
            self.assertFalse(can_start(previous, self.day))
            self.record = amend_daily_schedule(path, self.data, self.protocol, "new-sha", deps)
            self.assertEqual(self.record["sessions"], previous["sessions"])
            self.assertEqual(self.record["experiment_id"], previous["experiment_id"])
            self.assertEqual((path.parent / "trace.before_schedule_amendment.json").read_bytes(), raw)
            self.assertEqual(self.record["schedule_amendments"][0]["attempts_at_amendment"], 3)
            self.assertTrue(can_start(self.record, self.day))
            self.assertEqual(amend_daily_schedule(path, self.data, self.protocol, "new-sha", deps), self.record)
            self.run_day(path, factory=low)
            self.assertEqual(daily_usage(self.record,self.day)["attempts"],4)
            self.assertEqual(self.record["sessions"][:3],previous["sessions"][:3])
            self.assertFalse(can_start(self.record,self.day))

    def test_amend_rejects_changed_settings_or_dependencies(self):
        self.protocol = {**self.protocol, **PREVIOUS_BUDGET}
        old = {**self.protocol, "daily_attempt_cap":3, "max_tokens":1024}
        deps = {"python":"mock"}
        record = new_record(self.data, old, ORIGINAL_FREEZE_REVISION, deps)
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"trace.json"
            path.write_text(json.dumps(record))
            raw = path.read_bytes()
            with self.assertRaises(ValueError):
                amend_daily_schedule(path,self.data,self.protocol,"new-sha",deps)
            self.assertEqual(path.read_bytes(),raw)
            self.assertFalse((path.parent/"trace.before_schedule_amendment.json").exists())
            record["protocol"]["max_tokens"] = 2048
            path.write_text(json.dumps(record))
            with self.assertRaises(ValueError):
                amend_daily_schedule(path,self.data,self.protocol,"new-sha",{"python":"other"})

    def test_quota_amendment_preserves_both_audits_and_continues_same_day(self):
        class LowUsageSession(FakeSession):
            def chat(self, learner):
                t = super().chat(learner)
                for call in t["model_trace"]["model_calls"]:
                    call["generations"][0]["usage_metadata"]["total_tokens"] = 1000
                return t
        low = lambda c,k,p,g: LowUsageSession(c,k)
        deps = {"python": "mock"}
        previous = {**self.protocol, **PREVIOUS_BUDGET}
        initial = {**previous, "daily_attempt_cap": 3}
        self.record = new_record(self.data, initial, ORIGINAL_FREEZE_REVISION, deps)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            self.run_day(path, factory=low)
            self.record = amend_daily_schedule(path, self.data, previous, FIRST_SCHEDULING_REVISION, deps)
            original_backup = (path.parent / "trace.before_schedule_amendment.json").read_bytes()
            self.run_day(path, factory=low)
            before = deepcopy(self.record)
            raw = path.read_bytes()
            self.assertEqual(daily_usage(before, self.day)["attempts"], 4)
            self.assertFalse(can_start(before, self.day))
            with self.assertRaises(ValueError):
                amend_quota_schedule(path, self.data, self.protocol, "quota-sha", {"python": "different"})
            self.assertEqual(path.read_bytes(), raw)
            self.record = amend_quota_schedule(path, self.data, self.protocol, "quota-sha", deps)
            self.assertEqual(self.record["sessions"], before["sessions"])
            self.assertEqual(self.record["experiment_id"], before["experiment_id"])
            self.assertEqual(self.record["schedule_amendments"][0], before["schedule_amendments"][0])
            self.assertEqual(self.record["schedule_amendments"][1]["attempts_at_amendment"], 4)
            self.assertEqual((path.parent / "trace.before_quota_amendment.json").read_bytes(), raw)
            self.assertEqual((path.parent / "trace.before_schedule_amendment.json").read_bytes(), original_backup)
            self.assertEqual(amend_quota_schedule(path, self.data, self.protocol, "quota-sha", deps), self.record)
            self.assertTrue(can_start(self.record, self.day))
            self.run_day(path, factory=low)
            self.assertGreater(daily_usage(self.record,self.day)["attempts"], 4)
            self.assertEqual(self.record["sessions"][:4], before["sessions"][:4])
            self.assertFalse(can_start(self.record,self.day))

    def test_external_quota_reserve_prevents_start(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            self.assertFalse(can_start(self.record, self.day, other_tokens=150001))
            self.assertFalse(can_start(self.record, self.day, other_requests=72))
            self.run_day(path, other_tokens=160000, factory=lambda *_: self.fail("API not allowed"))
            self.assertEqual(daily_usage(self.record, self.day)["attempts"], 0)

    def test_transient_retry_next_day_and_first_success_selected(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            self.run_day(path, factory=lambda c,k,p,g: FakeSession(c,k,429))
            s = self.record["sessions"][0]
            self.assertEqual(session_state(s), "retry_pending")
            self.assertEqual(daily_usage(self.record,self.day)["tokens"], 22000)
            self.run_day(path, factory=lambda *_: self.fail("No same-day retry"))
            self.day = "2026-12-20"
            self.run_day(path)
            self.assertEqual(len(s["attempts"]), 2)
            self.assertEqual(s["attempts"][0]["status"], "retry_pending")
            self.assertEqual(selected_attempt(s)["status"], "completed")
            self.assertNotEqual(s["attempts"][0]["run_id"], selected_attempt(s)["run_id"])

    def test_invalid_assessment_not_retryable_even_with_prior_provider_error(self):
        trace = {"turn_status": "completed", "memory_update": {"status": "invalid_assessment"},
                 "model_trace": {"model_calls": [{"status": "error", "status_code": 429}]}}
        self.assertFalse(retryable(trace))

    def test_not_retry_invalid_request_and_no_third_attempt(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            self.run_day(path, factory=lambda c,k,p,g: FakeSession(c,k,400))
            s = self.record["sessions"][0]
            self.assertEqual(session_state(s), "tutor_failed")
            self.assertEqual(len(s["attempts"]), 1)
            self.assertFalse(retryable(s["attempts"][0]["turns"][0]))
        self.record = new_record(self.data,self.protocol,"fake-sha",{"python":"mock"})
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            self.run_day(path, factory=lambda c,k,p,g: FakeSession(c,k,429))
            self.day = "2026-12-20"
            self.run_day(path, factory=lambda c,k,p,g: FakeSession(c,k,429))
            s = self.record["sessions"][0]
            self.assertEqual(session_state(s), "tutor_failed")
            self.assertEqual(len(s["attempts"]), 2)
            self.assertIs(selected_attempt(s), s["attempts"][0])

    def test_stale_running_never_rejoins(self):
        self.record["sessions"][0]["attempts"].append({"attempt_id":"stale","status":"running",
            "started_at":self.day+"T10:00:00+00:00", "ended_at":None,
            "run_id":"old", "turns":[], "error":None})
        with TemporaryDirectory() as tmp:
            self.run_day(Path(tmp)/"trace.json")
            s = self.record["sessions"][0]
            self.assertEqual(session_state(s), "interrupted")
            self.assertEqual(len(s["attempts"]), 1)
            self.assertEqual(s["attempts"][0]["run_id"], "old")
            self.assertGreaterEqual(daily_usage(self.record,self.day)["tokens"],45000)

    def test_review_redacted_stable_and_manifest_guard(self):
        with TemporaryDirectory() as tmp:
            self.run_day(Path(tmp)/"trace.json")
        packet, key = make_review_packet(self.record, self.data)
        self.assertEqual((packet,key), make_review_packet(self.record,self.data))
        self.assertEqual(len(packet["items"]),12)
        self.assertEqual(set(key["items"]), {i["item_id"] for i in packet["items"]})
        for item in packet["items"]:
            self.assertEqual(set(item), {"item_id","problem","reference_solution","observed_initial_error",
                "turn","prior_dialogue","learner_input","reply","candidates","annotation"})
            self.assertTrue(all(set(c)=={"label","hypothesis"} for c in item["candidates"]))
            self.assertIsNone(item["annotation"])
        mutated = deepcopy(self.record)
        mutated["sessions"].reverse()
        with self.assertRaises(ValueError):
            check_record(mutated,self.data,self.protocol,"fake-sha",{"python":"mock"})
        with self.assertRaises(ValueError):
            check_record(self.record,self.data,self.protocol,"new-sha",{"python":"mock"})
        self.record["sessions"][0]["attempts"][0]["turns"][1]["run_id"]="fabricated"
        with self.assertRaises(ValueError):
            check_record(self.record,self.data,self.protocol,"fake-sha",{"python":"mock"})


if __name__ == "__main__":
    unittest.main()
