"""The complete function with scripted model replies and a scripted KE. No model call, no professional evidence."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

MODULE = Path(__file__).resolve().parents[1] / "judge.py"
spec = importlib.util.spec_from_file_location("e1_function", MODULE)
judge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(judge)

GAP = {"question": "拆开还是并排", "where": "右下", "would_change": "改法", "ids": ["AA-1", "ZZ-9"], "search": "并排与先后"}
FOUND = {"finding": "两处相顶", "where": "右下", "basis": ["AA-1→BB-2"], "condition": "同一眼看见", "effect": "因果诊断",
         "changes": "不拆", "reach": "修法"}
CATALOG = "# KE\n用法：略\n## 基础原子\n- AA-1 甲题\n- BB-2 乙题\n- CC-3 丙题\n"


def reply(**fields):
    return "说明 " + json.dumps(fields, ensure_ascii=False)


class CompleteFunction(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "request.json"
        judge.write_json(self.source, {"schema": "E1_J_INPUT_1", "x": "一件文字作品", "c": "评价它", "materials": []})
        self.asked, self.calls = [], []

    def ke(self, home, command, *args):
        self.calls.append((command, args))
        if command == "catalog":
            return CATALOG
        if command == "activate":
            return json.dumps({"plan": {"seeds": ["CC-3"]}})
        if command == "relations":
            return json.dumps({"relations": [{"from": "AA-1", "to": "BB-2", "meaning": "相顶", "locator": "x"},
                                             {"from": "AA-1", "to": "CC-3", "meaning": "补充", "locator": "y"}]})
        ids = json.loads(Path(args[1]).read_text())["seeds"]
        import zipfile
        with zipfile.ZipFile(args[-1], "w") as package:
            package.writestr("supply.json", json.dumps({"atoms": {i: {"text": "原文 " + i} for i in ids}}))
        return "{}"

    def e1(self, replies, name="out", ke=None, home=None, **options):
        replies = list(replies)

        def run(directory, *args, **kwargs):
            directory = Path(directory)
            self.asked.append((directory.name, (directory / "input/prompt.txt").read_text(encoding="utf-8")))
            text = replies.pop(0)
            if text is not None:
                (directory / "answer.md").write_text(text, encoding="utf-8")
            return {"transport_result": "FAIL" if text is None else "PASS", "error": None, "elapsed_seconds": 1,
                    "observed": {"usage": [], "session_ids": []}}
        with patch.object(judge, "run", run), patch.object(judge, "ke", ke or self.ke), \
             patch.object(judge, "ke_home", home or (lambda: self.root)):
            record = judge.e1(self.source, self.root / name, **options)
        self.assertEqual(replies, [])
        return record, (self.root / name / "answer.md").read_text(encoding="utf-8").strip()

    def test_refusal_and_no_match_deliver_the_first_judgment_unchanged(self):
        for decision, status in (("decline", "DECLINED"), ("no_match", "NO_MATCH")):
            record, answer = self.e1(["第一稿", reply(decision=decision, reason="已经清楚", gaps=[])], decision)
            self.assertEqual((record["knowledge"]["status"], answer), (status, "第一稿"))
            self.assertTrue(record["answer_is_first_judgment"])
            self.assertEqual([c[0] for c in self.calls][-1], "catalog")

    def test_first_step_is_byte_identical_to_the_fixed_condition(self):
        self.e1(["稿", reply(decision="decline", reason="无", gaps=[])], "k")
        self.e1(["稿", reply(decision="decline", reason="无", gaps=[])], "n", kernel=False)
        for name, arm in (("k", "C"), ("n", "A")):
            judge.prepare(self.source, self.root / arm, arm)
            for part in ("prompt.txt", "instructions.md"):
                self.assertEqual((self.root / arm / "input" / part).read_bytes(),
                                 (self.root / name / "1-judge/input" / part).read_bytes())

    def test_used_knowledge_revises_and_leaves_its_trace(self):
        record, answer = self.e1([
            "第一稿", reply(decision="use", reason="拿不准", gaps=[GAP]),
            reply(more=[], findings=[FOUND, {**FOUND, "basis": ["编造"]}], rejected=[{"id": "CC-3", "why": "无关"}]),
            "第二稿\n===\n" + reply(kept=[1, 7], dropped=[], choice_changed=False)])
        k = record["knowledge"]
        self.assertEqual((k["status"], answer, k["kept"], k["choice_changed"]), ("USED", "第二稿", [1], False))
        self.assertEqual((k["unknown_ids"], len(k["findings"]), len(k["ungrounded"])), (["ZZ-9"], 1, 1))
        self.assertEqual((k["supplies"][0]["chosen_from_catalog"], k["supplies"][0]["found_by_text"]), (["AA-1"], ["CC-3"]))
        read, revise = self.asked[2][1], self.asked[3][1]
        self.assertIn("原文 AA-1", read)
        self.assertNotIn("原文 AA-1", revise)
        self.assertNotIn("AA-1", revise)
        frozen = json.loads((self.root / "out/supply-1/resources.json").read_text())
        judge.write_json(self.root / "out/supply-1/request.json", {**json.loads(self.source.read_text()), "resources": frozen})
        for arm in ("B", "D"):
            judge.prepare(self.root / "out/supply-1/request.json", self.root / arm, arm)
            self.assertIn("原文 AA-1", (self.root / arm / "input/prompt.txt").read_text())

    def test_follows_a_relation_once_and_only_to_a_listed_text(self):
        record, _ = self.e1(["稿", reply(decision="use", reason="r", gaps=[GAP]), reply(more=["BB-2", "QQ-1"], findings=[]),
                             reply(more=["BB-2"], findings=[], rejected=[])])
        self.assertEqual([s["ids"] for s in record["knowledge"]["supplies"]], [["AA-1", "CC-3"], ["AA-1", "BB-2", "CC-3"]])
        self.assertEqual(record["knowledge"]["status"], "READ_NOT_USED")

    def test_a_revision_that_keeps_nothing_is_not_delivered(self):
        record, answer = self.e1(["第一稿", reply(decision="use", reason="r", gaps=[GAP]), reply(findings=[FOUND]),
                                  "改过的\n===\n" + reply(kept=[], dropped=[{"n": 1, "why": "看不到"}], choice_changed=False)])
        self.assertEqual((record["knowledge"]["status"], answer), ("READ_NOT_USED", "第一稿"))

    def test_missing_release_and_failed_calls_are_never_called_refusal(self):
        def absent():
            raise judge.KeUnavailable("no release")

        def broken(home, command, *args):
            if command == "catalog":
                return CATALOG
            raise judge.StepFailed("KE activate: broken")
        use = reply(decision="use", reason="r", gaps=[GAP])
        for name, replies, options, status in (
                ("absent", ["稿"], {"home": absent}, "UNAVAILABLE"),
                ("ke", ["稿", use], {"ke": broken}, "CALL_FAILED"),
                ("model", ["稿", None, None], {}, "CALL_FAILED"),
                ("malformed", ["稿", "不是 JSON", reply(decision="maybe", reason="r")], {}, "CALL_FAILED"),
                ("revise", ["稿", use, reply(findings=[FOUND]), "没有记录", "仍没有"], {}, "CALL_FAILED")):
            with self.subTest(name):
                record, answer = self.e1(replies, name, **options)
                self.assertEqual((record["knowledge"]["status"], answer), (status, "稿"))
                self.assertTrue(record["knowledge"]["error"])

    def test_no_first_judgment_means_no_answer(self):
        with self.assertRaisesRegex(ValueError, "1-judge"):
            self.e1([None, None])
        self.assertFalse((self.root / "out/answer.md").exists())

    def test_wrong_or_missing_release_is_refused_before_any_call(self):
        with patch.dict(judge.os.environ, {"E1_KE_HOME": str(self.root)}):
            with self.assertRaises(judge.KeUnavailable):
                judge.ke_home()


if __name__ == "__main__":
    unittest.main()
