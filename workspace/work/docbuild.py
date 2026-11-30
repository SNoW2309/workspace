# -*- coding: utf-8 -*-
"""Генератор word/document.xml для курсовой работы (формат = образец)."""
import re, zipfile, shutil, os

SERIF = '<w:rFonts w:eastAsia="Liberation Serif" w:cs="Liberation Serif" />'


def esc(t):
    return (t.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;'))


# ----------------------------------------------------------------------------
def p_body(text, first=True, bold=False, italic=False, jc=None, sz=None):
    ind = '<w:ind w:firstLine="709" />' if first else '<w:ind />'
    rpr = SERIF
    if bold:
        rpr += '<w:b/><w:bCs/>'
    if italic:
        rpr += '<w:i/><w:iCs/>'
    if sz:
        rpr += '<w:sz w:val="%d"/><w:szCs w:val="%d" />' % (sz, sz)
    else:
        rpr += '<w:szCs w:val="28" />'
    rpr += '<w:lang w:val="ru-RU" />'
    jcx = ('<w:jc w:val="%s" />' % jc) if jc else ''
    return ('<w:p><w:pPr><w:keepLines w:val="true" /><w:pBdr></w:pBdr><w:spacing />%s%s'
            '<w:rPr><w:lang w:val="ru-RU" /></w:rPr></w:pPr>'
            '<w:r><w:rPr>%s</w:rPr><w:t xml:space="preserve">%s</w:t></w:r></w:p>'
            % (ind, jcx, rpr, esc(text)))


def p_label(text):
    """Жирный подзаголовок структурного блока (Суть / Причина ...)."""
    return ('<w:p><w:pPr><w:keepNext w:val="true" /><w:keepLines w:val="true" />'
            '<w:pBdr></w:pBdr><w:spacing /><w:ind w:firstLine="709" />'
            '<w:rPr><w:lang w:val="ru-RU" /></w:rPr></w:pPr>'
            '<w:r><w:rPr>%s<w:b/><w:bCs/><w:szCs w:val="28" /><w:lang w:val="ru-RU" /></w:rPr>'
            '<w:t xml:space="preserve">%s</w:t></w:r></w:p>' % (SERIF, esc(text)))


def p_empty():
    return ('<w:p><w:pPr><w:pBdr></w:pBdr><w:spacing /><w:ind />'
            '<w:rPr><w:sz w:val="14" /></w:rPr></w:pPr><w:r><w:rPr>'
            '<w:rFonts w:eastAsia="Liberation Serif" /><w:sz w:val="14" />'
            '<w:szCs w:val="14" /></w:rPr><w:t xml:space="preserve"> </w:t></w:r></w:p>')


def p_h1(text, bm):
    return ('<w:p><w:pPr><w:pStyle w:val="749" /><w:pBdr></w:pBdr><w:spacing /><w:ind />'
            '<w:rPr><w:lang w:val="ru-RU" /></w:rPr></w:pPr>'
            '<w:bookmarkStart w:id="%d" w:name="%s"/>'
            '<w:r><w:rPr>%s<w:lang w:val="ru-RU" /></w:rPr>'
            '<w:t xml:space="preserve">%s</w:t></w:r>'
            '<w:bookmarkEnd w:id="%d"/></w:p>'
            % (bm[0], bm[1], SERIF, esc(text), bm[0]))


def p_h2(text, bm):
    return ('<w:p><w:pPr><w:pStyle w:val="750" /><w:pBdr></w:pBdr><w:spacing /><w:ind />'
            '<w:rPr><w:lang w:val="ru-RU" /></w:rPr></w:pPr>'
            '<w:bookmarkStart w:id="%d" w:name="%s"/>'
            '<w:r><w:rPr>%s<w:szCs w:val="26" /><w:lang w:val="ru-RU" /></w:rPr>'
            '<w:t xml:space="preserve">%s</w:t></w:r>'
            '<w:bookmarkEnd w:id="%d"/></w:p>'
            % (bm[0], bm[1], SERIF, esc(text), bm[0]))


def p_code(line, keep=True):
    kl = '<w:keepLines w:val="true" />' if keep else ''
    t = line.replace('\t', '    ')
    if t.strip() == '':
        t = ' '
    return ('<w:p><w:pPr><w:pStyle w:val="912" />%s<w:pBdr></w:pBdr><w:spacing /><w:ind />'
            '<w:jc w:val="left" /><w:rPr><w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" '
            'w:cs="Courier New" /><w:sz w:val="22" /><w:szCs w:val="18" /></w:rPr></w:pPr>'
            '<w:r><w:rPr><w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" '
            'w:eastAsia="Liberation Serif" w:cs="Courier New" /><w:sz w:val="22" /></w:rPr>'
            '<w:t xml:space="preserve">%s</w:t></w:r></w:p>' % (kl, esc(t)))


def p_caption(text, kind='table'):
    if kind == 'table':
        return ('<w:p><w:pPr><w:keepNext w:val="true" /><w:keepLines w:val="true" />'
                '<w:pBdr></w:pBdr><w:spacing /><w:ind />'
                '<w:rPr><w:lang w:val="ru-RU" /></w:rPr></w:pPr>'
                '<w:r><w:rPr>%s<w:sz w:val="24" /><w:szCs w:val="24" />'
                '<w:lang w:val="ru-RU" /></w:rPr>'
                '<w:t xml:space="preserve">%s</w:t></w:r></w:p>' % (SERIF, esc(text)))
    # подпись листинга - как в образце (шрифт正文, отступ первой строки)
    return ('<w:p><w:pPr><w:keepNext w:val="true" /><w:keepLines w:val="true" />'
            '<w:pBdr></w:pBdr><w:spacing /><w:ind w:firstLine="709" />'
            '<w:rPr><w:lang w:val="ru-RU" /></w:rPr></w:pPr>'
            '<w:r><w:rPr>%s<w:szCs w:val="28" /><w:lang w:val="ru-RU" /></w:rPr>'
            '<w:t xml:space="preserve">%s</w:t></w:r></w:p>' % (SERIF, esc(text)))


def p_endtable(n):
    return ('<w:p><w:pPr><w:pBdr></w:pBdr><w:spacing /><w:ind /><w:jc w:val="right" />'
            '<w:rPr><w:lang w:val="ru-RU" /></w:rPr></w:pPr>'
            '<w:r><w:rPr><w:sz w:val="24" /><w:szCs w:val="20" /><w:lang w:val="ru-RU" /></w:rPr>'
            '<w:t xml:space="preserve">Окончание таблицы %d</w:t></w:r></w:p>' % n)


def cell(text, w, header=False):
    borders = ('<w:tcBorders><w:bottom w:val="single" w:color="000000" w:sz="6" '
               'w:space="0" /></w:tcBorders>') if header else ''
    keep = '<w:keepNext w:val="true" />' if header else ''
    lines = text.split('\n')
    paras = ''.join(
        '<w:p><w:pPr>%s<w:keepLines w:val="true" /><w:pBdr></w:pBdr><w:spacing />'
        '<w:ind /><w:jc w:val="center" /><w:rPr></w:rPr></w:pPr>'
        '<w:r><w:rPr>%s<w:sz w:val="24" /><w:szCs w:val="24" /><w:lang w:val="ru-RU" /></w:rPr>'
        '<w:t xml:space="preserve">%s</w:t></w:r></w:p>'
        % (keep, SERIF, esc(l)) for l in lines)
    return ('<w:tc><w:tcPr>%s<w:tcW w:w="%d" w:type="dxa"/></w:tcPr>%s</w:tc>'
            % (borders, w, paras))


def table(widths, header, rows):
    assert sum(widths) == 9639, sum(widths)
    x = ['<w:tbl><w:tblPr><w:jc w:val="center" /><w:tblW w:w="9639" w:type="dxa"/>'
         '<w:tblCellMar><w:left w:w="120" w:type="dxa"/><w:top w:w="80" w:type="dxa"/>'
         '<w:right w:w="120" w:type="dxa"/><w:bottom w:w="80" w:type="dxa"/></w:tblCellMar>'
         '<w:tblBorders>'
         '<w:top w:val="single" w:color="000000" w:sz="4" w:space="0" />'
         '<w:left w:val="single" w:color="000000" w:sz="4" w:space="0" />'
         '<w:bottom w:val="single" w:color="000000" w:sz="4" w:space="0" />'
         '<w:right w:val="single" w:color="000000" w:sz="4" w:space="0" />'
         '<w:insideH w:val="single" w:color="000000" w:sz="4" w:space="0" />'
         '<w:insideV w:val="single" w:color="000000" w:sz="4" w:space="0" />'
         '</w:tblBorders><w:tblLayout w:type="fixed"/>'
         '<w:tblLook w:val="04A0" w:firstRow="1" w:lastRow="0" w:firstColumn="1" '
         'w:lastColumn="0" w:noHBand="0" w:noVBand="1"/></w:tblPr><w:tblGrid>']
    for w in widths:
        x.append('<w:gridCol w:w="%d"/>' % w)
    x.append('</w:tblGrid>')
    x.append('<w:tr><w:trPr><w:cantSplit /><w:jc w:val="center" /><w:tblHeader/></w:trPr>')
    for i, h in enumerate(header):
        x.append(cell(h, widths[i], header=True))
    x.append('</w:tr>')
    for r in rows:
        x.append('<w:tr><w:trPr><w:jc w:val="center" /></w:trPr>')
        for i, c in enumerate(r):
            x.append(cell(c, widths[i]))
        x.append('</w:tr>')
    x.append('</w:tbl>')
    return ''.join(x)


# ----------------------------------------------------------------------------
def toc_block(entries, pages):
    """entries: [(level, text, bookmark_name)]. pages: {bookmark: номер}"""
    out = ['<w:sdt><w:sdtPr><w15:appearance w15:val="boundingBox"/>'
           '<w:id w:val="-72880391" /><w:docPartObj>'
           '<w:docPartGallery w:val="Table of Contents" /><w:docPartUnique w:val="true" />'
           '</w:docPartObj><w:rPr><w:b w:val="0"/><w:bCs w:val="0"/><w:caps w:val="0"/>'
           '<w:szCs w:val="22" /><w:lang w:val="ru-RU" /></w:rPr></w:sdtPr><w:sdtContent>']
    out.append('<w:p><w:pPr><w:pStyle w:val="812" /><w:pBdr></w:pBdr><w:spacing /><w:ind />'
               '<w:rPr></w:rPr></w:pPr><w:r><w:rPr><w:lang w:val="ru-RU" /></w:rPr>'
               '<w:t xml:space="preserve">Оглавление</w:t></w:r></w:p>')
    tabs = ('<w:tabs><w:tab w:val="right" w:leader="dot" w:pos="9629" /></w:tabs>'
            if True else '')
    for i, (lvl, text, bm) in enumerate(entries):
        style = '918' if lvl == 1 else '919'
        prefix = ''
        if i == 0:
            prefix = ('<w:r><w:fldChar w:fldCharType="begin" /></w:r>'
                      '<w:r><w:instrText xml:space="preserve"> TOC \\o &quot;1-3&quot; '
                      '\\h \\z \\u </w:instrText></w:r>'
                      '<w:r><w:fldChar w:fldCharType="separate" /></w:r>')
        pg = str(pages.get(bm, 1))
        out.append(
            '<w:p><w:pPr><w:pStyle w:val="%s" /><w:pBdr></w:pBdr>%s<w:spacing /><w:ind />'
            '<w:rPr></w:rPr></w:pPr>%s'
            '<w:hyperlink w:tooltip="#%s" w:anchor="%s" w:history="1">'
            '<w:r><w:rPr><w:rStyle w:val="920" />%s<w:lang w:val="ru-RU" /></w:rPr>'
            '<w:t xml:space="preserve">%s</w:t></w:r>'
            '<w:r><w:tab/></w:r>'
            '<w:r><w:fldChar w:fldCharType="begin" /></w:r>'
            '<w:r><w:instrText xml:space="preserve"> PAGEREF %s \\h </w:instrText></w:r>'
            '<w:r><w:fldChar w:fldCharType="separate" /></w:r>'
            '<w:r><w:t xml:space="preserve">%s</w:t></w:r>'
            '<w:r><w:fldChar w:fldCharType="end" /></w:r>'
            '</w:hyperlink></w:p>'
            % (style, tabs, prefix, bm, bm, SERIF, esc(text), bm, pg))
    out.append('<w:p><w:pPr><w:pBdr></w:pBdr><w:spacing /><w:ind /><w:rPr></w:rPr></w:pPr>'
               '<w:r><w:fldChar w:fldCharType="end" /></w:r></w:p>')
    out.append('</w:sdtContent></w:sdt>')
    return ''.join(out)


# ----------------------------------------------------------------------------
class Doc:
    def __init__(self, bm_start=200, toc_base=256868600):
        self.items = []
        self.nid = bm_start
        self.toc_base = toc_base
        self.entries = []

    def h1(self, text, toctext=None, toc=True):
        self.nid += 1
        bm = '_Toc%d' % self.toc_base
        self.toc_base += 1
        self.items.append(('h1', text, (self.nid, bm)))
        if toc:
            self.entries.append((1, toctext or text, bm))

    def h2(self, text, toctext=None, toc=True):
        self.nid += 1
        bm = '_Toc%d' % self.toc_base
        self.toc_base += 1
        self.items.append(('h2', text, (self.nid, bm)))
        if toc:
            self.entries.append((2, toctext or text, bm))

    def __getattr__(self, name):
        raise AttributeError(name)

    # простые блоки ----------------------------------------------------------
    def p(self, text, **kw):
        self.items.append(('p', text, kw))

    def pn(self, text, **kw):
        kw['first'] = False
        self.items.append(('p', text, kw))

    def label(self, text):
        self.items.append(('label', text, None))

    def empty(self):
        self.items.append(('empty', None, None))

    def tbl(self, num, title, widths, header, rows, endmarker=False):
        self.items.append(('tcap', 'Таблица %d – %s' % (num, title), None))
        self.items.append(('table', (widths, header, rows), None))
        if endmarker:
            self.items.append(('endtbl', num, None))
        self.items.append(('empty', None, None))

    def listing(self, num, title, lines, lang='ps'):
        self.items.append(('lcap', 'Листинг %d – %s' % (num, title), None))
        self.items.append(('code', lines, None))
        self.items.append(('empty', None, None))

    def bib(self, text):
        self.items.append(('bib', text, None))

    # сборка ---------------------------------------------------------------
    def render(self, pages=None):
        parts = [toc_block(self.entries, pages or {}), p_empty()]
        for kind, val, extra in self.items:
            if kind == 'h1':
                parts.append(p_h1(val, extra))
            elif kind == 'h2':
                parts.append(p_h2(val, extra))
            elif kind == 'p':
                parts.append(p_body(val, **(extra or {})))
            elif kind == 'label':
                parts.append(p_label(val))
            elif kind == 'empty':
                parts.append(p_empty())
            elif kind == 'tcap':
                parts.append(p_caption(val, 'table'))
            elif kind == 'table':
                w, h, r = val
                parts.append(table(w, h, r))
            elif kind == 'endtbl':
                parts.append(p_endtable(val))
            elif kind == 'lcap':
                parts.append(p_caption(val, 'listing'))
            elif kind == 'code':
                for l in val:
                    parts.append(p_code(l))
            elif kind == 'bib':
                parts.append(p_body(val, first=False))
        return ''.join(parts)


def build_docx(template, out, body_xml, doc_prefix, sectpr):
    src = zipfile.ZipFile(template)
    dst = zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED)
    for it in src.infolist():
        data = src.read(it.filename)
        if it.filename == 'word/document.xml':
            data = (doc_prefix + body_xml + sectpr).encode('utf-8')
        elif it.filename == 'word/settings.xml':
            t = data.decode('utf-8')
            if 'updateFields' not in t:
                t = t.replace('<w:defaultTabStop',
                              '<w:updateFields w:val="true" /><w:defaultTabStop')
            data = t.encode('utf-8')
        elif it.filename == 'docProps/core.xml':
            t = data.decode('utf-8')
            t = re.sub(r'<dc:title>.*?</dc:title>',
                       '<dc:title>Анализ уязвимостей ядра Windows</dc:title>', t, flags=re.S)
            t = re.sub(r'<dc:creator>.*?</dc:creator>',
                       '<dc:creator>Курсовая работа</dc:creator>', t, flags=re.S)
            data = t.encode('utf-8')
        dst.writestr(it, data)
    dst.close()
    src.close()
