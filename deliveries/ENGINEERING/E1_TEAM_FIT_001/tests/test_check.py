import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check
import judge


def side(image, *box):
    return dict(image=image, box=list(box), seen='看到')


def fact(n, status='对不上', matters='要改', **more):
    return dict(dict(n=n, status=status, same='同一款', reads=[dict(image='甲-01', read='四个孔')], matters=matters), **more)


class Check(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.brief, self.note, self.out = (self.root / n for n in ('brief.txt', '说明.txt', 'out'))
        self.brief.write_text('比较两件作品', encoding='utf-8')
        self.note.write_text('一共四款', encoding='utf-8')
        self.images = [self.root / f'{name}.png' for name in ('甲-01', '乙-01')]
        for path, color in zip(self.images, ('red', 'blue')):
            Image.new('RGB', (400, 200), color).save(path)

    def check(self, *replies, files=None, status='PASS'):
        queue = [r if isinstance(r, str) else json.dumps(r, ensure_ascii=False) for r in replies]

        def answer(out, **_):
            (out / 'answer.md').write_text(queue.pop(0), encoding='utf-8')
            return {'transport_result': status}
        with patch.object(judge, 'run', side_effect=answer):
            text = check.check(self.brief, self.out, files or [*self.images, self.note])
        self.assertEqual(queue, [])
        return text

    def record(self):
        return json.loads((self.out / 'record.json').read_text(encoding='utf-8'))

    def pairs(self, *sides):
        return dict(pairs=[dict(what=f'第{n}处', sides=list(s), doubt='') for n, s in enumerate(sides, 1)])

    def test_listed_items_carry_crops_and_the_rest_stay_in_the_record(self):
        both = (side('甲-01', 0, 0, 50, 50), side('乙-01', 50, 50, 100, 100))
        text = self.check(self.pairs(both, both, both), dict(facts=[fact(1), fact('2', '裁偏'), fact('03', '对得上', '')]))
        self.assertIn('第1处', text)
        self.assertNotIn('第2处', text)
        self.assertNotIn('第3处', text)
        self.assertIn('共找出 3 处：列在上面 1 处；看清了、不影响判断 1 处；裁偏或看不清 1 处。', text)
        self.assertEqual((self.out / '对账.md').read_text(encoding='utf-8'), text)
        self.assertEqual((self.record()['listed'], [f['n'] for f in self.record()['facts']]), ([1], [1, 2, 3]))
        with Image.open(self.out / '裁图/01.jpg') as sheet:
            self.assertGreater(sheet.width, sheet.height)
            left, right = sheet.getpixel((20, 20)), sheet.getpixel((sheet.width - 20, 20))
        self.assertGreater(left[0], left[2])
        self.assertGreater(right[2], right[0])
        prompt = (self.out / '2-看清/input/prompt.txt').read_text(encoding='utf-8')
        self.assertIn('第1处', prompt)
        self.assertNotIn('一共四款', prompt)

    def test_places_that_cannot_be_compared_are_dropped_and_counted(self):
        good = side('甲-01', 0, 0, 50, 50)
        bad = [side('没有这张', 0, 0, 9, 9), side('乙-01'), side('乙-01', 5, 5, 5, 5), side('乙-01', 60, 60, 10, 10),
               side('乙-01', '左', 0, 9, 9), side('乙-01', float('nan'), 0, 9, 9), side(['甲-01', '乙-01'], 0, 0, 9, 9), '不是对象', None]
        found = self.pairs(*[(good, b) for b in bad], (side('说明'), side('任务')))
        found['pairs'] += ['不是对象', dict(what='没有边', sides=3)]
        text = self.check(found)
        self.assertIn('没有一处核成，不能说明没有问题', text)
        self.assertIn('共找出 12 处：位置或来源无效，或超出 10 处，没有核 12 处', text)
        self.assertEqual((self.record()['pairs'], len(self.record()['dropped'])), ([], 12))

    def test_quoted_words_are_kept_whatever_the_source_is_called(self):
        quote = dict(image='委托.txt', box=[], seen='一共四款')
        self.check(self.pairs((side('甲-01.png', 0, 0, 50, 50), quote, side('乙-01', 5, 5, 5, 5))), dict(facts=[fact(1)]))
        self.assertIn('委托.txt：一共四款', (self.out / '2-看清/input/prompt.txt').read_text(encoding='utf-8'))
        self.assertEqual([s['image'] for s in self.record()['pairs'][0]['sides']], ['甲-01', '委托.txt'])
        self.assertEqual(len(self.record()['pairs'][0]['unused']), 1)

    def test_every_place_is_accounted_for(self):
        both = (side('甲-01', 0, 0, 50, 50), side('乙-01', 0, 0, 50, 50))
        rows = [fact('核对处01', '**对不上**'), fact('第2处', '对不上（孔数不同）', reads=['甲-01：四个孔']), fact(3, matters='无。'), fact(4, '裁偏，和说的对不上'),
                fact(5, reads=3), '不是对象', fact(7), fact(8), fact(9), fact(10)]
        text = self.check(self.pairs(*[both] * 11), dict(facts=rows))
        self.assertEqual(self.record()['listed'], [1, 2, 7, 8, 9])
        self.assertIn('共找出 11 处：列在上面 5 处；可能有影响、超出 5 条没有列出 1 处；看清了、不影响判断 1 处；裁偏或看不清 1 处；'
                      '第二步没有答到或没有读数 2 处；位置或来源无效，或超出 10 处，没有核 1 处。', text)

    def test_pictures_are_turned_flattened_and_converted_once_for_both_uses(self):
        photo, cutout, web = (self.root / n for n in ('竖拍.jpg', '抠图.png', '网图.webp'))
        image = Image.new('RGB', (600, 400), 'red')
        image.paste('blue', (0, 200, 300, 400))
        exif = Image.Exif()
        exif[274] = 6
        image.save(photo, exif=exif, quality=95)
        Image.new('RGBA', (200, 200), (0, 0, 0, 0)).save(cutout)
        Image.new('RGB', (200, 200), 'green').save(web)
        found = self.pairs((side('竖拍', 5, 5, 40, 40), side('抠图', 0, 0, 100, 100)), (side('网图', 0, 0, 50, 50), side('甲-01', 0, 0, 50, 50)))
        self.check(found, dict(facts=[fact(1), fact(2)]), files=[photo, cutout, web, self.images[0]])
        with Image.open(self.out / '裁图/01.jpg') as sheet:
            turned, flat = sheet.getpixel((20, 20)), sheet.getpixel((sheet.width - 20, 20))
        self.assertGreater(turned[2], turned[0])
        self.assertGreater(min(flat), 200)
        self.assertEqual(sorted(f.name for f in (self.out / '图').iterdir()), sorted(['竖拍.png', '抠图.png', '网图.png']))
        sent = json.loads((self.out / '1-找/prepared.json').read_text(encoding='utf-8'))['materials']
        self.assertEqual([m['media_type'] for m in sent], ['image/png'] * 4)

    def test_nothing_to_compare_makes_one_call(self):
        self.assertIn('没有找出能互相核对的地方', self.check(dict(pairs=[])))
        self.assertFalse((self.out / '2-看清').exists())

    def test_numbered_pictures_do_not_clash_with_crops(self):
        numbered = [p.rename(p.with_name(f'{n:02d}.png')) for n, p in enumerate(self.images, 1)]
        both = (side('01', 0, 0, 50, 50), side('02', 0, 0, 50, 50))
        self.assertIn('第1处', self.check(self.pairs(both), dict(facts=[fact(1)]), files=numbered))

    def test_unreadable_reply_or_failed_call_gives_no_list(self):
        both = (side('甲-01', 0, 0, 50, 50), side('乙-01', 0, 0, 50, 50))
        for replies, status in ((['随便说说'], 'PASS'), ([dict(pairs='一处')], 'PASS'), ([self.pairs(both), '{}'], 'PASS'), ([dict(pairs=[])], 'FAIL')):
            with self.subTest(replies=replies, status=status), self.assertRaises(SystemExit):
                self.check(*replies, status=status)
            self.assertFalse((self.out / '对账.md').exists())
            self.out = self.out.with_name(self.out.name + 'x')

    def test_bad_input_is_refused_before_anything_is_written(self):
        copy = self.root / '另一处'
        copy.mkdir()
        same = copy / '甲-01.png'
        same.write_bytes(self.images[0].read_bytes())
        empty = self.root / '空.txt'
        empty.write_text(' \n', encoding='utf-8')
        broken = self.root / '坏图.jpg'
        broken.write_bytes(b'not a picture')
        for files, message in (([self.note], '至少给一张'), ([*self.images, broken], '图片打不开'), ([*self.images, same], '不能重复'), ([*self.images, empty], '文件是空的'),
                               ([self.root / '没有.png'], '找不到')):
            with self.subTest(message=message), self.assertRaisesRegex(SystemExit, message):
                self.check(files=files)
        self.assertFalse(self.out.exists())


if __name__ == '__main__':
    unittest.main()
