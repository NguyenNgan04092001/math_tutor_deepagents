"""Incident-specific recovery and request timeout: offline regression tests."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import runpy
import unittest
from unittest.mock import patch, Mock

from experiments import formal
from experiments.test_dataset import load_test, session_inputs
from experiments.research_session import ResearchTutorSession, ResearchTurnError
from test_formal import FakeSession, factory


class HangTimeoutTests(unittest.TestCase):
    def setUp(self):
        self.data = load_test()
        self.p = formal.load_protocol(formal.V2_PROTOCOL_PATH, protocol_version=2)
        self.deps = {"python": "mock"}
        self.record = formal.new_record(self.data, self.p, formal.V2_CONNECTION_DEFERRAL_REVISION, self.deps)
        self.day = formal.HANG_DAY
        self.clock = lambda: self.day + "T12:00:00+00:00"
        self.scenarios = {s["scenario_id"]:s for s in self.data["scenarios"]}
        for i, planned in enumerate(self.record["sessions"][:10]):
            config, learners = session_inputs(self.scenarios[planned["scenario_id"]])
            fake = FakeSession(config, planned["condition"])
            turns = [fake.chat(x) for x in learners]
            day = "2026-12-18" if i < 6 else self.day
            timestamp = day + "T10:00:00+00:00"
            planned["attempts"].append({"attempt_id":str(i), "status":"completed",
                "started_at":timestamp, "ended_at":timestamp, "run_id":fake.run_id,
                "turns":turns, "error":None})
        # The four completed sessions on incident day reported 128203 tokens.
        daily = [a for a in formal.all_attempts(self.record) if a["started_at"][:10] == self.day]
        calls = [c for a in daily for t in a["turns"] for c in t["model_trace"]["model_calls"]]
        for c in calls:
            c["generations"][0]["usage_metadata"]["total_tokens"] = 2670
        calls[0]["generations"][0]["usage_metadata"]["total_tokens"] += 128203 - 2670*len(calls)
        target = self.record["sessions"][10]
        self.assertEqual(target["session_id"], formal.HANG_SESSION_ID)
        config, learners = session_inputs(self.scenarios[target["scenario_id"]])
        fake = FakeSession(config,target["condition"],failure=429)
        with self.assertRaises(ResearchTurnError) as caught:
            fake.chat(learners[0])
        t = caught.exception.trace
        t["error"] = {"code":"interrupted","type":"KeyboardInterrupt"}
        t["model_trace"] = {"model_calls":[{"status":"error","agent_role":"orchestrator",
            "error_type":"KeyboardInterrupt","status_code":None,"duration_seconds":2386.59,"generations":[]}]}
        target["attempts"].append({"attempt_id":"hang", "status":"interrupted",
            "started_at":self.clock(), "ended_at":self.clock(), "run_id":fake.run_id,
            "turns":[t], "error":t["error"]})

    def run_batch(self, path, **kwargs):
        return formal.run_batch(self.record,self.data,path,lambda _:None,
            factory=factory,pause=lambda _:None,clock=self.clock,**kwargs)

    def test_backup_quota_and_single_fresh_retry(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"trace.json"
            formal.save_json(path,self.record)
            raw = path.read_bytes()
            old = deepcopy(self.record)
            self.assertEqual(formal.daily_usage(old,self.day)["tokens"],173203)
            self.record = formal.amend_hang_timeout(path,self.data,self.p,"new",self.deps)
            self.assertEqual(path.with_name("trace.before_hang_timeout_amendment.json").read_bytes(),raw)
            self.assertEqual(self.record["sessions"][:10],old["sessions"][:10])
            target = self.record["sessions"][10]
            original = deepcopy(target["attempts"][0])
            self.assertEqual(original["status"],"interrupted")
            self.assertEqual(original["turns"],old["sessions"][10]["attempts"][0]["turns"])
            self.assertEqual(formal.daily_usage(self.record,self.day)["tokens"],136203)
            self.assertEqual(formal.session_state(target),"retry_pending")
            self.assertEqual(formal.amend_hang_timeout(path,self.data,self.p,"new",self.deps),self.record)
            self.run_batch(path)
            self.assertEqual(len(target["attempts"]),1)
            with patch.object(formal,"now_utc",self.clock):
                other,_ = formal.reconcile_provider_quota(self.record,None,self.day,130000,0)
            self.run_batch(path,other_tokens=other,confirm_hang_snapshot=True)
            self.assertEqual(formal.session_state(target),"completed")
            self.assertEqual(target["attempts"][0],original)
            self.assertNotEqual(target["attempts"][1]["run_id"],original["run_id"])
            self.assertEqual(formal.session_state(self.record["sessions"][11]),"not_started")
            formal.check_record(self.record,self.data,self.p,"new",self.deps)

    def test_short_interrupt_or_multiple_calls_rejected(self):
        original = deepcopy(self.record)
        for modification in ("short","two_calls","wrong_role","http_error"):
            with self.subTest(modification=modification), TemporaryDirectory() as tmp:
                self.record = deepcopy(original)
                a = self.record["sessions"][10]["attempts"][0]
                calls = a["turns"][0]["model_trace"]["model_calls"]
                if modification == "short":
                    calls[0]["duration_seconds"] = 10
                elif modification == "two_calls":
                    calls.append(deepcopy(calls[0]))
                elif modification == "wrong_role":
                    calls[0]["agent_role"] = "diagnostic"
                else:
                    calls[0]["status_code"] = 429
                path = Path(tmp)/"trace.json"
                formal.save_json(path,self.record)
                raw = path.read_bytes()
                with self.assertRaises(ValueError):
                    formal.amend_hang_timeout(path,self.data,self.p,"new",self.deps)
                self.assertEqual(path.read_bytes(),raw)
                self.assertEqual(formal.attempt_usage(a,self.p),(45000,24))

    def test_timeout_forwarded_only_by_v2_formal_factory(self):
        with patch.object(ResearchTutorSession,"from_model") as make:
            formal._factory({},"correct",self.p,None)
            self.assertEqual(make.call_args.kwargs["request_timeout"],120)
            formal._factory({},"correct",formal.load_protocol(),None)
            self.assertNotIn("request_timeout",make.call_args.kwargs)
        config,_ = session_inputs(self.scenarios[self.record["sessions"][10]["scenario_id"]])
        get_model = Mock(return_value=object())
        with patch.dict("sys.modules",{
            "deepagents":SimpleNamespace(create_deep_agent=Mock(return_value=object())),
            "tutor":SimpleNamespace(_get_model=get_model,ORCHESTRATOR_PROMPT="Tutor"),
            "subagents":SimpleNamespace(ALL_SUBAGENTS=[]),
        }):
            ResearchTutorSession.from_model(scenario=config,condition="correct",
                provider="groq",request_timeout=120)
        self.assertEqual(get_model.call_args.kwargs["request_timeout"],120)

    def test_groq_client_timeout_and_no_sdk_retries(self):
        chat = Mock()
        with patch.dict("sys.modules", {
            "dotenv": SimpleNamespace(load_dotenv=Mock()),
            "langchain_openai": SimpleNamespace(ChatOpenAI=Mock()),
            "langchain_groq": SimpleNamespace(ChatGroq=chat),
            "deepagents": SimpleNamespace(create_deep_agent=Mock()),
            "subagents": SimpleNamespace(ALL_SUBAGENTS=[]),
            "evaluation": SimpleNamespace(SessionLogger=Mock(), ContextMonitor=Mock(),
                EvaluationProbe=Mock(), new_session_id=Mock()),
        }), patch.dict("os.environ", {"GROQ_API_KEY":"mock-not-real"}):
            build = runpy.run_path(str(Path(__file__).resolve().parents[1]/"tutor.py"))["_get_model"]
            build("openai/gpt-oss-120b",provider="groq",max_tokens=2048,request_timeout=120)
            self.assertEqual(chat.call_args.kwargs["timeout"],120)
            self.assertEqual(chat.call_args.kwargs["max_retries"],0)
            self.assertEqual(chat.call_args.kwargs["max_tokens"],2048)
            self.assertEqual(chat.call_args.kwargs["temperature"],0.3)
            build(provider="groq")
            self.assertNotIn("timeout",chat.call_args.kwargs)

    def test_next_day_retry_without_snapshot(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"trace.json"
            formal.save_json(path,self.record)
            self.record = formal.amend_hang_timeout(path,self.data,self.p,"new",self.deps)
            self.day = "2026-12-20"
            self.run_batch(path,other_tokens=150000)
            self.assertEqual(formal.session_state(self.record["sessions"][10]),"completed")
            self.assertEqual(formal.session_state(self.record["sessions"][11]),"not_started")

if __name__ == "__main__":
    unittest.main()
