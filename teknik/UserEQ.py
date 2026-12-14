"""User controls and standard peaking EQ; no proprietary coefficients or I/O."""
import cmath,copy,json,math,os,shutil,tempfile
from pathlib import Path
FREQUENCIES=[31,63,125,250,500,1000,2000,4000,8000,16000]
Q=1.4

def defaults():return {'enabled':True,'gains_db':[0.]*10,'preamp_db':0.,'auto_headroom':True,'center_reference':True,'output_gain_db':0.}
def number(value,lo,hi):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not lo<=value<=hi:
        raise ValueError('EQ değeri geçersiz veya izin verilen aralığın dışında.')
    return float(value)
def validate(value):
    if not isinstance(value,dict) or set(value)!=set(defaults()):raise ValueError('EQ ayar biçimi geçersiz.')
    if any(type(value[k]) is not bool for k in ['enabled','auto_headroom','center_reference']):raise ValueError('EQ anahtarı geçersiz.')
    if not isinstance(value['gains_db'],list) or len(value['gains_db'])!=10:raise ValueError('On EQ bandı gerekli.')
    return {'enabled':value['enabled'],'gains_db':[number(v,-12,12) for v in value['gains_db']],
            'preamp_db':number(value['preamp_db'],-24,0),'auto_headroom':value['auto_headroom'],'center_reference':value['center_reference'],
            'output_gain_db':number(value['output_gain_db'],-12,0)}
def coefficients(hz,db,rate=48000):
    if db==0:return (1.,0.,0.,0.,0.)
    w=2*math.pi*hz/rate;a=10**(db/40);alpha=math.sin(w)/(2*Q);a0=1+alpha/a
    return ((1+alpha*a)/a0,-2*math.cos(w)/a0,(1-alpha*a)/a0,-2*math.cos(w)/a0,(1-alpha/a)/a0)
def response(hz,gains):
    z=cmath.exp(-2j*math.pi*hz/48000);h=1+0j
    for freq,db in zip(FREQUENCIES,gains):
        b0,b1,b2,a1,a2=coefficients(freq,db);h*=(b0+b1*z+b2*z*z)/(1+a1*z+a2*z*z)
    return h
def compensation(value):
    s=validate(value)
    if not s['enabled']:return 0.
    peak=0.
    if s['auto_headroom'] and any(v>0 for v in s['gains_db']):
        frequencies=[0.,24000.]+FREQUENCIES+[5*(4800**(i/2048)) for i in range(2049)]
        peak=max(0.,max(20*math.log10(abs(response(f,s['gains_db']))) for f in frequencies))
        # Small numerical reserve; this estimates EQ response, not total mix peak.
        peak=math.ceil((peak+.05)*10)/10
    return s['preamp_db']-peak
def controls(value):
    s=validate(value);gain=10**(compensation(s)/20)
    # Original FC FIR already includes +4 dB. This optional delta gives +8 total.
    out={'source2:Gain 1':10**(4/20) if s['center_reference'] else 1.}
    for ear in ['L','R']:
        out['output'+ear+':Gain 1']=10**(s['output_gain_db']/20)
        out['eqPre'+ear+':Gain 1']=gain
        for i,db in enumerate(s['gains_db']):out['eq'+ear+str(i)+':Gain']=db if s['enabled'] else 0.
    return out
def config_path():
    root=os.environ.get('XDG_CONFIG_HOME','')
    base=Path(root) if root and Path(root).is_absolute() else Path.home()/'.config'
    return base/'blackshark-spatial/settings-v4.json'
def load(path):
    path=Path(path)
    # Read old preferences on the first new-version launch; keep the old file
    # untouched so the archived previous application remains usable as well.
    if not path.exists() and path.name=='settings-v4.json':
        for name in ['settings-v3.json','settings-v2.json','settings.json']:
            if path.with_name(name).exists():path=path.with_name(name);break
    if not path.exists():return {'schema':4,'current':defaults(),'presets':{}}
    if path.stat().st_size>65536:raise ValueError('Ayar dosyası beklenenden büyük.')
    value=json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(value,dict) or value.get('schema') not in (1,2,3,4) or 'current' not in value or not isinstance(value.get('presets'),dict) or len(value['presets'])>30:raise ValueError('Ayar dosyası geçersiz.')
    def migrate(setting):
        if value['schema'] in (1,2):
            allowed=set(defaults())-{'output_gain_db'}
            if value['schema']==1:allowed-={'center_reference'}
            if not isinstance(setting,dict) or set(setting)!=allowed:raise ValueError('Eski ayar dosyası biçimi geçersiz.')
            setting=copy.deepcopy(setting);setting.setdefault('center_reference',True)
            setting['output_gain_db']=0.
        if value['schema']==3:
            if not isinstance(setting,dict) or set(setting)!=set(defaults()):raise ValueError('Eski ayar dosyası biçimi geçersiz.')
            number(setting['output_gain_db'],0,12)
            setting=dict(setting,output_gain_db=0.)
        setting=validate(setting)
        if value['schema']<4:
            setting['output_gain_db']=0.
        return setting
    presets={}
    for name,preset in value['presets'].items():presets[profile_name(name)]=migrate(preset)
    return {'schema':4,'current':migrate(value['current']),'presets':presets}
def profile_name(value):
    if not isinstance(value,str) or not 1<=len(value.strip())<=40 or any(ord(c)<32 for c in value):raise ValueError('Ayar adı 1–40 karakter olmalı.')
    return value.strip()
def atomic_json(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,temporary=tempfile.mkstemp(prefix='.'+path.name+'-',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8',newline='\n') as f:
            json.dump(value,f,ensure_ascii=False,allow_nan=False,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
        os.replace(temporary,path)
    finally:
        if os.path.exists(temporary):os.unlink(temporary)
def save(path,document):
    # Round-trip the document through the same validation before touching disk.
    current=validate(document['current']);presets={profile_name(k):validate(v) for k,v in document['presets'].items()}
    if len(presets)>30:raise ValueError('En fazla 30 kayıtlı ayar olabilir.')
    path=Path(path)
    backup=None
    if path.exists():
        try:
            load(path)
        except ValueError:
            # Preserve unreadable preferences before any replacement, including Start.
            # An I/O failure aborts saving and leaves the original in place.
            with path.open('rb') as source:
                fd,name=tempfile.mkstemp(prefix=path.name+'.okunamadi-',suffix='.bak',dir=path.parent)
                backup=Path(name)
                try:
                    with os.fdopen(fd,'wb') as target:
                        shutil.copyfileobj(source,target)
                        target.flush()
                        os.fsync(target.fileno())
                except Exception:
                    backup.unlink(missing_ok=True)
                    raise
    atomic_json(path,{'schema':4,'current':current,'presets':presets})
    return backup
