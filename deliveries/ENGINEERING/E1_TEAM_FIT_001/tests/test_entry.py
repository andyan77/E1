import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import e1
import judge


class Entry(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def command(self, retain=True):
        return judge.professional_command('codex', self.root, [], 'gpt-6.2-sol', 'medium', retain)

    def test_private_tree_must_be_named(self):
        for value in ('', 'relative', str(self.root / 'missing')):
            with patch.dict(os.environ, {'E1_PRIVATE_TREE': value}), self.assertRaises(ValueError):
                self.command()

    def test_private_tree_is_hidden_and_only_persistence_differs(self):
        with patch.dict(os.environ, {'E1_PRIVATE_TREE': str(self.root),
                                     'E1_SESSION_STORE': str((Path.home() / '.codex/sessions').resolve())}):
            kept, temporary = self.command(True), self.command(False)
        self.assertEqual(kept[kept.index(str(self.root)) - 1], '--tmpfs')
        temporary.remove('--ephemeral')
        self.assertEqual(temporary, kept)

    def test_rules_are_required_and_attached_whole(self):
        brief, rules = self.root / 'brief.txt', self.root / 'rules.md'
        brief.write_text('写一句话', encoding='utf-8')
        rules.write_text('口径一\n口径二\n', encoding='utf-8')
        with patch.dict(os.environ, {'E1_TEAM_RULES': ''}), self.assertRaises(SystemExit):
            e1.ask(brief, self.root / 'a')

        def answer(out, **_):
            (out / 'answer.md').write_text('答复', encoding='utf-8')
            return {'transport_result': 'PASS'}
        with patch.dict(os.environ, {'E1_TEAM_RULES': str(rules)}), patch.object(judge, 'run', side_effect=answer):
            self.assertEqual(e1.ask(brief, self.root / 'b'), '答复')
        request = json.loads((self.root / 'b.request.json').read_text(encoding='utf-8'))
        self.assertEqual(request['materials'][-1]['path'], str(rules.resolve()))
        self.assertIn('口径二', (self.root / 'b/input/prompt.txt').read_text(encoding='utf-8'))

    def test_empty_file_is_refused_before_anything_is_written(self):
        full, empty = self.root / 'full.txt', self.root / 'empty.txt'
        full.write_text('内容', encoding='utf-8')
        for blank in ('', ' \n', '\u3000\n', '\ufeff', '\u200b'):
            empty.write_text(blank, encoding='utf-8')
            for rules, brief, files in ((empty, full, []), (full, empty, []), (full, full, [empty])):
                with patch.dict(os.environ, {'E1_TEAM_RULES': str(rules)}), self.assertRaisesRegex(SystemExit, '文件是空的'):
                    e1.ask(brief, self.root / 'c', files)
        self.assertFalse((self.root / 'c.request.json').exists())


if __name__ == '__main__':
    unittest.main()
