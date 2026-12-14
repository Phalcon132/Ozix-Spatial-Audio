"""Offline ABI, block continuity and configuration checks for the Music candidate."""
import ctypes as C
import math
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'teknik'))
import Graph
import MusicEQ
import UserEQ


class Descriptor(C.Structure):
    _fields_=[('id',C.c_ulong),('label',C.c_char_p),('properties',C.c_int),
              ('name',C.c_char_p),('maker',C.c_char_p),('copyright',C.c_char_p),
              ('count',C.c_ulong),('ports',C.c_void_p),('names',C.c_void_p),
              ('hints',C.c_void_p),('implementation',C.c_void_p),
              ('instantiate',C.CFUNCTYPE(C.c_void_p,C.c_void_p,C.c_ulong)),
              ('connect',C.CFUNCTYPE(None,C.c_void_p,C.c_ulong,C.POINTER(C.c_float))),
              ('activate',C.CFUNCTYPE(None,C.c_void_p)),
              ('run',C.CFUNCTYPE(None,C.c_void_p,C.c_ulong)),
              ('adding',C.c_void_p),('setgain',C.c_void_p),('deactivate',C.c_void_p),
              ('cleanup',C.CFUNCTYPE(None,C.c_void_p))]


class MusicChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path=Path(__file__).resolve().parents[1]/'teknik/lib/linux-x86_64/libozix_music_limiter.so'
        cls.library=C.CDLL(str(path))
        cls.library.ladspa_descriptor.argtypes=[C.c_ulong]
        cls.library.ladspa_descriptor.restype=C.POINTER(Descriptor)
        cls.descriptor=cls.library.ladspa_descriptor(0).contents

    def render(self, signal, blocks=(256,), in_place=False, reset=False):
        d=self.descriptor;handle=d.instantiate(None,48000)
        self.assertTrue(handle)
        result=[];pos=0;block=0
        try:
            if reset:
                arrays=[(C.c_float*512)(*([.7]*512)) for _ in range(4)]
                for port,a in enumerate(arrays):d.connect(handle,port,a)
                d.run(handle,512);d.activate(handle)
            while pos<len(signal):
                n=min(blocks[block%len(blocks)],len(signal)-pos);block+=1
                left=(C.c_float*n)(*[s[0] for s in signal[pos:pos+n]])
                right=(C.c_float*n)(*[s[1] for s in signal[pos:pos+n]])
                output=[left,right] if in_place else [(C.c_float*n)(),(C.c_float*n)()]
                for port,a in enumerate([left,right,*output]):d.connect(handle,port,a)
                d.run(handle,n)
                result.extend(zip(output[0],output[1]));pos+=n
            return result
        finally:d.cleanup(handle)

    def test_partition_in_place_and_reset(self):
        rng=random.Random(42)
        signal=[(rng.uniform(-2,2),rng.uniform(-2,2)) for _ in range(4096)]
        result=self.render(signal)
        self.assertEqual(result,self.render(signal,(1,7,64,127,511,1024)))
        self.assertEqual(result,self.render(signal,in_place=True))
        self.assertEqual(result,self.render(signal,reset=True))
        self.assertTrue(all(math.isfinite(v) and abs(v)<=.920001 for pair in result for v in pair))

    def test_silence_delay_and_unsupported_rate(self):
        self.assertFalse(self.descriptor.instantiate(None,44100))
        self.assertFalse(self.library.ladspa_descriptor(1))
        silent=self.render([(0,0)]*4096)
        self.assertTrue(all(pair==(0.,0.) for pair in silent))
        signal=[(.1,.1)]+[(0,0)]*512
        output=self.render(signal)
        self.assertEqual(next(i for i,s in enumerate(output) if s[0]),222)
        self.assertEqual(output[222],(C.c_float(.1).value,C.c_float(.1).value))

    def test_corrupt_input_recovers(self):
        for fault in [float('nan'),float('inf'),-float('inf'),3.402823e38]:
            with self.subTest(fault=fault):
                signal=[(fault,.1)]+[(0,.1)]*144000
                out=self.render(signal,(1024,))
                self.assertTrue(all(math.isfinite(v) and abs(v)<=.920001 for pair in out for v in pair))
                self.assertGreater(out[-1][1],.099)

    def test_candidate_graph_and_manual_attenuation(self):
        import json
        setting=dict(UserEQ.defaults(),preamp_db=-3,output_gain_db=-6)
        controls=MusicEQ.controls(setting)
        self.assertAlmostEqual(controls['eqPreL:Gain 1'],10**(-3/20))
        self.assertAlmostEqual(controls['outputL:Gain 1'],10**(-6/20))
        graph=json.loads(Graph.config('offline',setting,'music').split('context.modules = ',1)[1])[-1]['args']['filter.graph']
        limiter=next(n for n in graph['nodes'] if n['name']=='ozixLimiter')
        self.assertEqual(limiter['label'],'ozix_music_limiter')
        self.assertEqual(graph['outputs'],['outputL:Out','outputR:Out'])
        self.assertIn({'output':'guardL:Out','input':'outputL:In 1'},graph['links'])
        q=next(n for n in graph['nodes'] if n['name']=='eqL0')
        self.assertEqual(q['control']['Freq'],37)
        self.assertAlmostEqual(q['control']['Q'],MusicEQ.quality(37))
        with self.assertRaises(ValueError):Graph.config('offline',processing='unknown')
