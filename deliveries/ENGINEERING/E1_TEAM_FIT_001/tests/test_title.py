import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import title

A, B, C = "梨形身材的春天 这条半裙我穿了三年", "春季新品上市 高级感大衣推荐", "通勤穿搭一周不重样"


def run(*args):
    return subprocess.run([sys.executable, "-B", str(ROOT / "title.py"), *args], capture_output=True, text=True)


class TitleTest(unittest.TestCase):
    model = title.load()

    def test_chance_is_symmetric(self):
        self.assertAlmostEqual(title.chance(A, B, self.model) + title.chance(B, A, self.model), 1)
        self.assertAlmostEqual(title.chance(A, A, self.model), 0.5)

    def test_order_does_not_depend_on_input_order(self):
        self.assertEqual(title.rank([A, B, C], self.model), title.rank([C, B, A], self.model))

    def test_versions_of_one_title_get_no_conclusion(self):
        self.assertIn("太相近", title.compare("这条半裙我穿了三年", "这条半裙我穿了五年", self.model))
        self.assertNotIn("太相近", title.compare(A, C, self.model))

    def test_short_and_unreadable_titles_are_left_out(self):
        result = run("半裙", "ꙮꙮꙮꙮꙮ", A, B)
        self.assertEqual(result.returncode, 0)
        self.assertIn("没有排：半裙", result.stdout)
        self.assertIn("没有排：ꙮꙮꙮꙮꙮ", result.stdout)

    def test_scope_is_always_printed(self):
        self.assertIn(title.SCOPE, run(A, B).stdout)

    def test_refuses_when_nothing_to_compare(self):
        for args in ([], [A], [A, A], ["半裙", A], ["--help"], [A, "--file", "x.txt"]):
            self.assertNotEqual(run(*args).returncode, 0, args)

    def test_reads_files(self):
        with tempfile.TemporaryDirectory() as folder:
            good, bad = Path(folder, "good.txt"), Path(folder, "bad.txt")
            good.write_text(f"\ufeff{A}\n\n{B}\n{A}\n", encoding="utf-8")
            bad.write_bytes(A.encode("gbk"))
            result = run("--file", str(good))
            self.assertEqual(result.returncode, 0)
            self.assertNotIn("\ufeff", result.stdout)
            self.assertNotIn("3. ", result.stdout)
            for path in (bad, Path(folder), Path(folder, "none.txt")):
                result = run("--file", str(path))
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("读不了", result.stderr)
                self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
