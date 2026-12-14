"""Capture both render monitors while replaying the exact reference through VLC."""
from pathlib import Path
import argparse,datetime,json,os,shutil,signal,subprocess,sys,time,zipfile
from LabAudio import ROOT,integrity,writej,wrap,sha
from Graph import SINK,CHANNEL_MAP
from Listen import check_routes,stop
import Device,UserEQ

STEREO='front-left,front-right'
ROCK='8 4.8 -5.6 -8 -3.2 4 8.8 11.2 11.2 11.2'

def session_state(path):
    # Listen writes its large diagnostic snapshot directly; tolerate a read
    # overlapping that write, without accepting a partial settings document.
    for attempt in range(5):
        try:return json.loads(path.read_text(encoding='utf-8-sig'))
        except json.JSONDecodeError:
            time.sleep(.05)
    raise RuntimeError('Dinleme oturumu durumu okunamadı.')

def player_command():
    return ['vlc','--no-one-instance','--aout=pulse','--no-video','--no-loop','--no-repeat',
        '--start-time=0','--stop-time=20','--play-and-pause','--audio-filter=equalizer',
        '--equalizer-preset=rock','--equalizer-bands='+ROCK,'--equalizer-preamp=5',
        '--no-equalizer-2pass','--equalizer-vlcfreqs',str(ROOT/'reference-music.wav')]

def validate_sources(data,target):
    result=[]
    for name,channels in [(SINK,8),(target,2)]:
        sinks=[s for s in data['sinks'] if s['name']==name]
        if len(sinks)!=1:raise RuntimeError('Ölçüm çıkışı bulunamadı: '+name)
        sink=sinks[0];sources=[s for s in data['sources'] if s['name']==sink.get('monitor_source')]
        if len(sources)!=1:raise RuntimeError('Çıkışın monitor kaynağı bulunamadı.')
        source=sources[0]
        if source.get('monitor_of_sink') is not None and str(source['monitor_of_sink'])!=str(sink['index']):raise RuntimeError('Kayıt kaynağı çıkış monitorü olarak doğrulanamadı.')
        if not Device.unity(source):raise RuntimeError('Monitor kayıt seviyesi %100 ve sessizden çıkmış olmalı. Ayar değiştirilmedi.')
        if source.get('channel_map')!=(CHANNEL_MAP if channels==8 else STEREO):raise RuntimeError('Monitor kanal sırası uyuşmuyor.')
        result.append((source,channels))
    return result

def capture_routes(data,items,initialize=False):
    pending=False
    for item in items:
        flows=[f for f in data['source-outputs'] if f.get('properties',{}).get('application.name')==item['client']]
        if len(flows)!=1:
            if initialize:pending=True;continue
            raise RuntimeError('Ölçüm kayıt akışı kayboldu.')
        flow=flows[0]
        if str(flow.get('properties',{}).get('application.process.id'))!=str(item['process'].pid):
            raise RuntimeError('Kayıt akışının süreç kimliği uyuşmuyor.')
        if flow['source']==4294967295 and initialize:pending=True;continue
        if flow['source']!=item['source']['index']:raise RuntimeError('Kayıt akışı başka kaynağa bağlandı.')
        if flow.get('channel_map')!=item['mapping']:raise RuntimeError('Kayıt kanal sırası değişti.')
        if not Device.unity(flow):
            if not initialize:raise RuntimeError('Kayıt akışı seviyesi doğrulanamadı.')
            if item.get('unity_requested'):pending=True;continue
            Device.run(['pactl','set-source-output-volume',str(flow['index'])]+['65536']*item['channels'])
            item['unity_requested']=True;pending=True
        if item['process'].poll() is not None:raise RuntimeError('Kayıt süreci durdu.')
    return not pending

def main(argv=None):
    parser=argparse.ArgumentParser();parser.add_argument('--session',type=Path,required=True);parser.add_argument('--state',type=Path,required=True)
    args=parser.parse_args(argv);folder=ROOT/'sessions'/('measure-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    folder.mkdir(parents=True);report={'completed':False,'microphone_recorded':False,'playback_seconds':20,
        'source_sha256':sha(ROOT/'reference-music.wav'),'VLC_EQ':'Rock, preamp+5dB, one pass',
        'limits':['Monitor loopback, acoustic distortion not measured.','No recorder packet timestamps; inspect waveforms and stderr for continuity.',
            'Monitor is the negotiated eight-channel sink input, which may include channel mixing.']}
    children=[];handles=[];items=[];code=1
    def status(message):
        UserEQ.atomic_json(args.state,{'message':message,'folder':str(folder)})
    def snapshot():
        data=Device.snapshot();check_routes(data,report['physical_target']);validate_sources(data,report['physical_target'])
        with (folder/'snapshots.jsonl').open('a',encoding='utf-8') as log:log.write(json.dumps(data,ensure_ascii=False)+'\n')
        return data
    try:
        integrity()
        if sys.platform!='linux':raise RuntimeError('Bu ölçüm Linux üzerinde çalışır.')
        session=args.session.resolve()
        if not session.is_relative_to((ROOT/'sessions').resolve()):raise RuntimeError('Dinleme oturumu yolu geçersiz.')
        engine=session_state(session/'session.json')
        if engine['status']!='ready':raise RuntimeError('Önce Ozix dinleme çıkışını başlat.')
        report['engine_session']=str(session);report['physical_target']=engine['physical_target'];report['engine_settings']=engine
        if not all(shutil.which(tool) for tool in ['vlc','parec','pactl']):raise RuntimeError('VLC, parec ve pactl gerekli.')
        data=snapshot()
        if data['default_sink']!=SINK:raise RuntimeError('Ölçümden önce masaüstü çıkışında Ozix Spatial Audio seçili olmalı.')
        if any(not a.get('corked',True) and not a.get('mute',False) for a in check_routes(data,report['physical_target'])['applications']):
            raise RuntimeError('Önce açık müzik oynatımını duraklat. Parçayı ölçüm kendisi başlatacak.')
        sources=validate_sources(data,report['physical_target']);status('Ölçüm hazırlanıyor…')
        for label,(source,channels) in zip(['input','output'],sources):
            raw=folder/(label+'.f32le');handle=raw.open('xb');handles.append(handle)
            log=(folder/(label+'.stderr')).open('xb');handles.append(log);client='OzixMeasure-'+folder.name+'-'+label
            mapping=CHANNEL_MAP if channels==8 else STEREO
            command=['parec','--record','--raw','--format=float32le','--rate=48000','--channels='+str(channels),
                '--channel-map='+mapping,'--no-remix','--no-remap','--device='+source['name'],
                '--latency-msec=100','--process-time-msec=10','--property=node.dont-move=true','--client-name='+client]
            process=subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=handle,stderr=log);children.append(process)
            items.append({'label':label,'raw':raw,'handle':handle,'process':process,'channels':channels,'mapping':mapping,'client':client,'source':source})
            report.setdefault('commands',{})[label]=command
        deadline=time.monotonic()+8
        while not capture_routes(snapshot(),items,True):
            if time.monotonic()>deadline:raise RuntimeError('İki monitor kaydı süre içinde hazır olamadı.')
            time.sleep(.2)
        environment=dict(os.environ,PULSE_SINK=SINK)
        log=(folder/'vlc.log').open('xb');handles.append(log)
        player=subprocess.Popen(player_command(),env=environment,stdin=subprocess.DEVNULL,stdout=log,stderr=log);children.append(player)
        report['commands']['player']=player_command();report['player_pid']=player.pid
        status('20 saniyelik müzik ölçümü sürüyor. Ayarları sabit tut.')
        seen=False;deadline=time.monotonic()+24;initial_levels=[(s['name'],s['volume']) for s in data['sinks'] if s['name'] in (SINK,report['physical_target'])]
        while time.monotonic()<deadline:
            data=snapshot();capture_routes(data,items)
            current=session_state(session/'session.json')
            if current.get('eq_applied')!=engine.get('eq_applied'):raise RuntimeError('Ölçüm sırasında EQ ayarı değişti; kayıt korundu.')
            if [(s['name'],s['volume']) for s in data['sinks'] if s['name'] in (SINK,report['physical_target'])]!=initial_levels:
                raise RuntimeError('Ölçüm sırasında çıkış ses seviyesi değişti; kayıt korundu.')
            flows=[f for f in data['sink-inputs'] if str(f.get('properties',{}).get('application.process.id'))==str(player.pid)]
            if any(f['sink']!=next(s['index'] for s in data['sinks'] if s['name']==SINK) for f in flows):
                raise RuntimeError('Ölçüm VLC oynatımı Ozix yerine başka çıkışa gitti.')
            seen=seen or any(not f.get('corked',True) and not f.get('mute',False) for f in flows)
            time.sleep(.5)
        if not seen:raise RuntimeError('Ölçüm VLC ses akışı doğrulanamadı.')
        report['VLC_to_Ozix_verified']=True;report['completed']=True;code=0
    except (Exception,KeyboardInterrupt) as error:
        report['error']=str(error) or 'Ölçüm durduruldu.'
    finally:
        for process in reversed(children):stop(process)
        for handle in handles:
            if not handle.closed:handle.close()
        for item in items:
            try:
                if item['raw'].stat().st_size:
                    wav=folder/(item['label']+'.wav');frames=wrap(item['raw'],wav,item['channels'])
                    report.setdefault('waveforms',{})[item['label']]={'file':wav.name,'frames':frames,'channels':item['channels'],'sha256':sha(wav)}
                    if frames<20*48000 and report['completed']:
                        report['completed']=False;report['error']='Ses kaydı 20 saniyeden kısa.';code=1
                    item['raw'].unlink()
            except Exception as error:report['completed']=False;report.setdefault('file_errors',[]).append(str(error));code=1
        if report['completed'] and len(report.get('waveforms',{}))!=2:report['completed']=False;report['error']='İki ses dosyası oluşmadı.';code=1
        report['ended_at']=datetime.datetime.now().astimezone().isoformat();writej(folder/'summary.json',report)
        try:
            archive=folder.with_suffix('.zip')
            with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED,compresslevel=1) as z:
                for f in folder.iterdir():
                    if f.is_file():z.write(f,folder.name+'/'+f.name)
            message=('Ölçüm hazır: ' if report['completed'] else 'Ölçüm durdu: '+report.get('error','Dosya hatası')+' · ')+str(archive)
            UserEQ.atomic_json(args.state,{'message':message,'archive':str(archive),'completed':report['completed']})
        except Exception as error:status('Ölçüm dosyaları: '+str(folder)+' · '+str(error))
    return code

if __name__=='__main__':
    def interrupted(signum,frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,interrupted)
    sys.exit(main())
