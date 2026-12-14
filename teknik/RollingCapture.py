"""Bounded retrospective GW2 monitor recording; save only after the event."""
from pathlib import Path
from collections import deque
import argparse,datetime,json,math,shutil,signal,struct,subprocess,sys,threading,time,zipfile
from LabAudio import ROOT,integrity,writej,sha
from Graph import SINK,OUTPUT,CHANNEL_MAP
from Measure import session_state,validate_sources,capture_routes,STEREO
from GameCapture import game_routes,foreign_audio,volumes,waveform_stats
import Device,NativeRoutes,UserEQ

WINDOW_SECONDS=60
RETURN_DELAY=8
RATE=48000
FINALIZING=False

def now():return datetime.datetime.now().astimezone().isoformat()

class FrameRing:
    def __init__(self,channels,seconds=WINDOW_SECONDS,rate=RATE):
        self.channels=channels;self.rate=rate;self.frame_bytes=4*channels
        self.capacity=int(seconds*rate)*self.frame_bytes
        if self.capacity<=0:raise ValueError('Empty ring')
        self.parts=deque();self.tail=b'';self.size=0;self.total_frames=0;self.lock=threading.Lock()
    def append(self,chunk):
        with self.lock:
            block=self.tail+chunk;count=len(block)//self.frame_bytes*self.frame_bytes
            self.tail=block[count:];block=block[:count]
            if not block:return
            self.total_frames+=count//self.frame_bytes
            # Trim incoming data too: even one oversized read cannot defeat cap.
            if len(block)>=self.capacity:self.parts.clear();self.size=0;block=block[-self.capacity:]
            self.parts.append(block);self.size+=len(block)
            while self.size>self.capacity:
                extra=self.size-self.capacity;first=self.parts.popleft()
                if len(first)>extra:self.parts.appendleft(first[extra:]);self.size-=extra
                else:self.size-=len(first)
    @property
    def frames(self):
        with self.lock:return self.size//self.frame_bytes
    def write_wav(self,path):
        with self.lock:parts=list(self.parts);size=self.size
        frames=size//self.frame_bytes
        with path.open('xb') as f:
            f.write(b'RIFF'+struct.pack('<I',size+48)+b'WAVEfmt '+struct.pack('<IHHIIHH',16,3,self.channels,self.rate,self.rate*self.frame_bytes,self.frame_bytes,32)+b'fact'+struct.pack('<II',4,frames)+b'data'+struct.pack('<I',size))
            for block in parts:f.write(block)
        return frames
    def info(self):
        with self.lock:return {'retained_frames':self.size//self.frame_bytes,'received_frames':self.total_frames,
                                'capacity_bytes':self.capacity,'retained_bytes':self.size,'trailing_bytes':len(self.tail)}

class AudioPump:
    def __init__(self,process,channels,seconds=WINDOW_SECONDS):
        self.process=process;self.ring=FrameRing(channels,seconds);self.errors=[];self.stderr=bytearray();self.done=False
        self.audio=threading.Thread(target=self._audio,daemon=True);self.err=threading.Thread(target=self._stderr,daemon=True)
    def _audio(self):
        try:
            while True:
                chunk=self.process.stdout.read(4096*self.ring.frame_bytes)
                if not chunk:break
                self.ring.append(chunk)
        except Exception as error:self.errors.append(str(error))
        finally:self.done=True
    def _stderr(self):
        try:
            while True:
                block=self.process.stderr.read(4096)
                if not block:break
                self.stderr.extend(block)
                if len(self.stderr)>32768:del self.stderr[:-32768]
        except Exception as error:self.errors.append(str(error))
    def start(self):self.audio.start();self.err.start()
    def join(self):
        for thread in [self.audio,self.err]:thread.join(timeout=5)
        if self.audio.is_alive() or self.err.is_alive():self.errors.append('Kayıt okuma iş parçacığı sonlanmadı.')

def stop_all(items):
    # Ask both writers to finish before waiting on either, limiting end skew.
    for item in items:
        process=item['process']
        if process.poll() is None:
            try:process.terminate()
            except ProcessLookupError:pass
    for item in items:
        process=item['process']
        try:process.wait(timeout=4)
        except subprocess.TimeoutExpired:process.kill();process.wait(timeout=4)
    for item in items:item['pump'].join()

def native_extra_audio(native,target):
    result=[{'name':n.get('application') or n.get('name'),'node_id':n.get('id'),'object_serial':n.get('serial'),'destination':'virtual-input'}
            for n in native.get('direct_active_inputs',[]) if not ('guild wars 2' in str(n.get('application')).casefold() or 'guild wars 2' in str(n.get('name')).casefold())]
    physical={n['id'] for n in native.get('nodes',[]) if n.get('name')==target}
    bypass={link['output-node-id'] for link in native.get('links',[]) if link.get('input-node-id') in physical and link.get('state')=='active'}
    for node in native.get('nodes',[]):
        if node['id'] in bypass and node.get('name')!=OUTPUT:
            result.append({'name':node.get('application') or node.get('name'),'node_id':node['id'],'object_serial':node.get('serial'),'destination':'physical-output-bypass'})
    return result

def main(argv=None):
    global FINALIZING
    FINALIZING=False
    parser=argparse.ArgumentParser(description='GW2 son an kaydı; süre sınırı olmadan izle, duyduktan sonra kaydet')
    parser.add_argument('--session',type=Path,required=True);parser.add_argument('--state',type=Path,required=True)
    parser.add_argument('--trigger',type=Path,required=True);args=parser.parse_args(argv)
    folder=ROOT/'sessions'/('moment-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'));folder.mkdir(parents=True)
    report={'started_at':now(),'completed':False,'mode':'retrospective GW2 monitor capture','buffer_seconds':WINDOW_SECONDS,
            'microphone_recorded':False,'test_or_reference_played':False,'system_default_volume_PCM_written':False,
            'continuous_audio_written_to_disk':False,'maximum_combined_audio_buffer_bytes':WINDOW_SECONDS*RATE*4*10,
            'limits':['Digital monitor capture, not acoustic SPL.','Pipe arrival timestamps do not measure hardware latency.',
                      'Each monitor retains its own last60s; align the two waveforms before comparing.',
                      'Volume snapshots do not identify the exact sample of a knob change.']}
    items=[];observations=deque(maxlen=150);native_log=deque(maxlen=32);levels=deque(maxlen=150)
    code=1;save_audio=False;watch_start=None;last_status=None
    def status(message,can_save=False):
        nonlocal last_status
        value={'message':message,'folder':str(folder),'can_save':can_save}
        if value!=last_status:
            UserEQ.atomic_json(args.state,value);last_status=value
    def snapshot(require_game=False):
        data=Device.snapshot();games=game_routes(data,report['physical_target'],require_game,allow_foreign=True)
        validate_sources(data,report['physical_target'])
        physical=next(s for s in data['sinks'] if s['name']==report['physical_target'])
        if Device.incarnation(physical)!=identity:raise RuntimeError('Fiziksel bağlantı değişti; eldeki son an kaydı korundu.')
        current=session_state(session/'session.json')
        if current.get('status')!='ready' or current.get('physical_target')!=report['physical_target']:raise RuntimeError('Ozix bağlantısı değişti veya durdu.')
        if current.get('eq_applied')!=engine.get('eq_applied'):raise RuntimeError('EQ değişti; eldeki son an kaydı korundu.')
        timestamp=time.monotonic();observations.append({'time':now(),'monotonic':timestamp,'snapshot':data,'foreign_audio':foreign_audio(data,report['physical_target'])})
        cutoff=timestamp-WINDOW_SECONDS-5
        for entries in [observations,native_log,levels]:
            while entries and entries[0]['monotonic']<cutoff:entries.popleft()
        return data,games
    try:
        integrity()
        if sys.platform!='linux':raise RuntimeError('Oyun izleme Linux üzerinde çalışır.')
        if not all(shutil.which(c) for c in ['parec','pactl','pw-dump']):raise RuntimeError('parec, pactl ve pw-dump gerekli.')
        session=args.session.resolve()
        if not session.is_relative_to((ROOT/'sessions').resolve()):raise RuntimeError('Dinleme oturumu yolu geçersiz.')
        engine=session_state(session/'session.json')
        if engine.get('status')!='ready':raise RuntimeError('Önce Ozix ses çıkışını başlat.')
        report.update(engine_session=str(session),physical_target=engine['physical_target'],engine_settings=engine)
        data=Device.snapshot();game_routes(data,report['physical_target'],allow_foreign=True)
        identity=Device.incarnation(next(s for s in data['sinks'] if s['name']==report['physical_target']))
        validate_sources(data,report['physical_target'])
        deadline=time.monotonic()+RETURN_DELAY
        while time.monotonic()<deadline:
            status('Oyuna dön: '+str(max(1,math.ceil(deadline-time.monotonic())))+' sn sonra son an belleği açılacak.')
            snapshot();time.sleep(.5)
        data,_=snapshot();sources=validate_sources(data,report['physical_target'])
        for label,(source,channels) in zip(['input','output'],sources):
            client='OzixMoment-'+folder.name+'-'+label;mapping=CHANNEL_MAP if channels==8 else STEREO
            command=['parec','--record','--raw','--format=float32le','--rate=48000','--channels='+str(channels),
                     '--channel-map='+mapping,'--no-remix','--no-remap','--device='+source['name'],
                     '--latency-msec=100','--process-time-msec=10','--property=node.dont-move=true',
                     '--property=node.dont-fallback=true','--property=node.dont-reconnect=true','--client-name='+client]
            process=subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=0)
            pump=AudioPump(process,channels,WINDOW_SECONDS)
            item={'label':label,'process':process,'pump':pump,'channels':channels,'mapping':mapping,'client':client,'source':source}
            items.append(item);pump.start();report.setdefault('commands',{})[label]=command
        deadline=time.monotonic()+8
        while not capture_routes(snapshot()[0],items,True):
            if time.monotonic()>deadline:raise RuntimeError('Monitor kayıt bağlantıları hazır olmadı.')
            time.sleep(.2)
        watch_start=time.monotonic();report['watch_started_at']=now();native_at=0.;missing_since=None;seen=False;last_levels=None;native_foreign=[]
        while True:
            data,games=snapshot();capture_routes(data,items)
            seen=seen or any(not g.get('corked',True) and not g.get('mute',False) for g in games)
            if games:missing_since=None
            elif missing_since is None:missing_since=time.monotonic()
            if missing_since is not None and time.monotonic()-missing_since>15:raise RuntimeError('GW2 ses akışı kapandı; eldeki son an kaydı korundu.')
            for item in items:
                if item['pump'].errors or item['pump'].done:raise RuntimeError('Monitor kaydı beklenmedik biçimde durdu.')
            current_levels=volumes(data,report['physical_target'])
            if current_levels!=last_levels:
                levels.append({'time':now(),'monotonic':time.monotonic(),'levels':current_levels});last_levels=current_levels
            if time.monotonic()>=native_at:
                native_at=time.monotonic()+3;native=NativeRoutes.snapshot(SINK)
                native_foreign=native_extra_audio(native,report['physical_target'])
                native_log.append({'time':now(),'monotonic':time.monotonic(),'route':native,'foreign_audio':native_foreign})
            can_save=seen and all(item['pump'].ring.frames>0 for item in items)
            if args.trigger.exists():
                if args.trigger.stat().st_size>4096:raise RuntimeError('Son an isteği geçersiz.')
                request=json.loads(args.trigger.read_text(encoding='utf-8'))
                if request.get('save') is not True:raise RuntimeError('Son an isteği geçersiz.')
                if not can_save:raise RuntimeError('Henüz kaydedilecek oyun sesi oluşmadı.')
                report.update(save_request=request,marked_at=now(),watch_seconds_before_mark=time.monotonic()-watch_start)
                save_audio=True;report['completed']=True;code=0;break
            message='Oyun izleniyor. Efekti duyduktan sonra “Son anı kaydet”e bas; son bir dakika tutuluyor.'
            if foreign_audio(data,report['physical_target']) or native_foreign:message='Oyun izleniyor; başka bir ses de algılandı ve not edildi. Efekti duyunca “Son anı kaydet”e bas.'
            status(message,can_save)
            time.sleep(.5)
    except KeyboardInterrupt:
        report.update(cancelled=True,error='Oyun izleme durduruldu. Son an istenmediği için ses dosyası yazılmadı.')
        code=0
    except Exception as error:
        report['error']=str(error)
        # An error preserves diagnostics. Audio requires the explicit save trigger.
    finally:
        FINALIZING=True
        if items:
            status('Son an dosyaları hazırlanıyor…' if save_audio else 'Oyun izleme kapatılıyor…')
            try:stop_all(items)
            except Exception as error:report.setdefault('cleanup_errors',[]).append(str(error));report['completed']=False;code=1
        report['watch_total_seconds']=time.monotonic()-watch_start if watch_start is not None else 0
        report['buffer_state']={item['label']:item['pump'].ring.info() for item in items}
        report['level_changes']=list(levels)
        report['foreign_audio_observations']=[{'time':row['time'],'monotonic':row['monotonic'],'sources':row['foreign_audio'],'layer':layer} for layer,rows in [('pulse',observations),('native',native_log)] for row in rows if row.get('foreign_audio')]
        report['mixed_audio_observed_in_retained_diagnostics']=bool(report['foreign_audio_observations'])
        report['foreign_sound_policy']='Continue watching; annotate observed extra audio. Polls do not establish exact event boundaries or prove an otherwise clean source.'
        for item in items:
            try:
                if item['pump'].stderr:(folder/(item['label']+'.stderr')).write_bytes(item['pump'].stderr)
                if item['pump'].errors:raise RuntimeError('; '.join(item['pump'].errors))
                if save_audio and item['pump'].ring.frames:
                    wav=folder/(item['label']+'.wav');frames=item['pump'].ring.write_wav(wav);stats=waveform_stats(wav)
                    report.setdefault('waveforms',{})[item['label']]={'file':wav.name,'frames':frames,'channels':item['channels'],'sha256':sha(wav),**stats}
                    if report['completed'] and not any(stats['nonzero_samples_per_channel']):report.update(completed=False,error='Son an kaydı tamamen sessiz.');code=1
            except Exception as error:report['completed']=False;report.setdefault('file_errors',[]).append(str(error));code=1
            finally:
                for stream in [item['process'].stdout,item['process'].stderr]:
                    if stream is not None:
                        try:stream.close()
                        except Exception:pass
        if report['completed'] and len(report.get('waveforms',{}))!=2:report.update(completed=False,error='İki monitor kaydı oluşmadı.');code=1
        for filename,entries in [('snapshots.jsonl',observations),('native-routing.jsonl',native_log)]:
            with (folder/filename).open('x',encoding='utf-8') as f:
                for row in entries:f.write(json.dumps(row,ensure_ascii=False)+'\n')
        report['ended_at']=now();writej(folder/'summary.json',report)
        try:
            archive=folder.with_suffix('.zip')
            with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED,compresslevel=1) as z:
                for f in folder.iterdir():
                    if f.is_file():z.write(f,folder.name+'/'+f.name)
            message=('Son an kaydı hazır: ' if report['completed'] else 'Oyun izleme durdu: '+report.get('error','Dosya hatası')+' · ')+str(archive)
            UserEQ.atomic_json(args.state,{'message':message,'archive':str(archive),'completed':report['completed'],'can_save':False})
        except Exception as error:status('Son an dosyaları: '+str(folder)+' · '+str(error))
    return code

if __name__=='__main__':
    def interrupted(signum,frame):
        if not FINALIZING:raise KeyboardInterrupt
    for sig in (signal.SIGTERM,signal.SIGINT):signal.signal(sig,interrupted)
    sys.exit(main())
