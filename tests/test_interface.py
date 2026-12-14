"""Language persistence and UI-only workflows. No audio devices or real settings."""
from pathlib import Path
import copy
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / 'teknik'))
import UserEQ
from Locale import Language


class LanguageChecks(unittest.TestCase):
    def test_persistence_is_separate_from_audio(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'interface.json'
            audio = Path(temp) / 'settings-v4.json'
            document = {'schema': 4, 'current': UserEQ.defaults(), 'presets': {}}
            UserEQ.save(audio, document)
            before = audio.read_bytes()
            language = Language(path)
            language.set('en')
            self.assertEqual(Language(path).code, 'en')
            self.assertEqual(audio.read_bytes(), before)
            self.assertEqual(language.t('Son an kaydı hazır: /tmp/test.zip'), 'Recent audio saved • /tmp/test.zip')
            self.assertEqual(language.t('Uygulanan ön seviye: -5.6 dB'), 'Effective preamp • -5.6 dB')
            self.assertEqual(language.t('pacat bulunamadı. Hiçbir paket kurulmadı.'), 'pacat was not found. No packages were installed.')
            self.assertEqual(language.t('Oyuna dön: 8 sn sonra son an belleği açılacak.'), 'Return to the game • 8 s until the audio buffer starts.')
            language.set('tr')
            self.assertEqual(language.t('Başlat'), 'Başlat')

    def test_failed_save_keeps_language(self):
        with tempfile.TemporaryDirectory() as temp:
            language = Language(Path(temp) / 'interface.json')
            with patch.object(UserEQ, 'atomic_json', side_effect=OSError('Read only')):
                with self.assertRaises(OSError):
                    language.set('en')
            self.assertEqual(language.code, 'tr')
            with self.assertRaises(ValueError):
                language.set('xx')

    def test_invalid_preference_falls_back_to_turkish(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'interface.json'
            for raw in ['{', '{"language":"xx"}', '{"language":[]}', '[]']:
                path.write_text(raw)
                self.assertEqual(Language(path).code, 'tr')


@unittest.skipUnless(os.environ.get('OZIX_TEST_DISPLAY'), 'Dedicated display required')
class WindowChecks(unittest.TestCase):
    def test_language_profiles_and_compact_layout(self):
        import tkinter as tk
        from Application import Application
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'settings-v4.json'
            document = {'schema': 4, 'current': UserEQ.defaults(), 'presets': {
                'Flat': dict(UserEQ.defaults(), gains_db=[1.] * 10),
                'Music': dict(UserEQ.defaults(), gains_db=[4,4,4,0,0,1,2,3,4,0])}}
            UserEQ.save(path, document)
            root = tk.Tk()
            app = Application(root, path, preview=True)
            try:
                root.update()
                self.assertFalse(hasattr(app, 'measure_button'))
                self.assertFalse(app.game_button.winfo_ismapped())
                before = app.value()
                app.language_selection.set('English')
                app.change_language()
                root.update()
                self.assertEqual(app.value(), before)
                self.assertEqual(UserEQ.load(path), document)
                self.assertEqual(app.status.get(), 'Preview. Audio engine is off.')
                self.assertEqual(app.start_button.caption.get(), 'Start')
                if os.environ.get('OZIX_SCREENSHOTS'):
                    import subprocess
                    directory = Path(os.environ['OZIX_SCREENSHOTS'])
                    directory.mkdir(parents=True, exist_ok=True)
                    for choice, name in [('English','english.png'),('Türkçe','turkish.png')]:
                        app.language_selection.set(choice)
                        app.change_language()
                        root.update()
                        subprocess.run(['import','-display',os.environ['DISPLAY'],'-window',str(root.winfo_id()),str(directory/name)],check=True)
                    app.language_selection.set('English')
                    app.change_language()
                # Localized built-in Flat and a saved preset named Flat remain distinct.
                app.combo.current(app.profile_keys.index('Flat'))
                app.load_preset()
                self.assertEqual(app.value()['gains_db'], [1.] * 10)
                app.combo.current(0)
                app.load_preset()
                self.assertEqual(app.value()['gains_db'], [0.] * 10)
                app.toggle_advanced()
                root.update()
                self.assertTrue(app.game_button.winfo_ismapped())
                app.toggle_advanced()
                app.gains[0].set(2)
                app.dirty()
                changed = app.value()
                app.language_selection.set('Türkçe')
                app.change_language()
                self.assertEqual(app.value(), changed)
                self.assertEqual(app.start_button.caption.get(), 'Başlat')
                self.assertEqual(app.document, document)
                self.assertIsNone(app.child)
                self.assertIsNone(app.measure_child)
                for language in ['English', 'Türkçe']:
                    app.language_selection.set(language)
                    app.change_language()
                    root.geometry('700x500')
                    root.update()
                    self.assertLess(app.combo.winfo_rootx() + app.combo.winfo_width(), root.winfo_rootx() + root.winfo_width())
                app.preview = False
                app.combo.current(app.profile_keys.index('Music'))
                with patch.object(app, 'apply', wraps=app.apply) as apply:
                    app.load_preset()
                    apply.assert_called_once()
                self.assertEqual(UserEQ.load(path)['current']['gains_db'], [4,4,4,0,0,1,2,3,4,0])
                self.assertIsNone(app.child)
            finally:
                app.cleanup()
                root.destroy()
