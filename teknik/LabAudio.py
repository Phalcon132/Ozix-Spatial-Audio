#!/usr/bin/env python3
"""Small float32 WAV helpers; no audio-device access or third-party dependency."""
from pathlib import Path
import array,hashlib,json,math,shutil,struct,sys
ROOT=Path(__file__).resolve().parent
RATE=48000

def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(1048576),b''):h.update(b)
    return h.hexdigest()

def readj(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'))
def writej(path,data):Path(path).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

def wav_info(path):
    with Path(path).open('rb') as f:
        h=f.read(12)
        if h[:4]!=b'RIFF' or h[8:]!=b'WAVE':raise ValueError('RIFF/WAVE required')
        fmt=data=None
        while True:
            h=f.read(8)
            if not h:break
            if len(h)!=8:raise ValueError('Truncated WAV chunk')
            tag,size=struct.unpack('<4sI',h);pos=f.tell()
            if tag==b'fmt ':
                b=f.read(size);kind,channels,rate,_,align,bits=struct.unpack_from('<HHIIHH',b)
                if kind==65534:kind=struct.unpack_from('<H',b,24)[0]
                fmt={'kind':kind,'channels':channels,'rate':rate,'align':align,'bits':bits}
            elif tag==b'data':data=(pos,size)
            f.seek(pos+size+(size%2))
    if not fmt or not data or fmt['kind']!=3 or fmt['bits']!=32 or fmt['rate']!=RATE:raise ValueError('48 kHz float32 WAV required: '+str(path))
    if data[1]%fmt['align']:raise ValueError('Partial audio frame')
    return fmt,data

def load(path):
    fmt,(pos,size)=wav_info(path);a=array.array('f')
    with Path(path).open('rb') as f:f.seek(pos);a.frombytes(f.read(size))
    if sys.byteorder!='little':a.byteswap()
    return fmt['channels'],a

def wrap(raw,path,channels):
    size=Path(raw).stat().st_size
    if size%(4*channels):raise ValueError('Kayıtta eksik ses karesi var.')
    frames=size//(4*channels)
    with Path(path).open('xb') as f:
        f.write(b'RIFF'+struct.pack('<I',size+48)+b'WAVEfmt '+struct.pack('<IHHIIHH',16,3,channels,RATE,RATE*channels*4,channels*4,32)+b'fact'+struct.pack('<II',4,frames)+b'data'+struct.pack('<I',size))
        with Path(raw).open('rb') as source:shutil.copyfileobj(source,f)
    return frames

def integrity(root=ROOT):
    manifest=readj(root/'MANIFEST.json')
    for name,digest in manifest['files'].items():
        path=(root/name).resolve()
        if not path.is_relative_to(root.resolve()) or sha(path)!=digest:raise ValueError('Paket doğrulaması başarısız: '+name)
    return manifest

def compare(expected,actual,channels,offset,start,count):
    if start<0 or start+count>len(expected)//channels or start+offset<0 or start+offset+count>len(actual)//channels:raise ValueError('Comparison interval outside recording')
    squared=energy=0.;peak=0.
    for frame in range(start,start+count):
        for ch in range(channels):
            x=expected[frame*channels+ch];y=actual[(frame+offset)*channels+ch]
            if not math.isfinite(y):raise ValueError('Nonfinite capture')
            squared+=(x-y)**2;energy+=x*x;peak=max(peak,abs(y))
    if energy==0:raise ValueError('Empty expected signal')
    return {'relative_rms_error':math.sqrt(squared/energy),'captured_peak':peak,'frames':count}
