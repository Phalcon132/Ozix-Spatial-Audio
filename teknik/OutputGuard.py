"""Stereo look-ahead limiter adapter and final numerical ceiling."""
import ctypes,platform,sys
from LabAudio import ROOT
CEILING=.95
PLUGIN=ROOT/'lib/linux-x86_64/libozix_limiter.so'

def check_backend(processing="classic"):
    if sys.platform!='linux':return
    if platform.machine().lower() not in ('x86_64','amd64'):
        raise RuntimeError('Bu ses eklentisi x86_64 Linux için hazırlandı.')
    try:
        library=ctypes.CDLL(str(PLUGIN.with_name("libozix_music_limiter.so") if processing=="music" else PLUGIN))
        function=library.ladspa_descriptor
        function.argtypes=[ctypes.c_ulong];function.restype=ctypes.c_void_p
        if not function(0) or function(1):raise RuntimeError('LADSPA descriptor uyuşmuyor.')
    except (OSError,AttributeError) as error:
        raise RuntimeError('Ozix ses eklentisi yüklenemedi: '+str(error)) from error

def append(graph,signals,processing="classic"):
    graph['nodes'].append({'type':'ladspa','name':'ozixLimiter',
        'plugin':str(PLUGIN.with_name('libozix_music_limiter.so') if processing=='music' else PLUGIN),'label':'ozix_music_limiter' if processing=='music' else 'ozix_stereo_limiter'})
    for ear,signal,port in zip(['L','R'],signals,['Left','Right']):
        graph['links'].append({'output':signal,'input':'ozixLimiter:'+port+' Input'})
        graph['nodes'].append({'type':'builtin','name':'guard'+ear,'label':'clamp',
            'control':{'Min':-CEILING,'Max':CEILING}})
        graph['links'].append({'output':'ozixLimiter:'+port+' Output','input':'guard'+ear+':In'})
    graph['outputs']=['guardL:Out','guardR:Out']
