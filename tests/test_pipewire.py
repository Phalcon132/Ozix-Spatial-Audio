"""Load both graphs into an isolated PipeWire core with no device manager or sound output."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'teknik'))
import EQControl
import Graph
import MusicEQ
import UserEQ


@unittest.skipUnless(os.environ.get('OZIX_TEST_PIPEWIRE')=='1','Isolated PipeWire integration is opt-in')
class PipeWireChecks(unittest.TestCase):
    def test_disconnected_graph_control_schema(self):
        self.assertTrue(shutil.which('pipewire'))
        with tempfile.TemporaryDirectory() as temp:
            runtime=Path(temp)
            runtime.chmod(0o700)
            environment=dict(os.environ,XDG_RUNTIME_DIR=temp,PIPEWIRE_RUNTIME_DIR=temp,PIPEWIRE_REMOTE='pipewire-0')
            with (runtime/'core.log').open('wb') as log:
                core=subprocess.Popen(['pipewire'],env=environment,stdout=log,stderr=log)
                try:
                    deadline=time.monotonic()+10
                    while not (runtime/'pipewire-0').exists():
                        if core.poll() is not None or time.monotonic()>deadline:
                            self.fail((runtime/'core.log').read_text(errors='replace')[-2000:])
                        time.sleep(.1)
                    for mode in ('classic','music'):
                        with self.subTest(mode=mode):
                            # No session manager, hardware monitor, player or capture runs.
                            # The output remains disconnected inside this private core.
                            path=runtime/(mode+'.conf')
                            setting=dict(UserEQ.defaults(),gains_db=[4,4,4,0,0,1,2,3,4,0])
                            path.write_text(Graph.config('ozix.test.disconnected',setting,mode))
                            with (runtime/(mode+'.log')).open('wb') as log:
                                engine=subprocess.Popen(['pipewire','-c',str(path)],env=environment,stdout=log,stderr=log)
                                try:
                                    deadline=time.monotonic()+10
                                    error=None
                                    while time.monotonic()<deadline:
                                        self.assertIsNone(engine.poll(),(runtime/(mode+'.log')).read_text(errors='replace'))
                                        try:
                                            with patch.dict(os.environ,environment):
                                                node=EQControl.owned_node(EQControl.snapshot(),Graph.SINK,engine.pid)
                                            wanted=(MusicEQ.controls if mode=='music' else UserEQ.controls)(setting)
                                            # Controls stay zero until format negotiation starts processing.
                                            # With no device or player, only the schema is observable.
                                            actual=EQControl.parameters(node)
                                            missing=set(wanted)-set(actual)
                                            if missing:raise RuntimeError('Missing controls: '+str(sorted(missing)))
                                            self.assertTrue(all(isinstance(actual[k],(int,float)) for k in wanted))
                                            break
                                        except RuntimeError as e:
                                            error=e
                                            time.sleep(.1)
                                    else:self.fail(str(error)+'\n'+(runtime/(mode+'.log')).read_text(errors='replace')[-2000:])
                                finally:
                                    engine.terminate();engine.wait(timeout=5)
                finally:
                    core.terminate();core.wait(timeout=5)
