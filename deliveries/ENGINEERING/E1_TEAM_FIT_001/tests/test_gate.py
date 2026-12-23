"""不调用模型，只验证分发、合并和失败处理。"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gate


class Gate(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.pictures = []
        for n in range(14):
            Image.new('RGB', (n + 1, 4)).save(self.root / f'p{n}.png')
            self.pictures.append(str(self.root / f'p{n}.png'))

    def reply(self, answer, model=gate.MODEL, code=0, error=False):
        lines = [{'type': 'assistant', 'message': {'model': model}},
                 {'type': 'result', 'is_error': error, 'structured_output': answer}]
        return subprocess.CompletedProcess([], code, '\n'.join(map(json.dumps, lines)), '')

    def test_failures_never_become_a_verdict(self):
        schema = gate.record(a=gate.TEXT)
        with patch('subprocess.run', return_value=self.reply({'a': 'x'})):
            self.assertEqual(gate.ask('s', [], schema), {'a': 'x'})
        for bad in (self.reply({'a': 'x'}, model='other'), self.reply({'a': 'x'}, code=1),
                    self.reply({'a': 'x'}, error=True), self.reply(None), self.reply({'b': 'x'}),
                    subprocess.CompletedProcess([], 0, '', 'boom')):
            with patch('subprocess.run', return_value=bad), self.assertRaises(RuntimeError):
                gate.ask('s', [], schema)

    def test_reviewer_has_no_tools_settings_or_file_names(self):
        with patch('subprocess.run', return_value=self.reply({'a': 'x'})) as run:
            gate.ask('s', [gate.picture(self.pictures[0])], gate.record(a=gate.TEXT))
        command = run.call_args.args[0]
        for flag in ('--tools', '--setting-sources'):
            self.assertEqual(command[command.index(flag) + 1], '')
        self.assertIn('--strict-mcp-config', command)
        self.assertNotIn(str(self.root), run.call_args.kwargs['input'] + ' '.join(command))

    def test_file_names_never_reach_a_reviewer(self):
        with patch.object(gate, 'ask', side_effect=RuntimeError) as ask:
            for call in (lambda: gate.quality(self.pictures[:2], 1), lambda: gate.product(self.pictures[:2], '资料', [self.pictures[5]], 1)):
                self.assertRaises(RuntimeError, call)
        for call in ask.call_args_list:
            words = ' '.join(part['text'] for part in call.args[1] if part['type'] == 'text')
            self.assertFalse([p for p in self.pictures if Path(p).stem in words])

    def test_what_could_not_be_checked_is_shown(self):
        import contextlib
        import io
        row = dict(blocked=False, level='对标', seats=[dict(gap='')], product_checked=True, product_wrong=[], product_unclear=['袖缝被遮住'])
        out = io.StringIO()
        with patch.object(sys, 'argv', ['gate.py', str(self.root / 'out'), self.pictures[0]]), contextlib.redirect_stdout(out), \
             patch.object(gate, 'gate', return_value=dict(pictures={self.pictures[0]: row})):
            gate.main()
        self.assertIn('需自己核对：袖缝被遮住', out.getvalue())

    def test_failure_shows_the_real_reason(self):
        events = json.dumps({'type': 'result', 'is_error': True, 'result': 'API Error: 400 真正的原因'}, ensure_ascii=False)
        done = Mock(returncode=1, stdout=events, stderr='无关的提示')
        with patch.object(gate.subprocess, 'run', return_value=done), self.assertRaisesRegex(RuntimeError, '真正的原因'):
            gate.ask('标准', [], gate.table(['01'], gate.record(why=gate.TEXT)))

    def test_picture_is_shown_upright(self):
        import base64
        import io
        from PIL import Image
        side = Image.new('RGB', (40, 20))
        exif = side.getexif()
        exif[0x0112] = 6
        side.save(self.root / 'phone.jpg', exif=exif)
        sent = gate.picture(self.root / 'phone.jpg')['source']['data']
        self.assertEqual(Image.open(io.BytesIO(base64.b64decode(sent))).size, (20, 40))

    def test_requested_product_check_cannot_be_skipped(self):
        (self.root / 'empty.txt').write_text('\ufeff\u3000\n', encoding='utf-8')
        argv = ['gate.py', str(self.root / 'out'), self.pictures[0], '--product', str(self.root / 'empty.txt'), '--ref', self.pictures[1]]
        with patch.object(sys, 'argv', argv), patch.object(gate, 'gate') as run, self.assertRaises(SystemExit):
            gate.main()
        run.assert_not_called()
        self.assertFalse((self.root / 'out').exists())

    def fake(self, levels, wrong=()):
        """按图片内容认图，验证打乱编号后结果仍回到正确的图。"""
        size = {gate.picture(p)['source']['data']: p for p in self.pictures}
        self.seat = 0

        def ask(system, content, schema):
            listed = schema['required']
            named, label = {}, None
            for part in content:
                if part['type'] == 'text':
                    label = part['text'].split()[-1]
                elif label in listed:
                    named[label] = size[part['source']['data']]
            if system == gate.PRODUCT:
                return {i: dict(verdict='错' if p in wrong else '对', wrong='袖型' if p in wrong else '', unclear='')
                        for i, p in named.items()}
            self.seat += 1
            return {i: dict(level=levels(p, self.seat), why=p, gap='') for i, p in named.items()}
        return patch.object(gate, 'ask', side_effect=ask)

    def test_batches_shuffle_and_lower_level_wins(self):
        low = self.pictures[3]
        seen = []

        def levels(p, seat):
            if p == low:
                seen.append(p)
                return '挡下' if len(seen) == 1 else '对标'
            return '对标'
        with self.fake(levels):
            result = gate.gate(self.pictures)
        self.assertEqual(list(result['pictures']), self.pictures)
        for p, row in result['pictures'].items():
            self.assertEqual([s['why'] for s in row['seats']], [p, p])
            self.assertFalse(row['product_checked'])
        self.assertEqual(result['pictures'][low]['level'], '挡下')
        self.assertEqual([p for p in self.pictures if result['pictures'][p]['blocked']], [low])

    def test_product_error_needs_checking(self):
        few, bad = self.pictures[:3], self.pictures[1]
        with self.fake(lambda p, seat: '对标', wrong=(bad,)):
            rows = gate.gate(few, '资料', [self.pictures[5]])['pictures']
        self.assertEqual([bool(rows[p]['product_wrong']) for p in few], [False, True, False])
        self.assertEqual([rows[p]['blocked'] for p in few], [False, True, False])

    def test_no_obvious_fault_is_not_enough(self):
        with self.fake(lambda p, seat: '可用'):
            self.assertTrue(all(r['blocked'] for r in gate.gate(self.pictures)['pictures'].values()))


if __name__ == '__main__':
    unittest.main()
