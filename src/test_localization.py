"""Offline checks for the Swift and self-contained reader translation catalogs."""
import json
from html.parser import HTMLParser
from pathlib import Path
import re

SOURCE = Path(__file__).resolve().parent
SLOT = re.compile(r'\{(\d+)(?:\|[^|{}]*\|[^|{}]*)?\}')
HAN = re.compile(r'[\u3400-\u9fff]')


def unique(pairs):
    result = {}
    for key, value in pairs:
        assert key not in result, ('duplicate translation', key)
        result[key] = value
    return result


def validate(strings):
    for key, pair in strings.items():
        assert isinstance(pair, list) and len(pair) == 2, key
        for value in pair:
            assert isinstance(value, str) and value, key
            assert sorted(set(SLOT.findall(key))) == sorted(set(SLOT.findall(value))), key
            assert not re.search('[{}]', SLOT.sub('', value)), key
        # English instructions may quote literal filenames or a sample keyword.
        english = re.sub(r'“[^”]+”', '', pair[1])
        assert not HAN.search(english), key


class ReaderLabels(HTMLParser):
    def __init__(self):
        super().__init__()
        self.labels = set()

    def handle_starttag(self, tag, attrs):
        for attr, value in attrs:
            if attr in ('aria-label', 'title', 'placeholder', 'label', 'alt') and value:
                self.handle_data(value)

    def handle_data(self, value):
        text = value.strip()
        if text not in ('简体中文', '繁體中文') and HAN.search(text):
            self.labels.add(text)


def check():
    native = json.loads((SOURCE/'Interface.json').read_text(), object_pairs_hook=unique)
    validate(native)
    for path in SOURCE.glob('*.swift'):
        if path.name.startswith('test_'):
            continue
        for literal in re.findall(r'\btr\(("(?:[^"\\]|\\.)*")', path.read_text()):
            key = json.loads(literal)
            assert key in native, (path.name, key)
    page = (SOURCE/'index.html').read_text()
    shell, code = page.split('<script>')
    labels = ReaderLabels()
    labels.feed(re.sub(r'<style>.*?</style>', '', shell, flags=re.S))
    web, _ = json.JSONDecoder(object_pairs_hook=unique).raw_decode(code.split('const translations=', 1)[1])
    validate(web)
    assert not labels.labels.difference(web), labels.labels.difference(web)
    for key in re.findall(r"\btr\('([^']*)'\s*[,)]", code):
        assert key.replace('\\n','\n') in web, key
    for control in ('language', 'mobileLanguage', 'infoLanguage'):
        options = shell.split(f'<select id="{control}"', 1)[1].split('</select>', 1)[0]
        assert re.findall(r'<option value="([^"]+)"', options) == ['system', 'zh-Hans', 'zh-Hant', 'en']
    assert native['开始导出'] == ['開始匯出', 'Start Export']
    assert web['聊天记录'] == ['聊天記錄', 'Chat History']
    print('PASS native and offline reader translation keys, plurals and static controls')


if __name__ == '__main__':
    check()
