# -*- coding: utf-8 -*-
"""Генератор PDF курсовой: вёрстка повторяет референсный файл
(A4, поля 30/10/20/20 мм, текст 14 пт Times/Liberation Serif по ширине,
абзацный отступ ~1,25 см, таблицы 12 пт с гридом, код 11 пт,
нумерация страниц по центру внизу)."""
import re, os, sys
import pymupdf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import content

FT = '/tmp/fonts/ttf/'
FS = dict(reg=FT + 'LiberationSerif-Regular.ttf',
          bold=FT + 'LiberationSerif-Bold.ttf',
          ital=FT + 'LiberationSerif-Italic.ttf',
          bi=FT + 'LiberationSerif-BoldItalic.ttf',
          mono=FT + 'LiberationMono-Regular.ttf',
          monoi=FT + 'LiberationMono-Italic.ttf',
          monob=FT + 'LiberationMono-Bold.ttf')

PAGE_W, PAGE_H = 595.32, 841.92
ML = MR = 70.88
MT = MB = 56.70
FOOT = 42.52
TEXT_W = PAGE_W - ML - MR
BOTTOM = PAGE_H - MB

BODY = 14.04
LINE = 16.08
CAP = 12.0
CAP_LINE = 13.8
IND = 35.4
MONO = 11.04
MONO_LINE = 12.84
H_BEFORE = 16.0
H_AFTER = 16.0
TOC_STEP = 21.0

from markup import tokenize, plain, TAG_RE


class Builder:
    def __init__(self):
        self.doc = pymupdf.open()
        self.page = None
        self.y = MT
        self.fonts = {k: pymupdf.Font(fontfile=v) for k, v in FS.items()}
        self.table_seq = 0
        self.fresh = True

    # ---------- низкоуровневое
    def w(self, s, fname, size):
        f = self.fonts[fname]
        return sum(f.glyph_advance(ord(c)) for c in s) * size

    def sp(self, fname, size):
        return self.fonts[fname].glyph_advance(32) * size

    def fname(self, st):
        b, i, m = st
        return (MONOS if m else SERIF)[(b, i)]

    def put(self, x, baseline, items, size, extra=0.0):
        cx = x
        for idx, (word, st) in enumerate(items):
            fn = self.fname(st)
            self.page.insert_text((cx, baseline), word, fontname='F' + fn,
                                  fontfile=FS[fn], fontsize=size)
            cx += self.w(word, fn, size)
            if idx != len(items) - 1:
                cx += self.sp(fn, size) + extra
        return cx

    def lw(self, items, size, extra=0.0):
        tot = 0.0
        for idx, (word, st) in enumerate(items):
            fn = self.fname(st)
            tot += self.w(word, fn, size)
            if idx != len(items) - 1:
                tot += self.sp(fn, size) + extra
        return tot

    def wrap(self, tokens, size, width):
        lines, cur, curw = [], [], 0.0
        sp = self.sp('reg', size)
        for tok in tokens:
            fn = self.fname(tok[1])
            wd = self.w(tok[0], fn, size)
            add = wd if not cur else sp + wd
            if cur and curw + add > width:
                lines.append(cur); cur, curw = [tok], wd
            else:
                cur.append(tok); curw += add
        if cur:
            lines.append(cur)
        return lines or [[]]

    # ---------- блоки
    def newpage(self):
        self.page = self.doc.new_page(width=PAGE_W, height=PAGE_H)
        self.y = MT
        self.fresh = True

    def para(self, tokens, size=BODY, indent=IND, align='justify', line=LINE,
             before=0.0, after=0.0, keep=0, force_page=False):
        if self.page is None:
            self.newpage()
        if force_page:
            self.newpage()
        if not self.fresh:
            self.y += before
        width = TEXT_W - indent
        lines = self.wrap(tokens, size, width)
        minfit = keep if keep else 1
        if self.y + minfit * line > BOTTOM:
            self.newpage()
            width = TEXT_W - indent
            lines = self.wrap(tokens, size, width)
        if keep and len(lines) > keep and self.y + (keep + 1) * line > BOTTOM:
            self.newpage()
            width = TEXT_W - indent
            lines = self.wrap(tokens, size, width)
        self.fresh = False
        for n, ln in enumerate(lines):
            x = ML + (indent if n == 0 else 0.0)
            avail = TEXT_W - (indent if n == 0 else 0.0)
            extra = 0.0
            if align == 'justify' and n != len(lines) - 1 and len(ln) > 1:
                gap = avail - self.lw(ln, size)
                if gap > 0:
                    extra = gap / (len(ln) - 1)
            self.put(x, self.y + line * 0.82, ln, size, extra)
            self.y += line
        self.y += after

    def heading(self, text, style, hook):
        toks = [(wd, (True, i, m)) for wd, (b, i, m) in tokenize(text)]
        self.para(toks, size=BODY, indent=IND, align='left',
                  before=H_BEFORE, after=H_AFTER, keep=1)
        hook(text)

    def listing(self, title, lines):
        if title:
            self.para(tokenize(title), size=BODY, indent=IND, align='left',
                      before=8, after=4, keep=2)
        if self.y + MONO_LINE * 2 > BOTTOM:
            self.newpage()
        for ln in lines:
            ln = ln.replace('\t', '    ')
            size = MONO
            wln = self.w(ln or ' ', 'mono', size)
            if wln > TEXT_W:
                size = max(7.0, size * TEXT_W / wln)
            if self.y + MONO_LINE > BOTTOM:
                self.newpage()
            self.page.insert_text((ML, self.y + MONO_LINE * 0.82), ln, fontname='Fmono',
                                  fontfile=FS['mono'], fontsize=size)
            self.y += MONO_LINE
        self.y += 8
        self.fresh = False

    def table(self, caption, header, rows, widths):
        self.table_seq += 1
        n = self.table_seq
        if caption:
            self.para(tokenize(caption), size=CAP, indent=0.0, align='left',
                      line=CAP_LINE, before=8, after=4, keep=2)
        cw = [TEXT_W * x for x in widths]
        pad = 3.2

        def row_height(row):
            hs = [len(self.wrap(tokenize(cell), CAP, cw[ci] - 2 * pad)) * CAP_LINE + 6.0
                  for ci, cell in enumerate(row)]
            return max(hs)

        all_rows = [header] + [list(r) for r in rows]
        for ri, row in enumerate(all_rows):
            rh = row_height(row)
            if self.y + rh > BOTTOM:
                self.newpage()
            if ri == 1 and self.table_seq > 0:
                pass
            top = self.y
            self.page.draw_rect(pymupdf.Rect(ML, top, ML + TEXT_W, top + rh),
                                color=(0, 0, 0), width=0.5)
            x = ML
            for ci, cell in enumerate(row):
                cl = self.wrap(tokenize(cell), CAP, cw[ci] - 2 * pad)
                ty = top + (rh - len(cl) * CAP_LINE) / 2 + CAP_LINE * 0.82
                for ln in cl:
                    xx = x + (cw[ci] - self.lw(ln, CAP)) / 2
                    self.put(xx, ty, ln, CAP)
                    ty += CAP_LINE
                if ci:
                    self.page.draw_line(pymupdf.Point(x, top), pymupdf.Point(x, top + rh),
                                        color=(0, 0, 0), width=0.5)
                x += cw[ci]
            self.y = top + rh
            self.fresh = False
        self.y += 10


# ------------------------------------------------------------------ оглавление
def build_toc(B, toc):
    B.doc.new_page(pno=0, width=PAGE_W, height=PAGE_H)
    B.page = B.doc[0]
    y = MT + 32
    B.put(ML + IND, y + BODY * 0.82, [('ОГЛАВЛЕНИЕ', (1, 0, 0))], BODY)
    y += LINE + 20.4
    size = BODY
    dotw = B.w('.', 'reg', size)
    spw = B.sp('reg', size)
    for text, pno in toc:
        clean = plain(text).strip()
        sub = bool(re.match(r'^\d\.\d', clean))
        indent = 14.0 if sub else 0.0
        first_avail = TEXT_W - indent
        num = str(pno)
        numw = B.w(num, 'reg', size)
        words = clean.split(' ')
        # число строк и разбивка текста: точки дописываются в конец каждой строки,
        # последняя строка заканчивается номером страницы (как в MS Word)
        n = 1
        while True:
            room_last = first_avail - spw - numw
            lines_words = [[] for _ in range(n)]
            li, curw = 0, 0.0
            ok = True
            for k, wd in enumerate(words):
                ww = B.w(wd, 'reg', size)
                limit = first_avail if li == n - 1 else first_avail  # текст может занимать всю ширину
                add = ww if not lines_words[li] else spw + ww
                if lines_words[li] and curw + add > limit:
                    li += 1
                    if li >= n:
                        ok = False
                        break
                    curw = ww
                else:
                    curw += add
                lines_words[li].append(wd)
            if ok and li == n - 1:
                break
            n += 1
            if n > 8:
                lines_words = [[] for _ in range(n)]
                break
        # ширина, остающаяся под точками
        room = []
        cw = 0.0
        for li in range(n):
            tw = sum(B.w(wd, 'reg', size) for wd in lines_words[li]) + \
                spw * max(0, len(lines_words[li]) - 1)
            indent_i = indent if li == 0 else 0.0
            avail_i = TEXT_W - indent_i
            tail_reserve = spw + numw if li == n - 1 else 0.0
            room.append(max(0.0, avail_i - tw - tail_reserve))
        total = max(n, int(sum(room) // dotw))
        # пропорционально свободному месту
        sroom = sum(room) or 1.0
        per = [max(1, int(total * r / sroom)) for r in room]
        diff = total - sum(per)
        k = 0
        while diff != 0 and k < 200:
            idx = k % n
            if diff > 0:
                per[idx] += 1; diff -= 1
            elif per[idx] > 1:
                per[idx] -= 1; diff += 1
            k += 1
        lines = [[' '.join(lw).split(' ') if lw else [] for lw in [x]][0] for x in lines_words]
        for li2 in range(n):
            items = [(wd, (0, 0, 0)) for wd in lines[li2]]
            dots = '.' * per[li2]
            x0 = ML + (indent if li2 == 0 else 0.0)
            avail = TEXT_W - (indent if li2 == 0 else 0.0)
            tail_w = B.w(dots, 'reg', size) + (spw + numw if li2 == n - 1 else 0)
            tw = B.lw(items, size)
            extra = 0.0
            if li2 != n - 1 and len(items) > 1:
                gap = avail - tw - tail_w - spw
                if gap > 0:
                    extra = gap / (len(items) - 1)
            x = B.put(x0, y + size * 0.82, items, size, extra) + spw
            B.page.insert_text((x, y + size * 0.82), dots, fontname='Freg',
                               fontfile=FS['reg'], fontsize=size)
            if li2 == n - 1:
                B.page.insert_text((x + B.w(dots, 'reg', size) + spw, y + size * 0.82), num,
                                   fontname='Freg', fontfile=FS['reg'], fontsize=size)
            y += TOC_STEP if li2 == 0 else LINE


def build(out_pdf):
    B = Builder()
    B.newpage()
    toc = []

    def hook(text):
        toc.append((text, B.page.number + 2))

    for blk in content.blocks:
        k = blk['kind']
        if k == 'pagebreak':
            if not B.fresh:
                B.newpage()
        elif k == 'h':
            B.heading(blk['text'], blk['style'], hook)
        elif k == 'p':
            B.para(tokenize(blk['text']), size=BODY,
                   indent=IND if blk.get('indent', True) else 0.0, align='justify')
        elif k == 'table':
            B.table(blk.get('title'), blk['header'], blk['rows'], blk['widths'])
        elif k == 'listing':
            B.listing(blk.get('title'), blk['lines'])

    # метки продолжения таблиц и нумерация страниц
    for i, pg in enumerate(B.doc, start=2):
        B.page = pg
        num = str(i)
        wd = B.w(num + ' ', 'reg', CAP)
        pg.insert_text(((PAGE_W - wd) / 2, PAGE_H - FOOT + CAP), num + ' ',
                       fontname='Freg', fontfile=FS['reg'], fontsize=CAP)
        pg.insert_text((PAGE_W / 2, 42.95 + 9), ' ', fontname='Freg',
                       fontfile=FS['reg'], fontsize=CAP)

    build_toc(B, toc)
    B.doc.save(out_pdf, deflate=True, garbage=3)
    print('сохранено:', out_pdf, 'страниц:', B.doc.page_count)


if __name__ == '__main__':
    out = sys.argv[1] if len(sys.argv) > 1 else 'out.pdf'
    build(out)
