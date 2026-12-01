import re

TAG_RE = re.compile(r'\{(/?)([ibm])(?::([^{}]*)\}|(?=\}))')


def tokenize(text):
    """Разбор разметки {i:...} {b:...} {m:...} и блочных {i}...{/i}.
    Возвращает список (слово, (bold, italic, mono))."""
    out = []
    bold = ital = mono = False
    buf = ''

    def add(word):
        out.append((word, (bold, ital, mono)))

    def split_chunk(chunk):
        nonlocal buf
        for part in re.split(r'(\s+)', chunk):
            if not part:
                continue
            if part.isspace():
                if buf:
                    add(buf)
                    buf = ''
            else:
                buf = (buf + ' ' + part) if buf else part

    pos = 0
    for m in TAG_RE.finditer(text):
        split_chunk(text[pos:m.start()])
        if buf:
            add(buf)
            buf = ''
        close, tag, inside = m.group(1), m.group(2), m.group(3)
        if inside:
            bold_t = tag == 'b'
            ital_t = tag == 'i'
            mono_t = tag == 'm'
            for word, (b, i, mo) in tokenize(inside):
                out.append((word, (b or bold_t, i or ital_t, mo or mono_t)))
        else:
            state = {'b': 'bold', 'i': 'ital', 'm': 'mono'}[tag]
            cur = {'bold': bold, 'ital': ital, 'mono': mono}[state]
            new = not cur if close == '' else False
            if state == 'bold':
                bold = new
            elif state == 'ital':
                ital = new
            else:
                mono = new
        pos = m.end()
    split_chunk(text[pos:])
    if buf:
        add(buf)
    return out


def plain(text):
    """Текст без разметки (для оглавления)."""
    out = []
    for w, _ in tokenize(text):
        out.append(w)
    return ' '.join(out)


if __name__ == '__main__':
    for t in ['{b:{i:CVE-2026-29111} (systemd).} Неверная обработка {i:IPC-вызовов}',
              'в {i:Astra Linux Special Edition} под механизмом',
              'текст {i}курсивом{/i} и {b:жирным} и {m:кодом} и /etc/sysctl.d/90-av.conf',
              'обычный текст без разметки']:
        print(t)
        print('  ->', tokenize(t))
        print('  plain:', plain(t))
