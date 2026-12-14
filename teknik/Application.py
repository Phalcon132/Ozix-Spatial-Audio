"""Native Tk control window. Owns one engine; no shell or system mixer writes."""
from pathlib import Path
import argparse,copy,json,os,signal,subprocess,sys,tempfile,time
import UserEQ
from LabAudio import ROOT,integrity

class Application:
    def __init__(self,root,settings_path,preview=False,start_hidden=False,instance=None):
        import tkinter as tk
        from tkinter import ttk,messagebox,simpledialog,font as tkfont
        self.tk=tk;self.ttk=ttk;self.messagebox=messagebox;self.simpledialog=simpledialog
        self.root=root;self.path=Path(settings_path);self.preview=preview
        self.tray=None;self.start_hidden=start_hidden;self.instance=instance
        self.filling=False;self.pending=False
        if start_hidden:root.withdraw()
        self.child=None;self.child_log=None;self.stop_deadline=None;self.closing=False
        self.measure_child=None;self.measure_log=None;self.measure_state={};self.measure_kind=None;self.moment_requested=False
        self.request_id=0;self.last_state={};self.runtime=tempfile.TemporaryDirectory(prefix='blackshark-spatial-')
        self.runtime_path=Path(self.runtime.name)
        try:self.document=UserEQ.load(self.path)
        except (ValueError,OSError) as error:
            self.document={'schema':4,'current':UserEQ.defaults(),'presets':{}}
            messagebox.showwarning('Ayar okunamadı','Düz ayarla açılıyor. Kaydetmeden önce okunamayan mevcut dosyanın yedeği alınır.\n'+str(error),parent=root)
        width=max(680,min(760,root.winfo_screenwidth()-80))
        height=max(440,min(520,root.winfo_screenheight()-140))
        root.title('Ozix Spatial Audio');root.geometry(f'{width}x{height}');root.minsize(680,440)
        self.window_icons=[tk.PhotoImage(file=str(ROOT/'icons'/name)) for name in ('16.png','32.png','48.png','128.png')]
        root.iconphoto(True,*self.window_icons)
        default_font=tkfont.nametofont('TkDefaultFont');default_font.configure(size=-13)
        for name in ('TkTextFont','TkMenuFont','TkHeadingFont','TkCaptionFont','TkSmallCaptionFont','TkIconFont','TkTooltipFont'):
            tkfont.nametofont(name).configure(size=-13)
        root.option_add('*Font',default_font)
        style=ttk.Style(root)
        if 'clam' in style.theme_names():style.theme_use('clam')
        root.configure(background='#151b24')
        style.configure('.',font=default_font)
        style.configure('TFrame',background='#151b24');style.configure('TLabel',background='#151b24',foreground='#edf2f7',font=default_font)
        style.configure('Title.TLabel',font=(default_font.actual('family'),-22,'bold'))
        style.configure('Note.TLabel',foreground='#a7b5c7')
        style.configure('TCheckbutton',background='#151b24',foreground='#edf2f7')
        style.map('TCheckbutton',background=[('active','#222d3b')],foreground=[('disabled','#778899')])
        style.configure('TButton',padding=(8,4))
        viewport=ttk.Frame(root);viewport.pack(fill='both',expand=True)
        canvas=tk.Canvas(viewport,background='#151b24',highlightthickness=0)
        scrollbar=ttk.Scrollbar(viewport,orient='vertical',command=canvas.yview)
        scrollbar.pack(side='right',fill='y');canvas.pack(side='left',fill='both',expand=True)
        canvas.configure(yscrollcommand=scrollbar.set)
        body=ttk.Frame(canvas,padding=10)
        body_window=canvas.create_window((0,0),window=body,anchor='nw')
        body.bind('<Configure>',lambda _event:canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>',lambda event:canvas.itemconfigure(body_window,width=event.width))
        def scroll(event):
            # Slider wheels retain their own behavior instead of also moving the page.
            if isinstance(event.widget,(tk.Scale,ttk.Combobox)):return
            units=-1 if getattr(event,'num',None)==4 or getattr(event,'delta',0)>0 else 1
            canvas.yview_scroll(units*3,'units')
        for event in ('<MouseWheel>','<Button-4>','<Button-5>'):root.bind(event,scroll)
        ttk.Label(body,text='Ozix Spatial Audio',style='Title.TLabel').pack(anchor='w')
        ttk.Label(body,text='Uzamsal ses · Kendi ses ayarın',style='Note.TLabel').pack(anchor='w',pady=(2,8))
        top=ttk.Frame(body);top.pack(fill='x')
        self.start_button=ttk.Button(top,text='Başlat',command=self.start);self.start_button.pack(side='left')
        self.stop_button=ttk.Button(top,text='Durdur',command=self.stop,state='disabled');self.stop_button.pack(side='left',padx=8)
        self.measure_button=ttk.Button(top,text='20 sn müzik ölçümü',command=self.measure,state='disabled');self.measure_button.pack(side='left')
        if not (ROOT/'reference-music.wav').is_file(): self.measure_button.pack_forget()
        self.game_button=ttk.Button(top,text='Oyunu izle',command=lambda:self.measure(game=True),state='disabled');self.game_button.pack(side='left',padx=8)
        self.status=tk.StringVar(value='Ön izleme: ses motoru kapalı.' if preview else 'Hazır. Başlat ile ses çıkışını aç.')
        ttk.Label(body,textvariable=self.status,wraplength=640).pack(anchor='w',pady=(5,0))
        ttk.Label(body,text='Ses çıkışı: Ozix Spatial Audio',style='Note.TLabel').pack(anchor='w',pady=(5,8))
        switches=ttk.Frame(body);switches.pack(fill='x')
        self.enabled=tk.BooleanVar();self.auto=tk.BooleanVar();self.center=tk.BooleanVar()
        ttk.Checkbutton(switches,text='EQ etkin',variable=self.enabled,command=self.dirty).pack(side='left')
        ttk.Checkbutton(switches,text='Otomatik seviye payı',variable=self.auto,command=self.dirty).pack(side='left',padx=14)
        ttk.Checkbutton(switches,text='Merkez düzeltmesi (+4 dB)',variable=self.center,command=self.dirty).pack(side='left')
        self.gains=[tk.DoubleVar() for _ in range(10)];self.values=[tk.StringVar() for _ in range(10)]
        sliders=ttk.Frame(body);sliders.pack(fill='both',expand=True,pady=(7,5))
        for i,hz in enumerate(UserEQ.FREQUENCIES):
            column=ttk.Frame(sliders);column.grid(row=0,column=i,sticky='nsew',padx=3);sliders.columnconfigure(i,weight=1)
            ttk.Label(column,textvariable=self.values[i]).pack()
            tk.Scale(column,from_=12,to=-12,resolution=.5,orient='vertical',variable=self.gains[i],
                     showvalue=False,length=112,width=12,sliderlength=20,background='#151b24',foreground='#edf2f7',troughcolor='#27384b',
                     activebackground='#64d6ac',highlightthickness=0,command=lambda _v:self.dirty()).pack(fill='y',expand=True,pady=4)
            ttk.Label(column,text=(str(hz)+' Hz' if hz<1000 else str(hz//1000)+' kHz')).pack()
        bottom=ttk.Frame(body);bottom.pack(fill='x')
        ttk.Label(bottom,text='Ön seviye').pack(side='left')
        self.preamp=tk.DoubleVar();self.preamp_text=tk.StringVar()
        tk.Scale(bottom,from_=-24,to=0,resolution=.5,orient='horizontal',variable=self.preamp,
                 background='#151b24',foreground='#edf2f7',troughcolor='#27384b',highlightthickness=0,
                 showvalue=False,width=12,sliderlength=20,command=lambda _v:self.dirty(),length=145).pack(side='left',padx=8)
        ttk.Label(bottom,textvariable=self.preamp_text,width=8).pack(side='left')
        self.reserve=tk.StringVar();ttk.Label(bottom,textvariable=self.reserve,style='Note.TLabel').pack(side='left',padx=6)
        output_row=ttk.Frame(body);output_row.pack(fill='x',pady=(5,0))
        ttk.Label(output_row,text='Çıkış seviyesi').pack(side='left')
        self.output=tk.DoubleVar();self.output_text=tk.StringVar()
        tk.Scale(output_row,from_=-12,to=0,resolution=.5,orient='horizontal',variable=self.output,
                 showvalue=False,background='#151b24',foreground='#edf2f7',troughcolor='#27384b',highlightthickness=0,
                 width=12,sliderlength=20,command=lambda _v:self.dirty(),length=180).pack(side='left',padx=8)
        ttk.Label(output_row,textvariable=self.output_text,width=9).pack(side='left')
        ttk.Button(output_row,text='Referans seviye',command=lambda:self.output.set(0.) or self.dirty()).pack(side='left',padx=8)
        ttk.Label(body,text='Tepe koruması açık.',style='Note.TLabel').pack(anchor='w',pady=(2,0))
        footer=ttk.Frame(root,padding=(10,5));footer.pack(fill='x')
        presets=ttk.Frame(footer);presets.pack(fill='x')
        self.selection=tk.StringVar();self.combo=ttk.Combobox(presets,textvariable=self.selection,state='readonly',width=21)
        self.combo.pack(side='left',fill='x',expand=True);self.combo.bind('<<ComboboxSelected>>',self.load_preset)
        ttk.Button(presets,text='Ayarı kaydet',command=self.save_preset).pack(side='left',padx=7)
        ttk.Button(presets,text='Düzleştir',command=self.flatten).pack(side='left')
        actions=ttk.Frame(footer);actions.pack(fill='x',pady=(5,0))
        ttk.Button(actions,text='Çıkış',command=self.quit).pack(side='right',padx=(7,0))
        ttk.Button(actions,text='Uygula ve kaydet',command=self.apply).pack(side='right')
        self.refresh_profiles();self.fill(self.document['current'])
        self.start_button.configure(state='disabled' if preview else 'normal')
        root.protocol('WM_DELETE_WINDOW',self.close);root.after(300,self.poll)
        root.bind('<Unmap>',self.window_unmapped)
    def window_unmapped(self,event):
        if event.widget is self.root and self.root.state()=='iconic' and self.tray and self.tray.ready:
            self.root.after_idle(self.root.withdraw)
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
        self.tray.status(self.status.get(),bool(self.child and self.child.poll() is None))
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
        self.reserve.set(f'Uygulanan ön seviye: {UserEQ.compensation(self.value()):.1f} dB')
        self.preamp_text.set(f'{self.preamp.get():+.1f} dB')
        self.output_text.set(f'{self.output.get():+.1f} dB')
        if not self.filling and not self.preview:
            pending=self.value()!=self.document['current']
            if pending:self.status.set('Değişiklikler henüz etkin değil · Uygula ve kaydet’e bas.')
            elif self.pending:self.status.set('Kaydedilen ayar seçili.')
            self.pending=pending
    def refresh_profiles(self):
        self.combo['values']=['Düz']+sorted(self.document['presets'])
        def eq_only(value):return {k:v for k,v in value.items() if k!='output_gain_db'}
        current=eq_only(self.document['current'])
        flat=eq_only(dict(UserEQ.defaults(),center_reference=self.document['current']['center_reference']))
        name='Düz' if current==flat else next((name for name,value in sorted(self.document['presets'].items()) if eq_only(value)==current),'Özel ayar')
        self.selection.set(name)
    def flatten(self):
        self.fill(dict(UserEQ.defaults(),center_reference=self.center.get(),output_gain_db=self.output.get()))
        self.selection.set('Düz')
        if not self.preview:self.apply()
    def load_preset(self,_event=None):
        name=self.selection.get()
        value=dict(UserEQ.defaults(),center_reference=self.center.get()) if name=='Düz' else self.document['presets'][name]
        self.fill(dict(value,output_gain_db=self.output.get()))
        if not self.preview:self.apply()
    def save_preset(self):
        name=self.simpledialog.askstring('Ayarı kaydet','Bu ayara bir ad ver:',parent=self.root)
        if name is None:return
        try:
            name=UserEQ.profile_name(name)
            if name=='Düz':raise ValueError('Düz yerine başka bir ad seç.')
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
            self.request_id=0
            for name in ['request.json','state.json']:
                path=self.runtime_path/name
                if path.exists():path.unlink()
            (ROOT/'sessions').mkdir(exist_ok=True)
            self.log_path=ROOT/'sessions'/('application-'+str(time.time_ns())+'.log')
            self.child_log=self.log_path.open('wb')
            command=[sys.executable,'-B',str(ROOT/'Listen.py'),'--settings',str(self.path),
                     '--request',str(self.runtime_path/'request.json'),'--state',str(self.runtime_path/'state.json')]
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
        if not game and not (ROOT/'reference-music.wav').is_file():return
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
            self.measure_button.configure(state='disabled')
            self.game_button.configure(state='normal' if enabled and self.measure_state.get('can_save') and not self.moment_requested else 'disabled')
        else:
            for button in (self.measure_button,self.game_button):button.configure(state='normal' if enabled else 'disabled')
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
    parser=argparse.ArgumentParser(description='Ozix Spatial Audio kullanıcı EQ penceresi')
    parser.add_argument('--check-files',action='store_true');parser.add_argument('--preview',action='store_true')
    parser.add_argument('--tray',action='store_true',help='Sistem tepsisinde aç')
    parser.add_argument('--start',action='store_true',help='Ses motorunu açılışta başlat')
    parser.add_argument('--settings',type=Path,default=None);args=parser.parse_args(argv)
    app=None;instance=None;handlers={}
    try:
        integrity()
        if args.check_files:print('Paket dosyaları doğrulandı; ses açılmadı.');return 0
        if not args.preview:
            from Instance import Instance
            instance=Instance()
            if not instance.owner:
                if not args.tray:instance.show_existing()
                return 0
        def interrupted(_signum,_frame):raise KeyboardInterrupt
        for name in ['SIGINT','SIGTERM','SIGHUP']:
            if hasattr(signal,name):
                signum=getattr(signal,name);handlers[signum]=signal.signal(signum,interrupted)
        import tkinter as tk
        root=tk.Tk(className='OzixSpatialAudio');app=Application(root,args.settings or UserEQ.config_path(),args.preview,start_hidden=args.tray and not args.preview,instance=instance)
        if not args.preview:app.attach_tray()
        if args.start and not args.preview:root.after(400,app.start)
        root.mainloop();return 0
    except ImportError as error:
        print('EQ penceresi için Python Tk gerekli. Debian: sudo apt install python3-tk\nFedora: sudo dnf install python3-tkinter\n'+str(error),file=sys.stderr);return 1
    except KeyboardInterrupt:return 0
    except Exception as error:print(str(error),file=sys.stderr);return 1
    finally:
        if app:
            try:app.cleanup()
            finally:app.root.destroy()
        if instance:instance.close()
        for signum,handler in handlers.items():signal.signal(signum,handler)
