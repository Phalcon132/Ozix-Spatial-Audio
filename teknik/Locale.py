"""Interface language and live text bindings, separate from audio preferences."""
from pathlib import Path
import json

import UserEQ

CATALOG = json.loads((Path(__file__).parent / 'translations.json').read_text(encoding='utf-8'))['en']
ORDERED = sorted(CATALOG, key=len, reverse=True)
LANGUAGES = {'Türkçe': 'tr', 'English': 'en'}


class Language:
    def __init__(self, path):
        self.path = Path(path)
        self.code = 'tr'
        self.callbacks = []
        try:
            if self.path.stat().st_size <= 4096:
                code = json.loads(self.path.read_text())['language']
                if code in LANGUAGES.values():
                    self.code = code
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def t(self, text):
        text = str(text)
        if self.code == 'tr' or not text:
            return text
        if text in CATALOG:
            return CATALOG[text]
        for source in ORDERED:
            if text.startswith(source):
                return CATALOG[source] + self.t(text[len(source):])
        for source in ORDERED:
            if text.endswith(source):
                return self.t(text[:-len(source)]) + CATALOG[source]
        if '\n' in text:
            return '\n'.join(self.t(line) for line in text.split('\n'))
        return text

    def set(self, code):
        if code not in LANGUAGES.values():
            raise ValueError('Unsupported interface language')
        UserEQ.atomic_json(self.path, {'language': code})
        self.code = code
        for callback in list(self.callbacks):
            callback()

    def variable(self, root, value=''):
        import tkinter as tk
        language = self

        class TextVariable(tk.StringVar):
            def set(self, text):
                self.raw = str(text)
                super().set(language.t(text))

            def refresh(self):
                super().set(language.t(self.raw))

        result = TextVariable(master=root)
        result.set(value)
        self.callbacks.append(result.refresh)
        return result

    def dialogs(self, module):
        language = self

        class Dialogs:
            def __getattr__(self, name):
                def call(title, message, **kwargs):
                    return getattr(module, name)(language.t(title), language.t(message), **kwargs)
                return call

        return Dialogs()
