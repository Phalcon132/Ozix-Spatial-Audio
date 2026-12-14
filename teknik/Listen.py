#!/usr/bin/env python3
"""Temporary listening sink. Rebinds only its own output; never writes default, PCM or volume settings."""
from pathlib import Path
import argparse,datetime,json,os,shutil,signal,subprocess,sys,time,zipfile
from LabAudio import ROOT,integrity,writej
from Graph import SINK,OUTPUT,CHANNEL_MAP,config
import Device,UserEQ,EQControl,NativeRoutes,OutputGuard,OutputRouting

def now():return datetime.datetime.now().astimezone().isoformat()
def stop(process):
    if process is not None and process.poll() is None:
        process.terminate()
        try:process.wait(timeout=4)
        except subprocess.TimeoutExpired:process.kill();process.wait(timeout=4)

def at_most_unity(row):
    values=row.get('volume',{})
    return bool(values) and all(0<=v.get('value',-1)<=65536 for v in values.values())

class RouteError(RuntimeError):
    def __init__(self,code,message,expected=None,observed=None):
        super().__init__(message)
        self.details={'code':code,'message':message,'expected':expected,'observed':observed}

def check_routes(data,target,require_output=True):
    physical=[s for s in data['sinks'] if s['name']==target]
    virtual=[s for s in data['sinks'] if s['name']==SINK]
    if len(physical)!=1:raise RouteError('physical_missing','Fiziksel BlackShark bağlantısı bulunamadı.',1,len(physical))
    if len(virtual)!=1:raise RouteError('virtual_missing','Geçici dinleme çıkışı henüz hazır değil.',1,len(virtual))
    if virtual[0].get('channel_map')!=CHANNEL_MAP:
        raise RouteError('virtual_format','Geçici çıkışın 7.1 kanal sırası beklenenle uyuşmuyor.',CHANNEL_MAP,virtual[0].get('channel_map'))
    for label,row in [('physical',physical[0]),('virtual',virtual[0])]:
        if not at_most_unity(row):raise RouteError(label+'_volume','Çıkış %100 üzerinde veya seviyesi okunamıyor: '+label,'0..65536',row.get('volume'))
    outputs=[f for f in data['sink-inputs'] if f.get('properties',{}).get('node.name')==OUTPUT]
    if not outputs and not require_output:return {'output_verified':False,'applications':[]}
    if len(outputs)!=1:raise RouteError('output_count','Filtre çıkış akışı sayısı beklenenle uyuşmuyor.',1,len(outputs))
    output=outputs[0]
    if output['sink']!=physical[0]['index']:
        actual=next((s['name'] for s in data['sinks'] if s['index']==output['sink']),'unknown')
        message=('Filtre çıkışı Easy Effects sanal aygıtına yönlendirilmiş: '+actual if actual=='easyeffects_sink' else 'Filtre fiziksel BlackShark yerine başka çıkışa bağlı: '+actual)
        error=RouteError('output_target',message,physical[0]['index'],output['sink'])
        error.details['actual_sink_name']=actual;error.details['expected_sink_name']=target
        raise error
    if output.get('channel_map')!='front-left,front-right':
        raise RouteError('output_format','Filtre çıkışının stereo kanal sırası uyuşmuyor.','front-left,front-right',output.get('channel_map'))
    if not output.get('volume'):
        raise RouteError('output_volume_unknown','Filtre çıkışının ses seviyesi henüz okunamıyor.','65536 per channel',output.get('volume'))
    if any(v.get('value')!=65536 for v in output['volume'].values()):
        raise RouteError('output_volume','Filtre çıkış seviyesi beklenen %100 değerinde değil. Ayar değiştirilmedi.','65536 per channel',output['volume'])
    if output.get('mute',False):
        raise RouteError('output_muted','Filtre çıkış akışı sessizde. Ayar değiştirilmedi.',False,True)
    apps=[]
    for f in data['sink-inputs']:
        if f['sink']==virtual[0]['index']:
            if not at_most_unity(f):raise RouteError('application_volume','Prototipe gelen bir uygulama %100 üzerinde veya seviyesi okunamıyor.','0..65536',f.get('volume'))
            props=f.get('properties',{})
            apps.append({'index':f['index'],'name':props.get('application.name',props.get('node.name','uygulama')),'channel_map':f.get('channel_map'),'corked':f.get('corked'),'mute':f.get('mute'),'volume':f.get('volume')})
    return {'output_verified':True,'applications':apps,'virtual_muted':virtual[0].get('mute'),'physical_muted':physical[0].get('mute'),'output_volume':output['volume']}

def wait_for_startup(prototype,warmup,target,report,save,folder,timeout=10):
    # Only digital zeros are sent during startup. Final requirements stay strict.
    # Require two successful observations separated by >=0.2 seconds.
    pending={'virtual_missing','virtual_format','output_count','output_target','output_format','output_volume_unknown','output_volume','output_muted'}
    deadline=time.monotonic()+timeout;stable=0;last_problem=None
    with (folder/'startup-routing.jsonl').open('x',encoding='utf-8') as log:
        while True:
            if prototype.poll() is not None:raise RuntimeError('Filtre başlangıç kontrolünde durdu; filter.log dosyasına bak.')
            report['last_snapshot']=Device.snapshot();save()
            try:
                route=check_routes(report['last_snapshot'],target)
                stable+=1;last_problem=None
                observation={'time':now(),'route':route,'consecutive_valid':stable}
            except RouteError as error:
                if error.details['code'] not in pending:raise
                stable=0;last_problem=error
                report['startup_last_problem']=error.details
                observation={'time':now(),'problem':error.details}
            log.write(json.dumps(observation,ensure_ascii=False)+'\n');log.flush();save()
            if stable>=2:
                stop(warmup)
                return route
            if warmup.poll() is not None:
                raise RuntimeError('Sessiz başlangıç akışı bağlantı doğrulanmadan bitti; startup.log ve session.json dosyalarına bak.')
            if time.monotonic()>=deadline:
                if last_problem is not None:raise last_problem
                raise RuntimeError('Başlangıç bağlantısı süre içinde kararlı hale gelmedi.')
            time.sleep(.2)

def main(argv=None):
    parser=argparse.ArgumentParser(description='Geçici BlackShark dinleme çıkışı')
    parser.add_argument('--check-files',action='store_true',help='Yalnız paket dosyalarını doğrula; Windows da desteklenir')
    parser.add_argument('--check-only',action='store_true',help='Linux araç ve aygıt kontrolü; filtre veya oynatım başlatma')
    parser.add_argument('--settings',type=Path,default=None)
    parser.add_argument('--request',type=Path,default=None)
    parser.add_argument('--state',type=Path,default=None)
    parser.add_argument("--music-candidate",action="store_true")
    args=parser.parse_args(argv)
    processing="music" if args.music_candidate else "classic"
    folder=ROOT/'sessions'/('listen-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    folder.mkdir(parents=True)
    report={'started_at':now(),'status':'preflight','platform':sys.platform,'launcher_revision':8,'stage':'preflight','audio_settings_written':False,'system_audio_settings_written':False,'owned_filter_eq':True,'audio_recorded':False,'fixed_output_gain_db':0,'guard':'80-sample ring look-ahead, shared attack/release gain, final .95 ceiling; 79-sample added delay; not true-peak limiting','log_directory':str(folder)}
    children=[];handles=[];prototype=None;code=1
    def save():
        writej(folder/'session.json',report)
        if args.state:
            UserEQ.atomic_json(args.state,{k:report[k] for k in ['status','stage','log_directory','eq_request_id','eq_error','eq_applied','error','exit_code','connection_message','physical_mode'] if k in report})
    def launch(command,label,stdin=None):
        log=(folder/(label+'.log')).open('xb');handles.append(log)
        process=subprocess.Popen(command,stdin=stdin,stdout=log,stderr=log)
        children.append(process);return process
    save()
    try:
        integrity()
        if args.check_files:
            report['status']='files_verified';print('Paket dosyaları doğrulandı. Ses başlatılmadı.');code=0;return code
        if sys.platform!='linux':raise RuntimeError('Listen.py Debian/Fedora terminalinde çalıştırılmalı. Burada yalnız --check-files kullanılabilir.')
        for command in ['pipewire','pactl','pacat','pw-dump','pw-cli','pw-metadata']:
            if not shutil.which(command):raise RuntimeError(command+' bulunamadı. Hiçbir paket kurulmadı.')
        if 'PipeWire' not in Device.run(['pactl','info']):raise RuntimeError('PipeWire ses sunucusu gerekli.')
        before=Device.snapshot();target=Device.physical(before);report['before']=before
        report['physical_mode']=Device.PRODUCTS[Device.usb_product(target)]
        report['physical_target']=target['name'];report['pipewire_version']=Device.run(['pipewire','--version'])
        if not at_most_unity(target):raise RuntimeError('Fiziksel çıkış %100 üzerinde veya seviyesi okunamıyor.')
        if any(s['name'] in [SINK,'blackshark.spatial.basscandidate','blackshark.spatial.listening','blackshark.spatial.compare','blackshark.calibration.check','blackshark.thxlab'] for s in before['sinks']):
            raise RuntimeError('Açık prototipi önce kendi terminalinde Ctrl+C ile kapat. İkinci kopya başlatılmadı.')
        if args.check_only:
            report['status']='preflight_verified';print('Paket, araçlar ve BlackShark hazır. Filtre veya ses başlatılmadı.');code=0;return code
        OutputGuard.check_backend(processing)
        report['stage']='filter_start';save()
        setting=UserEQ.load(args.settings)['current'] if args.settings else UserEQ.defaults()
        report['processing_mode']=processing
        if processing=='music':report['guard']='experimental stereo Music limiter; 222-frame processing delay; .92 sample ceiling'
        report['initial_eq']=setting
        report['output_gain_db']=setting['output_gain_db']
        report['effective_output_gain_db']=setting['output_gain_db']
        report['center_calibration_delta_db']=4 if setting['center_reference'] else 0
        cfg=folder/'filter.conf';cfg.write_text(config(target['name'],setting,processing),encoding='utf-8')
        prototype=launch(['pipewire','-c',str(cfg)],'filter')
        deadline=time.monotonic()+15
        while True:
            if prototype.poll() is not None:raise RuntimeError('Filtre başlatılamadı; filter.log dosyasına bak.')
            if any(s['name']==SINK for s in Device.listing('sinks')):break
            if time.monotonic()>deadline:raise RuntimeError('Geçici çıkış 15 saniyede oluşmadı.')
            time.sleep(.2)
        # Twelve seconds of digital zeros keep negotiation active, stopped once ready.
        # No reference sound, music or microphone is recorded or played here.
        silent=folder/'startup-silence.f32le';silent.write_bytes(bytes(12*48000*8*4))
        handle=silent.open('rb');handles.append(handle)
        command=['pacat','--playback','--raw','--format=float32le','--rate=48000','--channels=8','--channel-map='+CHANNEL_MAP,'--no-remix','--no-remap','--device='+SINK,'--volume=65536','--client-name=BlackSharkListeningPreflight']
        warmup=launch(command,'startup',handle)
        report['stage']='startup_route';save()
        route=wait_for_startup(prototype,warmup,target['name'],report,save,folder)
        handle.close();silent.unlink()
        # Confirm the EQ parameter interface on this owned filter, even for flat.
        report['eq_applied']=EQControl.apply(SINK,prototype.pid,setting,processing)
        report['audio_settings_written']=True
        report['eq_request_id']=0
        report['status']='ready';report['stage']='listening';report['ready_at']=now();report['startup_route']=route;save()
        print('\nHAZIR: Ozix Spatial Audio',flush=True)
        print('Bu terminal açık kalsın. Sistem ses ayarlarında dinleyeceğin uygulamayı bu çıkışa yönlendir.',flush=True)
        print('Önce rahat bir seviyede müzikle başla. EasyEffects/VSM ve başka uzamsal işlem kapalı olsun.',flush=True)
        print('Genel ses seviyesini penceredeki Çıkış seviyesi ayarından değiştirebilirsin.',flush=True)
        print('Bitirirken oynatımı durdur, fiziksel BlackShark çıkışını seç, sonra burada Ctrl+C yap.',flush=True)
        print('Durum kayıtları: '+str(folder),flush=True)
        last=None;last_request=0;native_at=0.;native_last=None
        with (folder/'routing.jsonl').open('x',encoding='utf-8') as routing:
            while True:
                if prototype.poll() is not None:raise RuntimeError('Dinleme filtresi beklenmedik biçimde durdu; filter.log korundu.')
                if args.request and args.request.exists():
                    try:
                        if args.request.stat().st_size>8192:raise ValueError('EQ isteği çok büyük.')
                        request=json.loads(args.request.read_text(encoding='utf-8'))
                        identifier=request['id']
                        if type(identifier) is not int or not 1<=identifier<2**53:raise ValueError('EQ istek kimliği geçersiz.')
                        if identifier!=last_request:
                            last_request=identifier
                            setting=UserEQ.validate(request['settings'])
                            applied=EQControl.apply(SINK,prototype.pid,setting,processing)
                            report.update(eq_applied=applied,eq_request_id=identifier,eq_error=None,center_calibration_delta_db=4 if setting['center_reference'] else 0,
                                          output_gain_db=setting['output_gain_db'],effective_output_gain_db=setting['output_gain_db'])
                            with (folder/'eq-changes.jsonl').open('a',encoding='utf-8') as log:
                                log.write(json.dumps({'time':now(),'id':identifier,'settings':setting,'verified':applied},ensure_ascii=False)+'\n')
                    except Exception as error:
                        report['eq_error']=str(error);report['eq_request_failed']=last_request
                    save()
                if time.monotonic()>=native_at:
                    native_at=time.monotonic()+6
                    try:
                        native=NativeRoutes.snapshot(SINK)
                    except Exception as error:
                        native={'error':str(error)}
                    report['native_route_observed_at']=now()
                    encoded=json.dumps(native,ensure_ascii=False,sort_keys=True)
                    if encoded!=native_last:
                        with (folder/'native-routing.jsonl').open('a',encoding='utf-8') as log:
                            log.write(json.dumps({'time':now(),'route':native},ensure_ascii=False)+'\n')
                        native_last=encoded
                    report['last_native_route']=native
                data=Device.snapshot();report['last_snapshot']=data;save()
                data,target,route=OutputRouting.follow(data,target,prototype,report,save,check_routes,now)
                report['last_snapshot']=data
                sample={'time':now(),'default_sink':data['default_sink'],'route':route}
                routing.write(json.dumps(sample,ensure_ascii=False)+'\n');routing.flush()
                report['last_route']=sample;save()
                visible=[a['name']+' ['+str(a['channel_map'])+']' for a in route['applications'] if a['name']!='BlackSharkListeningPreflight']
                state=(tuple(visible),route['virtual_muted'],route['physical_muted'])
                if state!=last:
                    print('Prototipe bağlı: '+(', '.join(visible) if visible else 'henüz uygulama yok; ses ayarlarından yönlendir.'),flush=True)
                    if route['virtual_muted'] or route['physical_muted']:print('Çıkışlardan biri sessizde; ayarlar değiştirilmedi.',flush=True)
                    last=state
                time.sleep(3)
    except KeyboardInterrupt:
        report['status']='stopped_by_user';code=0
    except Exception as error:
        report['status']='error';report['error']=str(error)
        if isinstance(error,RouteError):report['route_error']=error.details
        save()
        # Preserve the native graph before cleanup if the optional tool exists.
        if sys.platform=='linux' and prototype is not None and prototype.poll() is None and shutil.which('pw-dump'):
            try:
                native=Device.run(['pw-dump']);json.loads(native)
                (folder/'native-pipewire.json').write_text(native,encoding='utf-8')
            except Exception as native_error:report['native_read_error']=str(native_error)
        print('HATA: '+str(error),file=sys.stderr,flush=True)
        if isinstance(error,RouteError):
            print('Kontrol: '+error.details['code']+'; beklenen='+str(error.details['expected'])+'; görülen='+str(error.details['observed']),file=sys.stderr,flush=True)
    finally:
        for process in reversed(children):stop(process)
        for handle in handles:
            if not handle.closed:handle.close()
        silent=folder/'startup-silence.f32le'
        if silent.exists():silent.unlink()
        if sys.platform=='linux':
            try:report['after_cleanup']=Device.snapshot()
            except Exception as error:report['cleanup_read_error']=str(error)
        report['ended_at']=now();report['exit_code']=code;save()
        print('Durum kaydı: '+str(folder/'session.json'),flush=True)
        try:
            archive=folder.with_suffix('.zip')
            with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED) as bundle:
                for path in folder.iterdir():
                    if path.is_file():bundle.write(path,folder.name+'/'+path.name)
            print('Paylaşılacak oturum ZIP: '+str(archive),flush=True)
        except Exception as archive_error:
            report['archive_error']=str(archive_error);save()
    return code

if __name__=='__main__':
    def interrupted(signum,frame):raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,interrupted)
    sys.exit(main())
