"""Compact settings view for the existing audio controller."""
from Locale import LANGUAGES
import UserEQ

BG = '#10151d'
CARD = '#19222e'
TEXT = '#edf2f7'
MUTED = '#9caec2'
ACCENT = '#a4eb68'


def build(app, root, tk, ttk, tkfont):
    family = tkfont.nametofont('TkDefaultFont').actual('family')
    root.geometry('780x590')
    root.minsize(700, 500)
    root.configure(background=BG)
    default_font = tkfont.nametofont('TkDefaultFont')
    default_font.configure(size=-13)
    root.option_add('*Font', default_font)
    style = ttk.Style(root)
    style.theme_use('clam')
    style.configure('.', font=default_font)
    style.configure('TFrame', background=BG)
    style.configure('Card.TFrame', background=CARD)
    style.configure('TLabel', background=BG, foreground=TEXT)
    style.configure('Card.TLabel', background=CARD, foreground=TEXT)
    style.configure('Muted.TLabel', background=BG, foreground=MUTED)
    style.configure('CardMuted.TLabel', background=CARD, foreground=MUTED)
    style.configure('Title.TLabel', font=(family, -22, 'bold'))
    style.configure('Section.TLabel', background=CARD, foreground=TEXT, font=(family, -14, 'bold'))
    style.configure('TButton', background='#273548', foreground=TEXT, padding=(12, 7), borderwidth=0)
    style.map('TButton', background=[('active', '#354b63'), ('disabled', '#1d2835')],
              foreground=[('disabled', '#64788d')])
    style.configure('Primary.TButton', background=ACCENT, foreground='#142013')
    style.map('Primary.TButton', background=[('active', '#baf58c'), ('disabled', '#273c28')],
              foreground=[('disabled', '#789070')])
    style.configure('TCheckbutton', background=CARD, foreground=TEXT, padding=(0, 3))
    style.map('TCheckbutton', background=[('active', CARD)],
              foreground=[('disabled', MUTED)], indicatorcolor=[('selected', ACCENT)])
    style.configure('TCombobox', fieldbackground='#263446', foreground=TEXT,
                    background='#263446', arrowcolor=MUTED, padding=5)
    style.map('TCombobox', fieldbackground=[('readonly', '#263446')],
              foreground=[('readonly', TEXT)], selectbackground=[('readonly', '#263446')],
              selectforeground=[('readonly', TEXT)])
    root.option_add('*TCombobox*Listbox.background', '#263446')
    root.option_add('*TCombobox*Listbox.foreground', TEXT)
    root.option_add('*TCombobox*Listbox.selectBackground', '#3e5b3e')
    root.option_add('*TCombobox*Listbox.selectForeground', TEXT)

    def label(parent, text, **kwargs):
        widget = ttk.Label(parent, textvariable=app.locale.variable(root, text), **kwargs)
        return widget

    class Button(ttk.Button):
        def __init__(self, parent, text, **kwargs):
            self.caption = app.locale.variable(root, text)
            super().__init__(parent, textvariable=self.caption, **kwargs)

        def configure(self, cnf=None, **kwargs):
            if 'text' in kwargs:
                self.caption.set(kwargs.pop('text'))
            return super().configure(cnf, **kwargs)

    header = ttk.Frame(root, padding=(18, 12, 18, 10))
    header.pack(fill='x')
    ttk.Label(header, image=app.window_icons[1]).pack(side='left', padx=(0, 10))
    identity = ttk.Frame(header)
    identity.pack(side='left')
    ttk.Label(identity, text='Ozix Spatial Audio', style='Title.TLabel').pack(anchor='w')
    label(identity, 'Uzamsal ses · Kendi ses ayarın', style='Muted.TLabel').pack(anchor='w')
    app.language_selection = tk.StringVar(value=next(k for k, v in LANGUAGES.items() if v == app.locale.code))
    app.language_combo = ttk.Combobox(header, textvariable=app.language_selection,
                                      values=list(LANGUAGES), state='readonly', width=9)
    app.language_combo.pack(side='right')
    app.language_combo.bind('<<ComboboxSelected>>', app.change_language)

    footer = ttk.Frame(root, padding=(18, 8, 18, 12))
    footer.pack(side='bottom', fill='x')
    profiles = ttk.Frame(footer)
    profiles.pack(fill='x', pady=(0, 8))
    label(profiles, 'Profil', style='Muted.TLabel').pack(side='left', padx=(0, 10))
    app.selection = tk.StringVar()
    app.combo = ttk.Combobox(profiles, textvariable=app.selection, state='readonly', width=22)
    app.combo.pack(side='left', fill='x', expand=True)
    app.combo.bind('<<ComboboxSelected>>', app.load_preset)
    Button(profiles, 'Ayarı kaydet', command=app.save_preset).pack(side='left', padx=8)
    Button(profiles, 'Düzleştir', command=app.flatten).pack(side='left')
    actions = ttk.Frame(footer)
    actions.pack(fill='x')
    Button(actions, 'Gelişmiş', command=app.toggle_advanced).pack(side='left')
    Button(actions, 'Çıkış', command=app.quit).pack(side='left', padx=8)
    Button(actions, 'Uygula ve kaydet', command=app.apply, style='Primary.TButton').pack(side='right')
    app.advanced = ttk.Frame(footer, padding=(0, 10, 0, 0))
    app.advanced_visible = False
    app.game_button = Button(app.advanced, 'Oyunu izle', command=lambda: app.measure(game=True), state='disabled')
    app.game_button.pack(side='left')
    label(app.advanced, 'Son dakika oyun sesini yalnız isteğinle kaydet.', style='Muted.TLabel').pack(side='left', padx=10)

    viewport = ttk.Frame(root)
    viewport.pack(fill='both', expand=True)
    app.canvas = canvas = tk.Canvas(viewport, background=BG, highlightthickness=0)
    bar = ttk.Scrollbar(viewport, orient='vertical', command=canvas.yview)
    bar.pack(side='right', fill='y')
    canvas.pack(side='left', fill='both', expand=True)
    canvas.configure(yscrollcommand=bar.set)
    body = ttk.Frame(canvas, padding=(18, 0, 6, 2))
    frame_id = canvas.create_window((0, 0), window=body, anchor='nw')
    body.bind('<Configure>', lambda _: canvas.configure(scrollregion=canvas.bbox('all')))
    canvas.bind('<Configure>', lambda e: canvas.itemconfigure(frame_id, width=e.width))

    def scroll(event):
        if isinstance(event.widget, (tk.Scale, ttk.Combobox)):
            return
        step = -1 if getattr(event, 'num', None) == 4 or getattr(event, 'delta', 0) > 0 else 1
        canvas.yview_scroll(step * 3, 'units')
    for event in ('<MouseWheel>', '<Button-4>', '<Button-5>'):
        root.bind(event, scroll)

    def card():
        frame = ttk.Frame(body, style='Card.TFrame', padding=12)
        frame.pack(fill='x', pady=(0, 9))
        return frame

    control = card()
    control.columnconfigure(0, weight=1)
    app.status = app.locale.variable(root, 'Ön izleme: ses motoru kapalı.' if app.preview else 'Hazır. Başlat ile ses çıkışını aç.')
    ttk.Label(control, textvariable=app.status, style='Card.TLabel', wraplength=480).grid(row=0, column=0, sticky='w')
    label(control, 'Ses çıkışı: Ozix Spatial Audio', style='CardMuted.TLabel').grid(row=1, column=0, sticky='w', pady=(4, 0))
    controls = ttk.Frame(control, style='Card.TFrame')
    controls.grid(row=0, column=1, rowspan=2, sticky='e', padx=(10, 0))
    app.start_button = Button(controls, 'Başlat', command=app.start, style='Primary.TButton')
    app.start_button.pack(side='left')
    app.stop_button = Button(controls, 'Durdur', command=app.stop, state='disabled')
    app.stop_button.pack(side='left', padx=(7, 0))

    eq_card = card()
    row = ttk.Frame(eq_card, style='Card.TFrame')
    row.pack(fill='x')
    label(row, 'Ekolayzır', style='Section.TLabel').pack(side='left')
    app.enabled, app.auto, app.center = [tk.BooleanVar() for _ in range(3)]
    ttk.Checkbutton(row, textvariable=app.locale.variable(root, 'EQ etkin'), variable=app.enabled, command=app.dirty).pack(side='right')
    app.gains = [tk.DoubleVar() for _ in range(10)]
    app.values = [tk.StringVar() for _ in range(10)]
    sliders = ttk.Frame(eq_card, style='Card.TFrame')
    sliders.pack(fill='x', pady=(9, 6))
    for i, hz in enumerate(UserEQ.FREQUENCIES):
        column = ttk.Frame(sliders, style='Card.TFrame')
        column.grid(row=0, column=i, sticky='nsew')
        sliders.columnconfigure(i, weight=1, uniform='bands')
        ttk.Label(column, textvariable=app.values[i], style='Card.TLabel').pack()
        tk.Scale(column, from_=12, to=-12, resolution=.5, orient='vertical', variable=app.gains[i],
                 showvalue=False, length=106, width=8, sliderlength=18, background=CARD,
                 troughcolor='#304155', activebackground=ACCENT, foreground=TEXT,
                 highlightthickness=0, borderwidth=0, command=lambda _: app.dirty()).pack(pady=5)
        ttk.Label(column, text=str(hz) if hz < 1000 else str(hz // 1000) + 'k', style='CardMuted.TLabel').pack()
    switches = ttk.Frame(eq_card, style='Card.TFrame')
    switches.pack(fill='x')
    for caption, variable in [('Otomatik seviye payı', app.auto), ('Merkez düzeltmesi (+4 dB)', app.center)]:
        ttk.Checkbutton(switches, textvariable=app.locale.variable(root, caption), variable=variable,
                        command=app.dirty).pack(side='left', padx=(0, 20))

    levels = card()
    app.preamp = tk.DoubleVar()
    app.preamp_text = tk.StringVar()
    app.output = tk.DoubleVar()
    app.output_text = tk.StringVar()
    app.reserve = app.locale.variable(root)
    levels.columnconfigure(1, weight=1)
    for row, title, low, variable, value in [(0, 'Ön seviye', -24, app.preamp, app.preamp_text),
                                            (1, 'Çıkış seviyesi', -12, app.output, app.output_text)]:
        label(levels, title, style='CardMuted.TLabel').grid(row=row, column=0, sticky='w', padx=(0, 16))
        tk.Scale(levels, from_=low, to=0, resolution=.5, orient='horizontal', variable=variable,
                 showvalue=False, width=8, sliderlength=18, background=CARD, foreground=TEXT,
                 troughcolor='#304155', activebackground=ACCENT, borderwidth=0, highlightthickness=0,
                 command=lambda _: app.dirty()).grid(row=row, column=1, sticky='ew', pady=4)
        ttk.Label(levels, textvariable=value, width=9, anchor='e', style='Card.TLabel').grid(row=row, column=2, padx=10)
    Button(levels, 'Referans seviye', command=lambda: app.output.set(0.) or app.dirty()).grid(row=1, column=3)
    ttk.Label(levels, textvariable=app.reserve, style='CardMuted.TLabel').grid(row=2, column=0, columnspan=3, sticky='w', pady=(5, 0))
    label(levels, 'Tepe koruması açık.', style='CardMuted.TLabel').grid(row=3, column=0, columnspan=4, sticky='w', pady=(3, 0))
