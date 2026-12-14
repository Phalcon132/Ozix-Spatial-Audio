from pathlib import Path
import copy
import ctypes
import importlib.util
import json
import struct
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / 'teknik'))
import Application
import Graph
import LabAudio
import RollingCapture
import UserEQ


class RuntimeChecks(unittest.TestCase):
    def test_manifests(self):
        LabAudio.integrity(ROOT)
        LabAudio.integrity(ROOT / 'teknik')

    def test_plugin_descriptor(self):
        library = ctypes.CDLL(str(ROOT / 'teknik/lib/linux-x86_64/libozix_limiter.so'))
        function = library.ladspa_descriptor
        function.argtypes = [ctypes.c_ulong]
        function.restype = ctypes.c_void_p
        self.assertTrue(function(0))
        self.assertFalse(function(1))

    def test_graph_contract(self):
        configuration = Graph.config('offline-headset')
        graph = json.loads(configuration.split('context.modules = ', 1)[1])[-1]['args']
        self.assertEqual(graph['capture.props']['audio.position'], ['FL','FR','FC','LFE','RL','RR','SL','SR'])
        self.assertEqual(graph['filter.graph']['outputs'], ['guardL:Out','guardR:Out'])
        convolvers = [n for n in graph['filter.graph']['nodes'] if n.get('label') == 'convolver']
        self.assertEqual(len(convolvers), 16)
        for node in convolvers:
            self.assertEqual(node['config']['gain'], 1.0)

    def test_eq_limits_and_silence_gain(self):
        self.assertEqual(UserEQ.compensation(UserEQ.defaults()), 0)
        for invalid in [float('nan'), float('inf'), -13, 1]:
            value = dict(UserEQ.defaults(), output_gain_db=invalid)
            with self.assertRaises(ValueError):
                UserEQ.validate(value)

    def test_ir_checksums(self):
        model = ROOT / 'teknik/model'
        contract = json.loads((model / 'channel-contract.json').read_text())
        for row in contract['channels_by_index']:
            file = model / row['ir_file']
            self.assertEqual(LabAudio.sha(file), row['ir_sha256'])
            fmt, (_, count) = LabAudio.wav_info(file)
            self.assertEqual(fmt['channels'], 2)
            self.assertEqual(count // fmt['align'], 16384)

    def test_profile_save_failure_preserves_document(self):
        with tempfile.TemporaryDirectory() as temporary:
            document = {'schema': 4, 'current': UserEQ.defaults(),
                        'presets': {str(i): UserEQ.defaults() for i in range(30)}}
            original = copy.deepcopy(document)
            filename = Path(temporary) / 'settings.json'
            UserEQ.save(filename, document)
            app = SimpleNamespace(document=document, path=filename,
                    simpledialog=Mock(), messagebox=Mock(), root=None,
                    value=UserEQ.defaults, refresh_profiles=Mock(), selection=Mock(), status=Mock())
            app.simpledialog.askstring.return_value = 'Extra'
            Application.Application.save_preset(app)
            self.assertEqual(app.document, original)
            self.assertEqual(UserEQ.load(filename), original)
            app.messagebox.showerror.assert_called_once()

    def test_retrospective_recording_requires_save_request(self):
        for mode in ('eq-change', 'route-error', 'cancel', 'save'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temporary:
                base = Path(temporary)
                (base / 'sessions/fake').mkdir(parents=True)
                trigger = base / 'trigger.json'
                if mode == 'save':
                    trigger.write_text('{"save": true}')
                engine = {'status': 'ready', 'physical_target': 'fake', 'eq_applied': {'version': 1}}
                if mode == 'eq-change':
                    final = dict(engine, eq_applied={'version': 2})
                elif mode == 'route-error':
                    final = RuntimeError('Audio route disappeared')
                elif mode == 'cancel':
                    final = KeyboardInterrupt()
                else:
                    final = engine
                process = SimpleNamespace(stdout=None, stderr=None)
                device = SimpleNamespace(snapshot=lambda: {'sinks': [{'name': 'fake'}]}, incarnation=lambda _: 42)
                def pump(process, channels, seconds):
                    ring = RollingCapture.FrameRing(channels, seconds)
                    ring.append(struct.pack('<f', 0.01) * channels * 80)
                    return SimpleNamespace(ring=ring, errors=[], stderr=b'', done=False, start=lambda: None)
                names = dict(ROOT=base, RETURN_DELAY=0, integrity=lambda: None, Device=device,
                        game_routes=lambda *a, **k: [{'corked': False}],
                        validate_sources=lambda *a: [({'name': 'virtual'}, 8), ({'name': 'physical'}, 2)],
                        capture_routes=lambda *a: True, AudioPump=pump, stop_all=lambda *a: None,
                        foreign_audio=lambda *a: [], volumes=lambda *a: {},
                        native_extra_audio=lambda *a: [],
                        NativeRoutes=SimpleNamespace(snapshot=lambda *a: {}),
                        session_state=Mock(side_effect=[engine, engine, engine, final]))
                with patch.multiple(RollingCapture, **names), \
                     patch.object(RollingCapture.shutil, 'which', return_value=True), \
                     patch.object(RollingCapture.subprocess, 'Popen', return_value=process):
                    code = RollingCapture.main(['--session', str(base / 'sessions/fake'),
                           '--state', str(base / 'state.json'), '--trigger', str(trigger)])
                archive = next((base / 'sessions').glob('*.zip'))
                with zipfile.ZipFile(archive) as bundle:
                    audio = [p for p in bundle.namelist() if p.endswith('.wav')]
                    self.assertEqual(len(audio), 2 if mode == 'save' else 0)
                    summary = json.loads(bundle.read(archive.stem + '/summary.json'))
                    self.assertEqual(summary['completed'], mode == 'save')
                self.assertEqual(len(list((base/'sessions').rglob('*.wav'))), 2 if mode == 'save' else 0)
                self.assertEqual(code, 0 if mode in ('cancel','save') else 1)


if __name__ == '__main__':
    unittest.main()
