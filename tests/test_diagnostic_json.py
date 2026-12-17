"""Offline checks for the exact middleware tested on DEV-P02 and V2 isolation."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import unittest
from unittest.mock import Mock, patch

from experiments.diagnostic_json import (
    LEGACY_MODE, JSON_MODE, diagnostic_json_only, configure_subagents,
)
from experiments import formal, pilot
from experiments.test_dataset import load_test
from experiments.research_session import ResearchTutorSession


class DiagnosticJsonTests(unittest.TestCase):
    def test_request_overrides_only_tools_and_json_mode(self):
        request = Mock()
        request.model_settings = {"max_tokens": 2048, "existing": True}
        result = object()
        handler = Mock(return_value=result)
        with patch("builtins.print"):
            self.assertIs(diagnostic_json_only(request, handler), result)
        request.override.assert_called_once_with(
            tools=[], tool_choice=None, model_settings={
                "max_tokens": 2048, "existing": True,
                "response_format": {"type": "json_object"},
            })
        handler.assert_called_once_with(request.override.return_value)
        self.assertEqual(request.model_settings, {"max_tokens": 2048, "existing": True})

    def test_only_diagnostic_gets_middleware_without_mutation(self):
        specs = [{"name": "diagnostic", "system_prompt": "JSON", "middleware": ["old"]},
                 {"name": "solver", "system_prompt": "text"},
                 {"name": "generator", "system_prompt": "text"},
                 {"name": "evaluator", "system_prompt": "JSON"}]
        old = deepcopy(specs)
        wrap = Mock(return_value="json middleware")
        with patch.dict("sys.modules", {
            "langchain.agents.middleware": SimpleNamespace(wrap_model_call=wrap)
        }):
            fixed = configure_subagents(specs, JSON_MODE, "groq")
        wrap.assert_called_once_with(diagnostic_json_only)
        self.assertEqual(fixed[0]["middleware"], ["old", "json middleware"])
        self.assertEqual(fixed[1:], specs[1:])
        self.assertEqual(specs, old)
        self.assertIs(configure_subagents(specs, LEGACY_MODE, "groq"), specs)
        for provider, mode in [("openrouter", JSON_MODE), ("groq", "invalid")]:
            with self.assertRaises(ValueError):
                configure_subagents(specs, mode, provider)

    def test_real_factory_wires_only_diagnostic_middleware(self):
        scenario = {"scenario_id": "DEV-X", "topic": "math", "diagnoses": {
            "correct": {"group": "procedure", "label": "a", "hypothesis": "A"},
            "wrong_same": {"group": "procedure", "label": "b", "hypothesis": "B"},
            "wrong_cross": {"group": "concept", "label": "c", "hypothesis": "C"},
        }}
        specs = [{"name": "diagnostic", "system_prompt": "JSON"}, {"name": "solver"}]
        model = object()
        build = Mock(return_value=object())
        wrap = Mock(return_value="middleware")
        with patch.dict("sys.modules", {
            "deepagents": SimpleNamespace(create_deep_agent=build),
            "tutor": SimpleNamespace(_get_model=Mock(return_value=model),
                                     ORCHESTRATOR_PROMPT="Tutor"),
            "subagents": SimpleNamespace(ALL_SUBAGENTS=specs),
            "langchain.agents.middleware": SimpleNamespace(wrap_model_call=wrap),
        }):
            ResearchTutorSession.from_model(
                scenario=scenario, condition="correct", provider="groq",
                enable_memory_updates=True, diagnostic_mode=JSON_MODE,
            )
        kwargs = build.call_args.kwargs
        self.assertIs(kwargs["model"], model)
        self.assertEqual(kwargs["subagents"][0]["middleware"], ["middleware"])
        self.assertNotIn("middleware", specs[0])
        self.assertEqual(kwargs["subagents"][1], specs[1])

    def test_formal_and_pilot_forward_explicit_mode(self):
        old = formal.load_protocol()
        new = formal.load_protocol(formal.V2_PROTOCOL_PATH, protocol_version=2)
        with patch.object(ResearchTutorSession, "from_model") as factory:
            formal._factory({}, "correct", old, None)
            self.assertEqual(factory.call_args.kwargs["diagnostic_mode"], LEGACY_MODE)
            formal._factory({}, "correct", new, None)
            self.assertEqual(factory.call_args.kwargs["diagnostic_mode"], JSON_MODE)
            args = SimpleNamespace(provider="groq", model="model", max_tokens=2048,
                                   min_call_interval=65, diagnostic_mode=JSON_MODE)
            pilot._factory({}, "correct", args, None)
            self.assertEqual(factory.call_args.kwargs["diagnostic_mode"], JSON_MODE)

    def test_v2_protocol_only_changes_diagnostic_mode_and_version(self):
        v1 = formal.load_protocol()
        v2 = formal.load_protocol(formal.V2_PROTOCOL_PATH, protocol_version=2)
        self.assertEqual(v2, {**v1, "schema_version": 2, "diagnostic_mode": JSON_MODE})
        data = load_test()
        old = formal.new_record(data, v1, "old", {})
        new = formal.new_record(data, v2, "new", {})
        self.assertEqual(old["sessions"], new["sessions"])
        self.assertNotEqual(old["experiment_id"], new["experiment_id"])
        self.assertNotEqual(old["purpose"], new["purpose"])
        with self.assertRaises(ValueError):
            formal.check_record(old, data, v2, "new", {})
        with self.assertRaises(ValueError):
            formal.load_protocol(formal.V2_PROTOCOL_PATH)
        with self.assertRaises(ValueError):
            formal.load_protocol(formal.PROTOCOL_PATH, protocol_version=2)

    def test_v2_requires_external_usage_and_refuses_v1_directory(self):
        for argv in (
            ["formal_v2", "--live"],
            ["formal_v2", "--amend-quota"],
            ["formal_v2", "--run-dir", str(formal.DEFAULT_DIR), "--live",
             "--other-tokens", "0", "--other-requests", "0"],
        ):
            with self.subTest(argv=argv), patch("sys.argv", argv), patch("sys.stderr"), \
                    patch.object(ResearchTutorSession, "from_model") as factory:
                with self.assertRaises(SystemExit):
                    formal.main(protocol_version=2)
                factory.assert_not_called()

    def test_v2_refuses_to_ignore_recorded_v1_usage(self):
        data = load_test()
        v1 = formal.load_protocol()
        record = formal.new_record(data, v1, "old", {})
        day = "2026-12-17"
        record["sessions"][0]["attempts"].append({
            "status": "interrupted", "started_at": day + "T10:00:00+00:00",
            "ended_at": day + "T10:00:01+00:00", "turns": [], "run_id": "old",
        })
        with TemporaryDirectory() as tmp:
            directory = Path(tmp) / "v1"
            directory.mkdir()
            path = directory / "trace.json"
            path.write_text(json.dumps(record))
            raw = path.read_bytes()
            with patch.object(formal, "DEFAULT_DIR", directory), \
                 patch.object(formal, "now_utc", return_value=day+"T11:00:00+00:00"), \
                 patch("sys.argv", ["formal_v2", "--live", "--other-tokens", "0",
                                   "--other-requests", "0"]), patch("sys.stderr"), \
                 patch.object(ResearchTutorSession, "from_model") as factory:
                with self.assertRaises(SystemExit):
                    formal.main(protocol_version=2)
                factory.assert_not_called()
            self.assertEqual(path.read_bytes(), raw)

    def test_v2_live_creates_fresh_manifest_and_resumes_same_id(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp) / "v2"
            with patch.object(formal, "DEFAULT_DIR", Path(tmp) / "untouched_v1"), \
                 patch.object(formal, "git_revision", return_value="v2-sha"), \
                 patch.object(formal, "dependency_snapshot", return_value={}), \
                 patch.object(formal.subprocess, "run", return_value=SimpleNamespace(stdout="")), \
                 patch.object(formal, "run_batch") as run, patch("builtins.print"), \
                 patch("sys.argv", ["formal_v2", "--run-dir", str(directory), "--live",
                                   "--other-tokens", "0", "--other-requests", "0"]):
                self.assertEqual(formal.main(protocol_version=2), 0)
                data = json.loads((directory / "trace.json").read_text())
                self.assertEqual(data["protocol"]["diagnostic_mode"], JSON_MODE)
                self.assertEqual(data["purpose"], "formal_conference_exploratory_v2")
                self.assertEqual(len(data["sessions"]), 24)
                self.assertTrue(all(not s["attempts"] for s in data["sessions"]))
                self.assertEqual(formal.main(protocol_version=2), 0)
                again = json.loads((directory / "trace.json").read_text())
                self.assertEqual(again["experiment_id"], data["experiment_id"])
                self.assertEqual(run.call_count, 2)
                self.assertFalse((Path(tmp) / "untouched_v1").exists())

    def test_dry_run_and_closed_v1_do_not_call_model(self):
        with patch("sys.argv", ["formal_v2"]), patch("builtins.print"), \
             patch.object(ResearchTutorSession, "from_model") as factory:
            self.assertEqual(formal.main(protocol_version=2), 0)
            factory.assert_not_called()
        with patch("sys.argv", ["formal", "--live"]), patch("sys.stderr"), \
             patch.object(ResearchTutorSession, "from_model") as factory:
            with self.assertRaises(SystemExit):
                formal.main()
            factory.assert_not_called()


if __name__ == "__main__":
    unittest.main()
