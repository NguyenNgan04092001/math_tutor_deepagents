"""Network-only scheduling amendment, tested entirely offline."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from experiments import formal
from experiments.research_session import ResearchTurnError
from experiments.test_dataset import load_test
from test_formal import FakeSession, factory


class NetworkSession(FakeSession):
    def __init__(self, config, condition):
        super().__init__(config, condition, failure=429)

    def chat(self, learner):
        try:
            return super().chat(learner)
        except ResearchTurnError as exc:
            call = exc.trace["model_trace"]["model_calls"][-1]
            call.update(status_code=None, error_type="APIConnectionError")
            raise


class ConnectionDeferralTests(unittest.TestCase):
    def setUp(self):
        self.data = load_test()
        self.protocol = formal.load_protocol(formal.V2_PROTOCOL_PATH, protocol_version=2)
        self.deps = {"python": "mock"}
        self.record = formal.new_record(self.data, self.protocol,
                                        formal.V2_PROVIDER_QUOTA_REVISION, self.deps)
        self.day = "2026-12-18"
        self.clock = lambda: self.day + "T12:00:00+00:00"

    def run_day(self, path, make=factory, **kwargs):
        formal.run_batch(self.record, self.data, path, lambda _: None,
                         factory=make, pause=lambda _: None, clock=self.clock,
                         other_tokens=kwargs.pop("other_tokens", 100000), **kwargs)

    def test_deferral_preserves_failed_attempt_and_next_day_retry_order(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            self.run_day(path, lambda c,k,p,g: NetworkSession(c,k))
            first, second = self.record["sessions"][:2]
            self.assertEqual(formal.session_state(first), "retry_pending")
            original = deepcopy(first["attempts"][0])
            self.run_day(path)
            self.assertEqual(formal.session_state(second), "not_started")
            self.run_day(path, defer_connection_retries=True)
            self.assertEqual(formal.session_state(second), "completed")
            self.assertEqual(first["attempts"], [original])
            self.assertEqual(self.record["connection_retry_deferrals"][0]["attempt_id"], original["attempt_id"])
            self.run_day(path, defer_connection_retries=True)
            self.assertEqual(len(self.record["connection_retry_deferrals"]), 1)
            self.record = json.loads(path.read_text())
            self.day = "2026-12-19"
            self.run_day(path, other_tokens=150000)
            first, second = self.record["sessions"][:2]
            self.assertEqual(formal.session_state(first), "completed")
            self.assertEqual(first["attempts"][0], original)
            self.assertNotEqual(first["attempts"][1]["run_id"], original["run_id"])
            self.assertEqual(len(second["attempts"]), 1)
            formal.check_record(self.record, self.data, self.protocol,
                                formal.V2_PROVIDER_QUOTA_REVISION, self.deps)

    def test_http_errors_never_deferred(self):
        for code in (429, 503):
            with self.subTest(code=code), TemporaryDirectory() as tmp:
                self.setUp()
                path = Path(tmp) / "trace.json"
                self.run_day(path, lambda c,k,p,g: FakeSession(c,k,failure=code))
                self.run_day(path, defer_connection_retries=True)
                self.assertEqual(formal.session_state(self.record["sessions"][0]), "retry_pending")
                self.assertEqual(formal.session_state(self.record["sessions"][1]), "not_started")
                self.assertNotIn("connection_retry_deferrals", self.record)

    def test_amendment_preserves_protocol_and_original_trace(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.json"
            self.record["provider_quota_amendment"] = {"prior": True}
            self.run_day(path, lambda c,k,p,g: NetworkSession(c,k))
            before = deepcopy(self.record)
            raw = path.read_bytes()
            with self.assertRaises(ValueError):
                formal.amend_connection_deferral(path, self.data, self.protocol, "new", {"python":"wrong"})
            self.assertEqual(path.read_bytes(), raw)
            amended = formal.amend_connection_deferral(path, self.data, self.protocol, "new", self.deps)
            self.assertEqual(amended["sessions"], before["sessions"])
            self.assertEqual(amended["protocol"], before["protocol"])
            self.assertEqual(amended["experiment_id"], before["experiment_id"])
            self.assertEqual(amended["provider_quota_amendment"], before["provider_quota_amendment"])
            audit = amended["connection_deferral_amendment"]
            self.assertEqual(audit["original_trace_sha256"], sha256(raw).hexdigest())
            self.assertEqual(path.with_name(audit["original_trace_backup"]).read_bytes(), raw)
            self.assertEqual(formal.amend_connection_deferral(path,self.data,self.protocol,"new",self.deps), amended)

    def test_cli_rejects_non_live_and_v1(self):
        for version, args in ((2, ["--defer-connection-retries"]),
                              (1, ["--live", "--defer-connection-retries"]),
                              (1, ["--amend-connection-deferral"])):
            with self.subTest(version=version, args=args), patch("sys.argv", ["formal", *args]), patch("sys.stderr"):
                with self.assertRaises(SystemExit):
                    formal.main(protocol_version=version)


if __name__ == "__main__":
    unittest.main()
