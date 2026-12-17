"""Accounting-only V2 amendment; no provider/model dependencies."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import unittest
from unittest.mock import patch

from experiments import formal
from experiments.test_dataset import load_test
from test_formal import FakeSession


class ProviderQuotaTests(unittest.TestCase):
    def setUp(self):
        self.data = load_test()
        self.protocol = formal.load_protocol(formal.V2_PROTOCOL_PATH, protocol_version=2)
        self.deps = {"python": "mock"}
        self.record = formal.new_record(self.data, self.protocol,
                                        formal.V2_FREEZE_REVISION, self.deps)
        self.day = "2026-12-17"
        self.clock = lambda: self.day + "T12:00:00+00:00"

    def run_day(self, path, other_tokens=140007, other_requests=42):
        class Session(FakeSession):
            def chat(self, learner):
                turn = super().chat(learner)
                for call in turn["model_trace"]["model_calls"]:
                    call["generations"][0]["usage_metadata"]["total_tokens"] = 3031
                return turn
        formal.run_batch(self.record, self.data, path, lambda _: None,
                         factory=lambda c,k,p,g: Session(c,k),
                         pause=lambda _: None, clock=self.clock,
                         other_tokens=other_tokens, other_requests=other_requests)

    def test_amend_preserves_completed_session_and_new_snapshot_allows_one_more(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            self.run_day(path)
            before = deepcopy(self.record)
            raw = path.read_bytes()
            self.assertEqual(formal.daily_usage(before, self.day)["tokens"], 36372)
            self.assertFalse(formal.can_start(before, self.day, 140007, 42))
            with self.assertRaises(ValueError):
                formal.amend_provider_quota(path, self.data, self.protocol, "new-sha", {"python":"other"})
            self.assertEqual(path.read_bytes(), raw)
            self.record = formal.amend_provider_quota(path, self.data, self.protocol, "new-sha", self.deps)
            self.assertEqual(self.record["sessions"], before["sessions"])
            self.assertEqual(self.record["protocol"], before["protocol"])
            self.assertEqual(self.record["experiment_id"], before["experiment_id"])
            self.assertEqual((path.parent / "trace.before_provider_quota_amendment.json").read_bytes(), raw)
            self.assertEqual(self.record["provider_quota_amendment"]["attempts_at_amendment"], 1)
            self.assertEqual(formal.amend_provider_quota(path, self.data, self.protocol, "new-sha", self.deps), self.record)
            with patch.object(formal, "now_utc", self.clock):
                other, snap = formal.reconcile_provider_quota(self.record, None, self.day, 146000, 42)
            self.assertEqual(other, 109628)
            self.assertEqual(snap["v2_reported_tokens_before"], 36372)
            self.assertTrue(formal.can_start(self.record, self.day, other, 42))
            self.run_day(path, other, 42)
            self.assertEqual(formal.daily_usage(self.record,self.day)["attempts"], 2)
            self.assertEqual(self.record["sessions"][0], before["sessions"][0])
            self.assertEqual(formal.daily_usage(self.record,self.day)["tokens"]+other, 182372)
            self.assertFalse(formal.can_start(self.record,self.day, other,42))
            with self.assertRaises(ValueError):
                formal.reconcile_provider_quota(self.record, None, self.day, 146000, 42)
            self.assertEqual(len(self.record["provider_quota_snapshots"]), 1)

    def test_reject_stale_dashboard_and_preserve_local_request_reserve(self):
        with TemporaryDirectory() as tmp:
            self.run_day(Path(tmp)/"trace.json")
        old = formal.new_record(self.data, formal.load_protocol(), "old", {})
        old["sessions"][0]["attempts"] = [{
            "status": "tutor_failed", "started_at": self.clock(), "ended_at": self.clock(),
            "turns": [{"model_trace": {"model_calls":[
                {"generations":[{"usage_metadata":{"total_tokens":90351}}]},
                *[{"generations":[]} for _ in range(3)],
            ]}}],
        }]
        self.assertEqual(formal.daily_usage(old,self.day)["tokens"],114351)
        with self.assertRaises(ValueError):
            formal.reconcile_provider_quota(self.record,old,self.day,120000,42)
        with self.assertRaises(ValueError):
            formal.reconcile_provider_quota(self.record,old,self.day,146000,0)
        self.assertNotIn("provider_quota_snapshots", self.record)
        with patch.object(formal,"now_utc",self.clock):
            other,_ = formal.reconcile_provider_quota(self.record,old,self.day,146000,42)
        self.assertEqual(other,109628)

    def test_cli_migration_and_snapshot_audited_before_run(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)/"v2"
            directory.mkdir()
            path = directory/"trace.json"
            self.run_day(path)
            before = path.read_bytes()
            with patch.object(formal, "DEFAULT_DIR", Path(tmp)/"v1"), \
                 patch.object(formal,"git_revision",return_value="new-sha"), \
                 patch.object(formal,"dependency_snapshot",return_value=self.deps), \
                 patch.object(formal,"now_utc",self.clock), \
                 patch.object(formal.subprocess,"run",return_value=SimpleNamespace(stdout="")), \
                 patch.object(formal,"run_batch") as run, patch("builtins.print"):
                args = ["formal_v2","--run-dir",str(directory)]
                with patch("sys.argv",args+["--amend-provider-quota"]):
                    self.assertEqual(formal.main(protocol_version=2),0)
                run.assert_not_called()
                with patch("sys.argv",args+["--live","--provider-tokens","146000",
                                           "--provider-utc-day", self.day,"--other-requests","42"]):
                    self.assertEqual(formal.main(protocol_version=2),0)
                self.assertEqual(run.call_args.kwargs["other_tokens"],109628)
                saved = json.loads(path.read_text())
                self.assertEqual(saved["provider_quota_snapshots"][0]["operator_reported_total_tokens"],146000)
                self.assertEqual((directory/"trace.before_provider_quota_amendment.json").read_bytes(),before)
                self.assertEqual(saved["sessions"],self.record["sessions"])

    def test_invalid_cli_snapshot_never_calls_model(self):
        for args in (
            ["--live","--provider-tokens","146000","--other-requests","42"],
            ["--live","--provider-tokens","146000","--provider-utc-day","2026-12-16","--other-requests","42"],
            ["--live","--provider-tokens","146000","--provider-utc-day",self.day,
             "--other-tokens","0","--other-requests","42"],
        ):
            with self.subTest(args=args), patch("sys.argv",["formal_v2",*args]), \
                 patch("sys.stderr"), patch.object(formal,"now_utc",self.clock), \
                 patch.object(formal,"run_batch") as run:
                with self.assertRaises(SystemExit):
                    formal.main(protocol_version=2)
                run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
