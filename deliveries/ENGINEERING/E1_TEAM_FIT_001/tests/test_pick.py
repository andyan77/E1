import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import judge
import pick

RULES = '### A01 甲条\n甲条正文\n\n### B02 乙条\n乙条正文\n'


class Pick(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.brief, self.rules, self.out = (self.root / n for n in ('brief.txt', 'rules.md', 'out'))
        self.brief.write_text('写一句话', encoding='utf-8')
        self.rules.write_text(RULES, encoding='utf-8')

    def ask(self, *replies, status='PASS'):
        queue = list(replies)

        def answer(out, **_):
            (out / 'answer.md').write_text(queue.pop(0), encoding='utf-8')
            return {'transport_result': status}
        with patch.dict(os.environ, {'E1_TEAM_RULES': str(self.rules)}), patch.object(judge, 'run', side_effect=answer):
            return pick.ask(self.brief, self.out)

    def prompt(self, step):
        return (self.out / step / 'input/prompt.txt').read_text(encoding='utf-8')

    def test_only_chosen_entries_reach_the_answer(self):
        reply = '{"use":[{"id":"B02","why":"相关"},{"id":"Z99","why":"编的"}],"missing":"价格"}'
        self.assertEqual(self.ask(reply, '答复'), '答复')
        self.assertIn('甲条正文', self.prompt('挑选'))
        self.assertIn('乙条正文', self.prompt('作答'))
        self.assertNotIn('甲条正文', self.prompt('作答'))
        self.assertIn('不要附上或引用它的原文', self.prompt('作答'))
        used = json.loads((self.out / 'used.json').read_text(encoding='utf-8'))
        self.assertEqual((used['use'][0]['id'], used['unknown'], used['missing']), ('B02', ['Z99'], '价格'))

    def test_choosing_nothing_adds_nothing(self):
        self.ask('{"use":[],"missing":""}', '答复')
        self.assertNotIn('团队内部知识', self.prompt('作答'))

    def test_unreadable_choice_or_failed_call_gives_no_answer(self):
        for reply, status in (('随便说说', 'PASS'), ('{"use":"A01"}', 'PASS'), ('{"use":[]}', 'FAIL')):
            with self.subTest(reply=reply, status=status), self.assertRaises(SystemExit):
                self.ask(reply, '答复', status=status)
            self.assertFalse((self.out / 'answer.md').exists())
            self.out = self.out.with_name(self.out.name + 'x')

    def test_bad_input_is_refused_before_anything_is_written(self):
        self.rules.write_text('没有分条', encoding='utf-8')
        with self.assertRaisesRegex(SystemExit, '没有以'):
            self.ask('{"use":[]}', '答复')
        self.rules.write_text(' \n', encoding='utf-8')
        with self.assertRaisesRegex(SystemExit, '文件是空的'):
            self.ask('{"use":[]}', '答复')
        self.assertFalse(self.out.exists())


if __name__ == '__main__':
    unittest.main()
