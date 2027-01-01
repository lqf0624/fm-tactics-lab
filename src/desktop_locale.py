"""Select presentation language from the operating system's display language."""
import ctypes
import functools
import json
import locale
import os
from pathlib import Path
import re
import sys


def normalize_language(language):
    language = str(language or '').replace('_', '-').lower()
    return 'zh-CN' if language.split('-')[0] == 'zh' else 'en'


def localize(text):
    """Translate complete backend messages that bypass the web interface.

    Used for native Windows dialogs, exported notes and generated names.
    """
    language = system_language()['language']
    if language != 'en':
        return text
    return '\n'.join(_localize_line(line) for line in text.split('\n'))


@functools.lru_cache(maxsize=1)
def _messages():
    source = (Path(__file__).resolve().parent/'tactics_ui/i18n-messages.js').read_text(encoding='utf8')
    catalogue = json.loads(source[source.index('{', source.index('=')):].rstrip().rstrip(';'))
    patterns = [(re.compile('(.*?)'.join(map(re.escape, key.split('{}'))), re.S), value)
                for key, value in sorted(catalogue.items(), key=lambda item: -len(item[0].replace('{}', '')))
                if '{}' in key]
    return catalogue, patterns


def _localize_line(line):
    if not re.search('[\u3400-\u9fff]', line):
        return line
    catalogue, patterns = _messages()
    if line in catalogue:
        return catalogue[line]
    for pattern, value in patterns:
        match = pattern.fullmatch(line)
        if match:
            parts = value.split('{}')
            # Captured save, club and coach names stay exactly as entered.
            return parts[0] + ''.join(catalogue.get(item, item) + part for item, part in zip(match.groups(), parts[1:]))
    return line


def system_language():
    # The launcher supplies CurrentUICulture, independent of browser preferences.
    language = os.environ.get('FM27_UI_LANGUAGE', '')
    if not language and sys.platform == 'win32':
        try:
            buffer = ctypes.create_unicode_buffer(85)
            if ctypes.windll.kernel32.GetUserDefaultLocaleName(buffer, len(buffer)):
                language = locale.windows_locale.get(
                    ctypes.windll.kernel32.GetUserDefaultUILanguage(), buffer.value)
        except (AttributeError, OSError):
            pass
    if not language:
        language = locale.getlocale()[0] or 'en'
    return {'language': normalize_language(language), 'system_language': language,
            'supported': ['zh-CN', 'en'], 'source': 'system'}
