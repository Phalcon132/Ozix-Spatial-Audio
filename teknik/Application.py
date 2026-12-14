"""Audio process controller shared with the Qt settings window."""
from pathlib import Path
import argparse,copy,json,os,signal,subprocess,sys,tempfile,time
import UserEQ
from Locale import Language, LANGUAGES
from LabAudio import ROOT,integrity

class Application:
    def initialize(self,root,settings_path,preview=False,start_hidden=False,instance=None):
        self.locale=Language(Path(settings_path).with_name('interface.json'))
        self.root=root;self.path=Path(settings_path);self.preview=preview
        self.tray=None;self.start_hidden=start_hidden;self.instance=instance
        self.filling=False;self.pending=False
        self.child=None;self.child_log=None;self.stop_deadline=None;self.closing=False
        self.measure_child=None;self.measure_log=None;self.measure_state={};self.measure_kind=None;self.moment_requested=False
        self.request_id=0;self.last_state={};self.runtime=tempfile.TemporaryDirectory(prefix='blackshark-spatial-')
        self.runtime_path=Path(self.runtime.name)
        self.settings_error=None
        try:self.document=UserEQ.load(self.path)
        except (ValueError,OSError) as error:
            self.document={'schema':4,'current':UserEQ.defaults(),'presets':{}}
            self.settings_error=str(error)
    def show(self):
        self.root.deiconify();self.root.lift()
        self.start_hidden=False
    def attach_tray(self):
        try:
            from Tray import Controller
            self.tray=Controller()
        except (ImportError,OSError) as error:
            self.show();self.status.set('Sistem tepsisi açılamadı; pencere açık kalacak. '+str(error))
    def poll_tray(self):
        if self.instance and self.instance.poll():self.show()
        if not self.tray:return
        for action in self.tray.poll():
            if self.closing:continue
            if action=='ready' and self.start_hidden:self.root.withdraw()
            elif action=='show':self.show()
            elif action=='start':self.start()
            elif action=='stop':self.stop()
            elif action=='quit':self.quit()
            elif action=='unavailable':
                self.show();self.status.set('Sistem tepsisi kullanılamıyor; Ozix penceresi açık kalacak.')
        self.tray.status(self.status.get(),bool(self.child and self.child.poll() is None),self.locale.code)
    def value(self):
        return UserEQ.validate({'enabled':self.enabled.get(),'gains_db':[v.get() for v in self.gains],
                                'auto_headroom':self.auto.get(),'preamp_db':self.preamp.get(),'center_reference':self.center.get(),'output_gain_db':self.output.get()})
    def fill(self,s):
        s=UserEQ.validate(s);self.filling=True
        try:
            self.enabled.set(s['enabled']);self.auto.set(s['auto_headroom']);self.preamp.set(s['preamp_db']);self.center.set(s['center_reference']);self.output.set(s['output_gain_db'])
            for var,value in zip(self.gains,s['gains_db']):var.set(value)
            self.dirty()
        finally:self.filling=False
    def dirty(self):
        if not hasattr(self,'output_text'):return
        for var,text in zip(self.gains,self.values):text.set(f'{var.get():+.1f} dB')
        self.reserve.set(f'Uygulanan ön seviye: {(self.value()["preamp_db"] if self.value()["enabled"] else 0) if getattr(self,"processing_mode","classic")=="music" else UserEQ.compensation(self.value()):.1f} dB')
        self.preamp_text.set(f'{self.preamp.get():+.1f} dB')
        self.output_text.set(f'{self.output.get():+.1f} dB')
        if not self.filling and not self.preview:
            pending=self.value()!=self.document['current']
            if pending:self.status.set('Değişiklikler henüz etkin değil · Uygula ve kaydet’e bas.')
            elif self.pending:self.status.set('Kaydedilen ayar seçili.')
            self.pending=pending
    def change_language(self,_event=None):
        try:
            self.locale.set(LANGUAGES[self.language_selection.get()])
            self.refresh_profiles()
        except (OSError,ValueError) as error:
            self.language_selection.set(next(k for k,v in LANGUAGES.items() if v==self.locale.code))
            self.messagebox.showerror('Ayar kaydedilemedi',str(error),parent=self.root)
    def refresh_profiles(self):
        self.profile_keys=[None]+sorted(self.document['presets'])
        self.combo['values']=[self.locale.t('Düz')]+self.profile_keys[1:]
        def eq_only(value):return {k:v for k,v in value.items() if k!='output_gain_db'}
        current=eq_only(self.document['current'])
        flat=eq_only(dict(UserEQ.defaults(),center_reference=self.document['current']['center_reference']))
        if current==flat:self.combo.current(0)
        else:
            name=next((name for name,value in sorted(self.document['presets'].items()) if eq_only(value)==current),None)
            if name is None:self.selection.set(self.locale.t('Özel ayar'))
            else:self.combo.current(self.profile_keys.index(name))
    def flatten(self):
        self.fill(dict(UserEQ.defaults(),center_reference=self.center.get(),output_gain_db=self.output.get()))
        self.combo.current(0)
        if not self.preview:self.apply()
    def load_preset(self,_event=None):
        index=self.combo.current()
        if not 0<=index<len(self.profile_keys):return
        name=self.profile_keys[index]
        value=dict(UserEQ.defaults(),center_reference=self.center.get()) if name is None else self.document['presets'][name]
        self.fill(dict(value,output_gain_db=self.output.get()))
        if not self.preview:self.apply()
    def save_preset(self):
        name=self.simpledialog.askstring('Ayarı kaydet','Bu ayara bir ad ver:',parent=self.root)
        if name is None:return
        try:
            name=UserEQ.profile_name(name)
            if name in {'Düz','Flat'}:raise ValueError('Düz yerine başka bir ad seç.')
            candidate=copy.deepcopy(self.document);candidate['presets'][name]=self.value()
            UserEQ.save(self.path,candidate);self.document=candidate
            self.refresh_profiles();self.selection.set(name);self.status.set('Ayar kaydedildi. Çalarken kullanmak için Uygula’ya bas.')
        except Exception as error:self.messagebox.showerror('Ayar kaydedilemedi',str(error),parent=self.root)
    def apply(self):
        try:
            value=self.value();self.document['current']=value;UserEQ.save(self.path,self.document);self.pending=False
            if self.child and self.child.poll() is None:
                self.request_id+=1;UserEQ.atomic_json(self.runtime_path/'request.json',{'id':self.request_id,'settings':value})
                self.status.set('Ses ayarları uygulanıyor…')
            else:self.status.set('Kaydedildi. Sonraki başlangıçta bu ayar kullanılacak.')
            return True
        except Exception as error:
            self.messagebox.showerror('EQ uygulanamadı',str(error),parent=self.root);return False
    def start(self):
        if self.closing or self.preview or (self.child and self.child.poll() is None):return
        if sys.platform!='linux':self.messagebox.showerror('Linux gerekli','Ses motoru Linux üzerinde çalışır.',parent=self.root);return
        try:
            if not self.apply():return
            if self.child_log:self.child_log.close();self.child_log=None
            self.request_id=0
            for name in ['request.json','state.json']:
                path=self.runtime_path/name
                if path.exists():path.unlink()
            (ROOT/'sessions').mkdir(exist_ok=True)
            self.log_path=ROOT/'sessions'/('application-'+str(time.time_ns())+'.log')
            self.child_log=self.log_path.open('wb')
            command=[sys.executable,'-B',str(ROOT/'Listen.py'),'--settings',str(self.path),
                     '--request',str(self.runtime_path/'request.json'),'--state',str(self.runtime_path/'state.json')]
            if getattr(self,'processing_mode','classic')=='music':command.append('--music-candidate')
            self.child=subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=self.child_log,stderr=self.child_log,start_new_session=True)
            self.start_button.configure(state='disabled');self.stop_button.configure(state='normal');self.status.set('Ses çıkışı hazırlanıyor…')
            self.last_state={};self.stop_deadline=None
        except Exception as error:
            if self.child_log:self.child_log.close();self.child_log=None
            self.messagebox.showerror('Başlatılamadı',str(error),parent=self.root)
    def measure(self,game=False):
        if game and self.measure_kind=='game' and self.measure_child and self.measure_child.poll() is None:
            if self.measure_state.get('can_save') and not self.moment_requested:
                try:
                    UserEQ.atomic_json(self.runtime_path/'moment-trigger.json',{'save':True,'requested_at_unix_ns':time.time_ns()})
                    self.moment_requested=True;self.game_button.configure(state='disabled');self.status.set('Son an kaydı hazırlanıyor…')
                except Exception as error:self.messagebox.showerror('Son an kaydedilemedi',str(error),parent=self.root)
            return
        if not game:return
        if self.preview or not self.child or self.child.poll() is not None or self.last_state.get('status')!='ready':return
        if self.measure_child and self.measure_child.poll() is None:return
        try:
            state=self.runtime_path/'measure-state.json'
            state.unlink(missing_ok=True);self.measure_state={};self.moment_requested=False
            trigger=self.runtime_path/'moment-trigger.json';trigger.unlink(missing_ok=True)
            path=ROOT/'sessions'/('measurement-'+str(time.time_ns())+'.log')
            self.measure_log=path.open('wb')
            command=[sys.executable,'-B',str(ROOT/('RollingCapture.py' if game else 'Measure.py')),'--session',self.last_state['log_directory'],'--state',str(state)]
            if game:command+=['--trigger',str(trigger)]
            self.measure_kind='game' if game else 'music'
            self.game_button.configure(text='Son anı kaydet' if game else 'Oyunu izle')
            self.measure_child=subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=self.measure_log,stderr=self.measure_log,start_new_session=True)
            self.measure_enabled(False);self.status.set('Son an belleği hazırlanıyor. Oyuna dönmek için 8 saniyen var.' if game else 'Ölçüm hazırlanıyor. Parçayı araç kendisi açacak.')
        except Exception as error:
            if self.measure_log:self.measure_log.close();self.measure_log=None
            self.measure_kind=None;self.game_button.configure(text='Oyunu izle')
            self.measure_enabled(self.last_state.get('status')=='ready')
            self.messagebox.showerror('Ölçüm',str(error),parent=self.root)
    def measure_enabled(self,enabled):
        if self.measure_kind=='game' and self.measure_child:
            self.game_button.configure(state='normal' if enabled and self.measure_state.get('can_save') and not self.moment_requested else 'disabled')
        else:
            self.game_button.configure(state='normal' if enabled else 'disabled')
    def stop_measure(self):
        if self.measure_child and self.measure_child.poll() is None:
            finishing_moment=self.measure_kind=='game' and self.moment_requested
            if not finishing_moment:
                try:os.killpg(self.measure_child.pid,signal.SIGTERM)
                except ProcessLookupError:pass
            try:self.measure_child.wait(timeout=25 if finishing_moment else 10)
            except subprocess.TimeoutExpired:
                os.killpg(self.measure_child.pid,signal.SIGKILL);self.measure_child.wait(timeout=3)
        if self.measure_log:self.measure_log.close();self.measure_log=None
        self.measure_child=None;self.measure_kind=None;self.moment_requested=False
        self.game_button.configure(text='Oyunu izle')
    def stop(self):
        self.measure_enabled(False)
        self.stop_measure()
        if self.child and self.child.poll() is None:
            try:os.killpg(self.child.pid,signal.SIGTERM)
            except ProcessLookupError:return
            self.stop_deadline=time.monotonic()+12;self.status.set('Ses çıkışı kapatılıyor…')
    def poll(self):
        self.poll_tray()
        if self.child:
            path=self.runtime_path/'state.json'
            try:
                state=json.loads(path.read_text(encoding='utf-8'))
                if state!=self.last_state:
                    self.last_state=state
                    if state.get('error'):self.status.set('Durdu: '+state['error']);self.show()
                    elif state.get('eq_error'):self.status.set('EQ: '+state['eq_error'])
                    elif state.get('status')=='reconnecting':
                        self.measure_enabled(False)
                        self.status.set(state.get('connection_message') or 'Kulaklık bağlantısı bekleniyor…')
                    elif state.get('status')=='ready':
                        if not self.measure_child:self.measure_enabled(True)
                        if state.get('eq_request_id',0)>=self.request_id:self.status.set('Çalışıyor · Ses ayarları uygulandı.')
            except (FileNotFoundError,ValueError,OSError):pass
            code=self.child.poll()
            if code is not None:
                if self.child_log:self.child_log.close();self.child_log=None
                self.stop_measure();self.measure_enabled(False)
                self.child=None;self.start_button.configure(state='normal');self.stop_button.configure(state='disabled')
                if code==0:self.status.set('Durduruldu. Ayarların kaydedildi.')
                elif not self.last_state.get('error') and not self.closing:
                    self.show()
                    log=self.log_path.read_text(encoding='utf-8',errors='replace')[-500:]
                    self.status.set('Ses motoru durdu.');self.messagebox.showerror('Ses motoru',log,parent=self.root)
            elif self.stop_deadline and time.monotonic()>self.stop_deadline:
                os.killpg(self.child.pid,signal.SIGKILL)
                self.status.set('Ses süreci kapatıldı; günlük korunuyor.');self.stop_deadline=None
        if self.measure_child:
            try:
                state=json.loads((self.runtime_path/'measure-state.json').read_text(encoding='utf-8'))
                if state!=self.measure_state:
                    self.measure_state=state;self.status.set(state['message'])
                    if self.measure_kind=='game':self.measure_enabled(self.last_state.get('status')=='ready')
            except (FileNotFoundError,ValueError,OSError):pass
            if self.measure_child.poll() is not None:
                if not self.measure_state:self.status.set('Ölçüm durdu. measurement günlüğüne bak.')
                self.stop_measure()
                if self.child and self.child.poll() is None and self.last_state.get('status')=='ready':self.measure_enabled(True)
        if self.closing and not self.child:
            self.root.quit();return
        self.root.after(300,self.poll)
    def close(self):
        if self.tray and self.tray.ready and not self.tray.failed:
            self.root.withdraw();return
        self.quit()
    def quit(self):
        self.closing=True;self.stop()
    def cleanup(self):
        self.stop_measure()
        if self.child and self.child.poll() is None:
            try:os.killpg(self.child.pid,signal.SIGTERM)
            except ProcessLookupError:pass
            try:self.child.wait(timeout=12)
            except subprocess.TimeoutExpired:
                os.killpg(self.child.pid,signal.SIGKILL);self.child.wait(timeout=3)
        if self.child_log:self.child_log.close();self.child_log=None
        if self.tray:self.tray.close();self.tray=None
        self.runtime.cleanup()

def main(argv=None):
    from QtApplication import main as launch
    return launch(argv)

if __name__=='__main__':raise SystemExit(main())
