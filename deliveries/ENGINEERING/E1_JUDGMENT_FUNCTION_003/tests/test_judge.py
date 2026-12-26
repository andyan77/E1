"""Transport controls only. Synthetic process events are not model-call evidence."""
import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

MODULE = Path(__file__).resolve().parents[1] / "judge.py"
spec = importlib.util.spec_from_file_location("e1_judge", MODULE)
judge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(judge)


class TransportControls(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        hidden = patch.dict(os.environ, {"E1_PRIVATE_TREE": str(self.root),
                                       "E1_SESSION_STORE": str((Path.home() / ".codex/sessions").resolve())})
        hidden.start()
        self.addCleanup(hidden.stop)
        (self.root / "work.md").write_text("One actual text work.\n", encoding="utf-8")
        (self.root / "resource.md").write_text("A research resource with conditions.\n", encoding="utf-8")
        from PIL import Image
        Image.new("RGB", (2, 2)).save(self.root / "view.png")
        self.request = {"schema": "E1_J_INPUT_1", "semantic_version": "0.2.0",
                        "family_id": "synthetic-transport", "x": "Read the supplied work.",
                        "c": {"task": "Compare the supplied relationships."},
                        "materials": [{"id": "work", "path": "work.md"},
                                      {"id": "view", "path": "view.png"}],
                        "resources": [{"id": "r", "path": "resource.md", "version": "fixture"}]}
        self.source = self.root / "request.json"
        self.save()

    def tearDown(self):
        self.temp.cleanup()

    def save(self):
        judge.write_json(self.source, self.request)

    def prepare(self, arm="D", name=None):
        path = self.root / (name or arm)
        return path, judge.prepare(self.source, path, arm)

    def test_factorial_supplies_identical_objects_and_frozen_knowledge(self):
        prepared = {arm: self.prepare(arm)[1] for arm in ("A", "B", "C", "D", "DEV01")}
        for field in ("materials", "context_sha256", "role_sha256"):
            self.assertTrue(all(row[field] == prepared["A"][field] for row in prepared.values()))
        self.assertEqual(prepared["B"]["resources"], prepared["D"]["resources"])
        self.assertEqual(prepared["C"]["kernel"], prepared["D"]["kernel"])
        self.assertNotEqual(prepared["C"]["kernel"], prepared["DEV01"]["kernel"])
        for arm in ("A", "C", "DEV01"):
            self.assertEqual(prepared[arm]["resources"], [])
            self.assertFalse((self.root / arm / "input" / "resources").exists())
        for arm in ("A", "B"):
            self.assertIsNone(prepared[arm]["kernel"])
        for arm, row in prepared.items():
            self.assertEqual(row["execution"], "NOT_RUN")
            prompt = (self.root / arm / "input" / "prompt.txt").read_text()
            self.assertNotIn('"arm"', prompt)

    def test_changed_transport_rejected_before_native_call(self):
        path, meta = self.prepare()
        meta["materials"][1]["transport"] = "inline_text"
        judge.write_json(path / "prepared.json", meta)
        with self.assertRaisesRegex(ValueError, "transport mismatch"):
            judge.run(path)
        self.assertFalse((path / "started.json").exists())
        meta["materials"][1]["transport"] = "native_image"
        meta["arm"] = "C"
        judge.write_json(path / "prepared.json", meta)
        with self.assertRaisesRegex(ValueError, "metadata mismatch"):
            judge.verify_prepared(path)

    def test_real_material_bytes_are_copied_and_rechecked(self):
        path, result = self.prepare()
        self.assertEqual((path / "input/materials/001.png").read_bytes(), (self.root / "view.png").read_bytes())
        judge.verify_prepared(path)
        (path / "input/materials/001.png").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "mismatch"):
            judge.verify_prepared(path)

    def test_webp_is_sent_as_a_picture(self):
        from PIL import Image
        Image.new("RGB", (2, 2)).save(self.root / "view.webp")
        self.request["materials"][1]["path"] = "view.webp"
        self.save()
        _, bindings = self.prepare("A")
        self.assertEqual(bindings["materials"][1]["media_type"], "image/webp")

    def test_rejects_expected_hash_mismatch_before_writing(self):
        self.request["materials"][0]["sha256"] = "0" * 64
        self.save()
        with self.assertRaisesRegex(ValueError, "sha256 mismatch"):
            self.prepare()
        self.assertFalse((self.root / "D").exists())

    def test_missing_material_is_not_presented_as_observed(self):
        (self.root / "work.md").unlink()
        with self.assertRaisesRegex(ValueError, "unavailable"):
            self.prepare()

    def test_rejects_unpinned_extra_inputs(self):
        path, _ = self.prepare()
        (path / "input/answer.txt").write_text("Not an approved input")
        with self.assertRaisesRegex(ValueError, "unexpected files"):
            judge.verify_prepared(path)

    def test_rejects_reusing_output_directory(self):
        self.prepare()
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.prepare()

    def test_no_silent_empty_knowledge_arm(self):
        self.request["resources"] = []
        self.save()
        with self.assertRaisesRegex(ValueError, "explicit frozen resource"):
            self.prepare("B")

    def test_unknown_schema_and_duplicate_ids_rejected(self):
        self.request["schema"] = "future"
        self.save()
        with self.assertRaisesRegex(ValueError, "schema"):
            self.prepare()
        self.request["schema"] = "E1_J_INPUT_1"
        self.request["materials"][1]["id"] = "work"
        self.save()
        with self.assertRaisesRegex(ValueError, "unique"):
            self.prepare()

    def test_unseen_audio_not_converted_to_text_evidence(self):
        self.request["materials"][0]["media_type"] = "audio/wav"
        self.save()
        with self.assertRaisesRegex(ValueError, "supported native image"):
            self.prepare()

    def test_model_self_report_does_not_establish_identity(self):
        data = json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "I am gpt-6.2-sol", "model": "gpt-6.2-sol"}})
        info, answer = judge.observe(data, "")
        self.assertEqual(info["observed_models"], [])
        self.assertIn("gpt-6.2-sol", answer)

    def test_synthetic_event_parse_keeps_usage_and_technical_errors(self):
        events = [{"type": "thread.started", "thread_id": "SYNTHETIC", "model": "synthetic"},
                  {"type": "turn.completed", "usage": {"input_tokens": 12}},
                  {"type": "turn.failed", "error": {"message": "test failure"}}]
        info, _ = judge.observe("\n".join(json.dumps(e) for e in events), "")
        self.assertEqual(info["observed_models"], ["synthetic"])
        self.assertEqual(info["usage"], [{"input_tokens": 12}])
        self.assertEqual(len(info["event_errors"]), 1)

    def test_opt_in_retention_does_not_certify_identity(self):
        path, _ = self.prepare()
        with patch.object(judge.shutil, "which", return_value=None):
            result = judge.run(path, retain_session=True)
        self.assertNotIn("--ephemeral", result["command"])
        self.assertIn("read-only", result["command"])
        self.assertEqual(result["model_identity_result"], "NOT_VERIFIED")

    def test_no_executable_preserves_failed_attempt_and_blocks_overwrite(self):
        path, _ = self.prepare()
        with patch.object(judge.shutil, "which", return_value=None):
            result = judge.run(path)
        self.assertEqual(result["transport_result"], "FAIL")
        self.assertEqual(result["model_identity_result"], "NOT_VERIFIED")
        self.assertTrue((path / "run.json").is_file())
        with self.assertRaises(FileExistsError):
            judge.run(path)

    def test_synthetic_timeout_preserves_partial_events(self):
        path, _ = self.prepare()
        process = Mock()
        process.pid = 123456
        process.communicate.side_effect = [subprocess.TimeoutExpired("synthetic", 1), (b"partial", b"synthetic timeout")]
        with patch.object(judge.shutil, "which", return_value=str(MODULE)), \
             patch.object(judge.subprocess, "Popen", return_value=process), \
             patch.object(judge.os, "killpg", create=True):
            result = judge.run(path, timeout=1)
        self.assertEqual(result["error"], "TIMEOUT")
        self.assertEqual(result["transport_result"], "FAIL")
        self.assertEqual((path / "events.jsonl").read_bytes(), b"partial")
        self.assertEqual(result["professional_quality"], "NOT_VERIFIED")
        self.assertIsNone(result["cost"]["total_usd"])

    def test_recovered_reconnect_is_valid_but_other_errors_still_fail(self):
        lines = lambda message: "\n".join(json.dumps(e) for e in [
            {"type": "thread.started", "thread_id": "t"}, {"type": "turn.started"},
            {"type": "error", "message": message},
            {"type": "item.completed", "item": {"type": "agent_message", "text": "answer"}},
            {"type": "turn.completed", "usage": {}}]).encode()
        for message, expected in (("Reconnecting... 1/5 (last status: 429 Too Many Requests)", "PASS"),
                                  ("stream closed", "FAIL")):
            self.prepare("A", expected)
            process = Mock(returncode=0); process.communicate.return_value = (lines(message), b"")
            with patch.object(judge.shutil, "which", return_value=str(MODULE)), patch.object(judge.subprocess, "Popen", return_value=process):
                receipt = judge.run(self.root / expected)
            self.assertEqual(receipt["transport_result"], expected)
            self.assertEqual(len(receipt["observed"]["event_errors"]), 1)

    def test_synthetic_partial_stream_cannot_pass(self):
        path, _ = self.prepare()
        event = {"type": "item.completed", "item": {"type": "agent_message", "text": "SYNTHETIC partial answer"}}
        process = Mock(returncode=0)
        process.communicate.return_value = (json.dumps(event).encode(), b"")
        with patch.object(judge.shutil, "which", return_value=str(MODULE)), \
             patch.object(judge.subprocess, "Popen", return_value=process):
            result = judge.run(path)
        self.assertEqual(result["transport_result"], "FAIL")
        self.assertEqual(result["observed"]["completed_turns"], 0)

    def test_broken_image_before_call(self):
        p = self.root / "view.png"
        good = p.read_bytes()
        for i, bad in enumerate([b"bad PNG", good[:40]]):
            p.write_bytes(bad)
            with self.assertRaises((OSError, ValueError, SyntaxError)):
                self.prepare(name="invalid" + str(i))
        p.unlink()
        with self.assertRaises((OSError, ValueError)):
            self.prepare(name="missing")

    def test_kernel_is_the_instructions_and_every_given_fact_reaches_the_prompt(self):
        self.request.update(c="第一行\n“第二行”")
        self.request["materials"][1].update(stage="PROTOTYPE", viewing_conditions="缩小一半")
        self.save()
        kernel = self.root / "k.md"
        kernel.write_text("内核原文", encoding="utf-8")
        for arm, expected in (("A", judge.ROLE + "\n"), ("D", judge.ROLE + "\n\n内核原文\n")):
            with self.subTest(arm=arm):
                path = self.root / arm
                bindings = judge.prepare(self.source, path, arm, kernel if arm == "D" else None)
                prompt = (path / "input/prompt.txt").read_text(encoding="utf-8")
                self.assertEqual((path / "input/instructions.md").read_text(encoding="utf-8"), expected)
                for given in ("第一行\n“第二行”", "Read the supplied work.", "One actual text work.",
                              "附图 001.png 是「view」（阶段：PROTOTYPE；观看条件：缩小一半）"):
                    self.assertIn(given, prompt)
                self.assertNotIn("内核原文", prompt)
                self.assertEqual("A research resource" in prompt, arm == "D")
                command = judge.professional_command("codex", path / "input", bindings["materials"], "m", "high", True)
                self.assertIn('model_instructions_file="/tmp/task/instructions.md"', command)
                self.assertTrue(set(judge.CLEAN) <= set(command))
        (self.root / "D/input/instructions.md").write_text("改过", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "input mismatch"):
            judge.verify_prepared(self.root / "D")

    def test_synthetic_native_argument_binding_and_identity_limit(self):
        path, _ = self.prepare()
        events = [{"type": "thread.started", "thread_id": "SYNTHETIC"},
                  {"type": "turn.started"},
                  {"type": "item.completed", "item": {"type": "agent_message", "text": "SYNTHETIC progress"}},
                  {"type": "item.completed", "item": {"type": "agent_message", "text": "SYNTHETIC final answer"}},
                  {"type": "turn.completed", "usage": {"input_tokens": 7}}]
        process = Mock(returncode=0)
        process.communicate.return_value = ("\n".join(json.dumps(v) for v in events).encode(), b"")
        with patch.object(judge.shutil, "which", return_value=str(MODULE)), \
             patch.object(judge.subprocess, "Popen", return_value=process) as native:
            result = judge.run(path, model="requested-fixture", effort="medium")
        self.assertEqual(result["transport_scope"], "CLI_RESPONSE_ONLY")
        self.assertEqual(result["native_material_receipt"], "NOT_VERIFIED")
        command = native.call_args.args[0]
        self.assertIn("--ephemeral", command)
        self.assertEqual(command[command.index("--image") + 1], "/tmp/task/001.png")
        self.assertEqual(command[-2:], ["--", "-"])
        self.assertIn(["--ro-bind", str(path / "input/materials/001.png"), "/tmp/task/001.png"],
                      [command[i:i+3] for i in range(len(command))])
        self.assertIn('model_reasoning_effort="medium"', command)
        self.assertEqual((path / "answer.md").read_text(), "SYNTHETIC final answer")
        self.assertEqual(result["transport_result"], "PASS")
        self.assertEqual(result["model_identity_result"], "NOT_VERIFIED")
        self.assertEqual(result["independent_acceptance"], "NOT_VERIFIED")

    def test_cli_configuration_header_is_not_native_identity(self):
        path, _ = self.prepare()
        events = [{"type": "turn.started"},
                  {"type": "item.completed", "item": {"type": "agent_message", "text": "SYNTHETIC final"}},
                  {"type": "turn.completed"}]
        process = Mock(returncode=0)
        process.communicate.return_value = ("\n".join(json.dumps(v) for v in events).encode(), b"model: configured-only\n")
        with patch.object(judge.shutil, "which", return_value=str(MODULE)), \
             patch.object(judge.subprocess, "Popen", return_value=process):
            result = judge.run(path, model="configured-only")
        self.assertEqual(result["observed"]["cli_model_headers"], ["configured-only"])
        self.assertEqual(result["observed"]["observed_models"], [])
        self.assertEqual(result["observed"]["native_metadata"], [])
        self.assertEqual(result["model_identity_result"], "NOT_VERIFIED")

    def test_startup_model_metadata_never_proves_response_identity(self):
        for answer_present in (False, True):
            with self.subTest(answer_present=answer_present):
                path, _ = self.prepare(name="identity-" + str(answer_present))
                events = [{"type": "thread.started", "thread_id": "SYNTHETIC", "model": "requested-fixture"},
                          {"type": "turn.started"}]
                if answer_present:
                    events += [{"type": "item.completed", "item": {"type": "agent_message", "text": "SYNTHETIC final"}},
                               {"type": "turn.completed"}]
                process = Mock(returncode=0)
                process.communicate.return_value = ("\n".join(json.dumps(v) for v in events).encode(), b"")
                with patch.object(judge.shutil, "which", return_value=str(MODULE)), \
                     patch.object(judge.subprocess, "Popen", return_value=process):
                    result = judge.run(path, model="requested-fixture")
                self.assertEqual(result["model_identity_result"], "NOT_VERIFIED")
                self.assertEqual(result["observed"]["observed_models"], ["requested-fixture"])

    def test_completed_earlier_turn_does_not_qualify_partial_last_turn(self):
        path, _ = self.prepare()
        events = [{"type": "turn.started"},
                  {"type": "item.completed", "item": {"type": "agent_message", "text": "SYNTHETIC first final"}},
                  {"type": "turn.completed"},
                  {"type": "turn.started"},
                  {"type": "item.completed", "item": {"type": "agent_message", "text": "SYNTHETIC second partial"}}]
        process = Mock(returncode=0)
        process.communicate.return_value = ("\n".join(json.dumps(v) for v in events).encode(), b"")
        with patch.object(judge.shutil, "which", return_value=str(MODULE)), \
             patch.object(judge.subprocess, "Popen", return_value=process):
            result = judge.run(path)
        self.assertEqual(result["transport_result"], "FAIL")
        self.assertFalse((path / "answer.md").exists())
        self.assertEqual((path / "partial-answer.md").read_text(), "SYNTHETIC second partial")
        self.assertEqual(result["observed"]["last_turn"], {"index": 2, "completed": False, "answer_present": True})

    def test_last_turn_must_have_its_own_answer_and_completion(self):
        prior = [{"type": "turn.started"},
                 {"type": "item.completed", "item": {"type": "agent_message", "text": "SYNTHETIC first final"}},
                 {"type": "turn.completed"}]
        variants = [([{"type": "turn.started"}, {"type": "turn.completed"}], "", False),
                    ([{"type": "item.completed", "item": {"type": "agent_message", "text": "SYNTHETIC unbound"}},
                      {"type": "turn.completed"}], "SYNTHETIC unbound", False),
                    ([{"type": "turn.started"},
                      {"type": "item.completed", "item": {"type": "agent_message", "text": "SYNTHETIC second final"}},
                      {"type": "turn.completed"}], "SYNTHETIC second final", True)]
        for later, expected_answer, completed in variants:
            with self.subTest(completed=completed, expected_answer=expected_answer):
                result, answer = judge.observe("\n".join(json.dumps(v) for v in prior + later), "")
                self.assertEqual(answer, expected_answer)
                self.assertEqual(result["last_turn"]["completed"], completed)

    def test_keyboard_interrupt_stops_process_and_keeps_partial_receipt(self):
        path, _ = self.prepare()
        process = Mock(returncode=-9, pid=123456)
        process.communicate.side_effect = [KeyboardInterrupt(), (b"partial interruption", b"interrupted fixture")]
        with patch.object(judge.shutil, "which", return_value=str(MODULE)), \
             patch.object(judge.subprocess, "Popen", return_value=process), \
             patch.object(judge.os, "killpg", create=True) as stop:
            try:
                result = judge.run(path)
            except KeyboardInterrupt:
                self.fail("KeyboardInterrupt escaped without a failed run receipt")
        self.assertEqual(result["error"], "INTERRUPTED")
        self.assertEqual(result["transport_result"], "FAIL")
        self.assertTrue((path / "run.json").is_file())
        self.assertEqual((path / "events.jsonl").read_bytes(), b"partial interruption")
        if judge.os.name == "posix":
            stop.assert_called_once_with(process.pid, judge.signal.SIGKILL)
        else:
            process.kill.assert_called_once()

    def test_executable_hash_failure_cannot_discard_completed_run(self):
        path, _ = self.prepare()
        executable = self.root / "synthetic-executable"
        executable.write_text("SYNTHETIC executable fixture")
        events = [{"type": "turn.started"},
                  {"type": "item.completed", "item": {"type": "agent_message", "text": "SYNTHETIC final"}},
                  {"type": "turn.completed"}]
        process = Mock(returncode=0)
        process.communicate.return_value = ("\n".join(json.dumps(v) for v in events).encode(), b"")
        original_read = Path.read_bytes

        def read_except_executable(file):
            if file == executable:
                raise PermissionError("synthetic executable digest is unavailable")
            return original_read(file)

        with patch.object(judge.shutil, "which", return_value=str(executable)), \
             patch.object(judge.subprocess, "Popen", return_value=process), \
             patch.object(judge.Path, "read_bytes", autospec=True, side_effect=read_except_executable):
            result = judge.run(path)
        self.assertEqual(result["transport_result"], "PASS")
        self.assertIsNone(result["executable_sha256"])
        self.assertIn("unavailable", result["executable_sha256_error"])
        self.assertTrue((path / "run.json").is_file())


if __name__ == "__main__":
    unittest.main()
