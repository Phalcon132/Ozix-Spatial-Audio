#!/usr/bin/env python3
import datetime,json,re,shutil,subprocess
from pathlib import Path
from Graph import SINK,OUTPUT,CHANNEL_MAP

def run(args,structured=False):
    p=subprocess.run(args,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=12)
    if p.returncode:raise RuntimeError(' '.join(args)+': '+p.stderr.strip())
    return json.loads(p.stdout) if structured else p.stdout

def listing(kind):return run(['pactl','-f','json','list',kind],True)

# These two USB identities were observed for the same serial-numbered headset.
PRODUCTS={'057d':'wireless','057c':'wired'}
STEREO='front-left,front-right'

class SelectionError(RuntimeError):
    def __init__(self,code,message):
        super().__init__(message);self.code=code

def usb_product(sink):
    p=sink.get('properties',{})
    if not sink.get('name','').startswith('alsa_output.'):return None
    vendor=str(p.get('device.vendor.id','')).lower().removeprefix('0x')
    product=str(p.get('device.product.id','')).lower().removeprefix('0x')
    match=re.search(r'usb1532:(057[cd])(?:\b|$)',str(p.get('alsa.components','')).lower())
    if vendor=='1532' and product in PRODUCTS:return product
    return match.group(1) if match else None

def headset_serial(sink):
    value=str(sink.get('properties',{}).get('device.serial',''))
    match=re.fullmatch(r'Razer_BlackShark_V3_X_(?:USB_)?(.+)',value)
    return match.group(1) if match else None

def incarnation(sink):
    return (sink['name'],str(sink['index']),str(sink.get('properties',{}).get('object.serial','')))

def physical(data=None,current=None):
    if data is None:
        data={'sinks':listing('sinks'),'default_sink':run(['pactl','get-default-sink']).strip()}
    candidates=[s for s in data['sinks'] if usb_product(s) and s.get('channel_map')==STEREO]
    if current is not None:
        serial=headset_serial(current)
        candidates=[s for s in candidates if (headset_serial(s)==serial if serial else s['name']==current['name'])]
    elif len({headset_serial(s) or s['name'] for s in candidates})>1:
        selected=[s for s in candidates if s['name']==data.get('default_sink')]
        if len(selected)==1:
            serial=headset_serial(selected[0])
            candidates=[s for s in candidates if (headset_serial(s)==serial if serial else s['name']==selected[0]['name'])]
        else:raise SelectionError('ambiguous','Birden fazla BlackShark var; önce kullanacağın kulaklığı ses ayarlarından seç.')
    if not candidates:raise SelectionError('missing','Fiziksel BlackShark stereo çıkışı bulunamadı (USB 1532:057d / 057c).')
    wired=[s for s in candidates if usb_product(s)=='057c']
    candidates=wired or candidates
    if len(candidates)!=1:raise SelectionError('ambiguous','BlackShark çıkışı tekil değil; ses ayarlarından stereo profilini kontrol et.')
    return candidates[0]

def monitor(sink):
    name=sink.get('monitor_source');name=name if isinstance(name,str) else sink['name']+'.monitor'
    rows=[s for s in listing('sources') if s['name']==name]
    if len(rows)!=1:raise RuntimeError('Kayıt kaynağı bulunamadı: '+name)
    return rows[0]

def unity(row):
    volumes=row.get('volume',{})
    return bool(volumes) and not row.get('mute',False) and all(v.get('value')==65536 for v in volumes.values())

def snapshot():
    data={k:listing(k) for k in ['sinks','sink-inputs','sources','source-outputs']}
    data['default_sink']=run(['pactl','get-default-sink']).strip();data['time']=datetime.datetime.now().astimezone().isoformat();data['alsa']=[]
    for path in Path('/proc/asound').glob('card*/usbid'):
        usb_id=path.read_text().strip().lower()
        if usb_id in {'1532:057d','1532:057c'}:
            item={'card':path.parent.name,'usb_id':usb_id}
            if shutil.which('amixer'):
                try:item['pcm']=run(['amixer','-c',path.parent.name[4:],'sget','PCM'])
                except Exception as e:item['pcm_error']=str(e)
            data['alsa'].append(item)
    return data

def stable_levels(before,current,physical_name):
    if before['default_sink']!=current['default_sink']:raise RuntimeError('Test sırasında varsayılan çıkış değişti.')
    initial=next(s for s in before['sinks'] if s['name']==physical_name);now=next(s for s in current['sinks'] if s['name']==physical_name)
    if initial['volume']!=now['volume'] or initial['mute']!=now['mute']:raise RuntimeError('Test sırasında fiziksel ses seviyesi değişti.')
    for row in current['sinks']:
        if row['name']==SINK and not unity(row):raise RuntimeError('Test çıkışının seviyesi %100 değil veya sessiz.')
    # PCM restoration is deferred by the user. Preserve its observed changes as
    # metadata; this test measures the digital monitor, not acoustic output.
    return {'pcm_metadata_changed':before.get('alsa')!=current.get('alsa')}

def routes(data,physical_sink,virtual_sink,input_monitor,physical_monitor,allowed_pids,require_player=True):
    own=set(str(v) for v in allowed_pids);flows=data['sink-inputs']
    player=[f for f in flows if f.get('properties',{}).get('application.name')=='THXLabCalibrationPlayer']
    if require_player:
        if len(player)!=1:raise RuntimeError('Tek test oynatımı doğrulanamadı.')
        f=player[0]
        if f['sink']!=virtual_sink['index'] or f.get('channel_map')!=CHANNEL_MAP or not unity(f):raise RuntimeError('Oynatım hedefi, kanal sırası veya akış seviyesi değişti.')
    output=[f for f in flows if f.get('properties',{}).get('node.name')==OUTPUT]
    if len(output)!=1 or output[0]['sink']!=physical_sink['index'] or not unity(output[0]):raise RuntimeError('Filtre fiziksel BlackShark çıkışına doğrudan bağlı değil veya seviyesi değişti.')
    # Native filter-chain output rows have no process.id on the user's recorded
    # PipeWire version. The unique, target/volume-verified output above is ours.
    foreign=[f for f in flows if f is not output[0] and not f.get('corked',True) and str(f.get('properties',{}).get('application.process.id','')) not in own]
    if foreign:raise RuntimeError('Test dışında ses çalan bir uygulama var.')
    expected={'THXLabCalibrationInput':(input_monitor['index'],8),'THXLabCalibrationPhysical':(physical_monitor['index'],2)}
    for selected in [input_monitor,physical_monitor]:
        sources=[s for s in data['sources'] if s['name']==selected['name']]
        if len(sources)!=1 or not unity(sources[0]):raise RuntimeError('Monitor kayıt kaynağının seviyesi değişti: '+selected['name'])
    for name,(source,channels) in expected.items():
        matches=[f for f in data['source-outputs'] if f.get('properties',{}).get('application.name')==name]
        mapping=CHANNEL_MAP if channels==8 else 'front-left,front-right'
        if len(matches)!=1 or matches[0]['source']!=source or matches[0].get('channel_map')!=mapping or not unity(matches[0]):raise RuntimeError('Kayıt hedefi, kanal sırası veya kayıt seviyesi değişti: '+name)
    return {'player_verified':require_player,'output_verified':True,'input_and_output_capture_verified':True}
