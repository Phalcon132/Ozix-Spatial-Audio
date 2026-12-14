"""Language persistence and UI-only workflows. No audio devices or real settings."""
from pathlib import Path
import copy
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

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


class WindowChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PySide6.QtWidgets import QApplication
        cls.qt=QApplication.instance() or QApplication(['ozix-interface-test'])

    def test_qt_interface_workflows(self):
        from PySide6.QtCore import Qt, QPoint
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QScrollArea
        from QtApplication import Window
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'settings-v4.json'
            document={'schema':4,'current':UserEQ.defaults(),'presets':{
                'Flat':dict(UserEQ.defaults(),gains_db=[1.]*10),
                'Music':dict(UserEQ.defaults(),gains_db=[4,4,4,0,0,1,2,3,4,0])}}
            UserEQ.save(path,document)
            window=Window(path,preview=True)
            window.show()
            self.qt.processEvents()
            try:
                self.assertFalse(window.findChildren(QScrollArea))
                self.assertFalse(hasattr(window,'measure_button'))
                self.assertEqual(len(window.sliders),10)
                self.assertFalse(window.power.isEnabled())
                window.language_selection.set('English')
                window.change_language()
                self.qt.processEvents()
                self.assertEqual(window.status.get(),'Preview. Audio engine is off.')
                self.assertEqual(window.power.text(),'Start')
                self.assertEqual(UserEQ.load(path),document)
                window.combo.current(window.profile_keys.index('Flat'))
                window.load_preset()
                self.assertEqual(window.value()['gains_db'],[1.]*10)
                window.combo.current(0)
                window.load_preset()
                self.assertEqual(window.value()['gains_db'],[0.]*10)
                window.preview=False
                with patch.object(window,'apply',wraps=window.apply) as apply:
                    window.combo.current(window.profile_keys.index('Music'))
                    window.load_preset()
                    apply.assert_called_once()
                window.preview=True
                self.assertEqual(UserEQ.load(path)['current']['gains_db'],[4,4,4,0,0,1,2,3,4,0])
                slider=window.sliders[0]
                slider.setFocus()
                QTest.keyClick(slider,Qt.Key.Key_Up)
                self.assertEqual(window.value()['gains_db'][0],4.5)
                QTest.mouseClick(slider,Qt.MouseButton.LeftButton,pos=QPoint(slider.width()//2,slider.height()//2))
                self.assertLessEqual(abs(window.value()['gains_db'][0]),.5)
                before=window.value()
                QTest.mouseClick(window.auto_switch,Qt.MouseButton.LeftButton)
                self.assertNotEqual(window.value()['auto_headroom'],before['auto_headroom'])
                changed=window.value()
                window.language_selection.set('Türkçe')
                window.change_language()
                self.assertEqual(window.value(),changed)
                self.assertEqual(window.power.text(),'Başlat')
                for width,height in [(740,560),(800,600),(960,700)]:
                    window.resize(width,height)
                    self.qt.processEvents()
                    for widget in [window.power,window.profile_widget,window.sliders[0],window.sliders[-1],window.output_text.widget,window.status.widget]:
                        position=widget.mapTo(window,QPoint(0,0))
                        self.assertGreaterEqual(position.x(),0)
                        self.assertGreaterEqual(position.y(),0)
                        self.assertLessEqual(position.x()+widget.width(),window.width())
                        self.assertLessEqual(position.y()+widget.height(),window.height())
                window.toggle_advanced()
                self.assertTrue(window.advanced.isVisible())
                window.advanced.hide()
                QTest.qWait(650)
                self.assertIsNone(window.child)
                self.assertIsNone(window.measure_child)
                original=window.value()
                window.processing_widget.setCurrentIndex(1)
                self.assertEqual(window.processing_mode,'music')
                self.assertEqual(window.band_labels[0].text(),'37')
                self.assertFalse(window.auto_switch.isEnabled())
                self.assertEqual(window.value(),original)
                window.processing_widget.setCurrentIndex(0)
                self.assertEqual(window.processing_mode,'classic')
                self.assertEqual(window.band_labels[0].text(),'31')
                self.assertTrue(window.auto_switch.isEnabled())
                self.assertEqual(window.value(),original)
                # Render actual widgets without a sound server or display connection.
                directory=os.environ.get('OZIX_SCREENSHOTS')
                if directory:
                    folder=Path(directory);folder.mkdir(parents=True,exist_ok=True)
                    window.resize(800,600)
                    window.fill(document['presets']['Music'])
                    window.combo.current(window.profile_keys.index('Music'))
                    for choice,name in [('English','english.png'),('Türkçe','turkish.png')]:
                        window.language_selection.set(choice)
                        window.change_language()
                        window.combo.current(window.profile_keys.index('Music'))
                        self.qt.processEvents()
                        self.assertTrue(window.grab().save(str(folder/name)))
            finally:
                window.cleanup()
                window.deleteLater()
                self.qt.processEvents()

    def test_controller_requests_and_tray_close(self):
        from types import SimpleNamespace
        from PySide6.QtGui import QCloseEvent
        from QtApplication import Window
        import Application
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp)
            window=Window(folder/'settings.json',preview=False)
            process=SimpleNamespace(pid=424242,poll=Mock(return_value=None),wait=Mock(return_value=0))
            try:
                with patch.object(Application,'ROOT',folder),patch.object(Application.subprocess,'Popen',return_value=process) as launch:
                    window.start()
                    self.assertEqual(launch.call_count,1)
                    self.assertTrue(str(launch.call_args.args[0][2]).endswith('Listen.py'))
                    window.change_processing(1)
                    self.assertEqual(window.processing_mode,'classic')
                    self.assertEqual(window.power.text(),'Durdur')
                    window.gains[0].set(2)
                    self.assertTrue(window.apply())
                    request=json.loads((window.runtime_path/'request.json').read_text())
                    self.assertEqual(request['settings']['gains_db'][0],2.)
                    with patch.object(Application.os,'killpg') as kill:
                        window.stop()
                        kill.assert_called_once()
                window.tray=SimpleNamespace(ready=True,failed=False,close=Mock())
                event=QCloseEvent()
                window.closeEvent(event)
                self.assertFalse(event.isAccepted())
                self.assertFalse(window.isVisible())
                self.assertFalse(window.closing)
                process.poll.return_value=0
                window.refresh_power()
                self.assertEqual(window.power.text(),'Başlat')
                window.change_processing(1)
                self.assertEqual(window.processing_mode,'music')
                process.poll.return_value=None
                window.child=None
                with patch.object(Application,'ROOT',folder),patch.object(Application.subprocess,'Popen',return_value=process) as launch:
                    window.start()
                    self.assertIn('--music-candidate',launch.call_args.args[0])
                process.poll.return_value=0
            finally:
                window.cleanup()
                window.deleteLater()
                self.qt.processEvents()
