"""Qt settings window with custom audio controls and the existing process controller."""
from pathlib import Path
import argparse
import signal
import sys

from PySide6.QtCore import Qt, QTimer, QRectF, QEvent, QSignalBlocker
from PySide6.QtGui import QColor, QIcon, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication, QWidget, QFrame, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QComboBox, QSlider, QAbstractButton, QSizePolicy, QDialog, QMessageBox, QInputDialog,
)
import UserEQ
import MusicEQ
from Application import Application as Controller
from LabAudio import ROOT, integrity
from Locale import LANGUAGES

BG = '#101419'
PANEL = '#191f27'
TEXT = '#f1f5f8'
MUTED = '#8d9ba9'
GREEN = '#a4e681'


class Value:
    """Controller value backed by a Qt widget, with silent programmatic updates."""
    def __init__(self, getter, setter):
        self.getter, self.setter = getter, setter

    def get(self):
        return self.getter()

    def set(self, value):
        self.setter(value)


def set_silently(widget, setter, value):
    blocker = QSignalBlocker(widget)
    setter(value)
    del blocker


class Caption:
    def __init__(self, language, widget, text=''):
        self.language, self.widget = language, widget
        self.raw = text
        language.callbacks.append(self.refresh)
        self.refresh()

    def refresh(self):
        self.widget.setText(self.language.t(self.raw))

    def set(self, text):
        self.raw = str(text)
        self.refresh()

    def get(self):
        return self.language.t(self.raw)


class Slider(QSlider):
    """Half-dB slider with a zero marker, continuous track and a circular handle."""
    def __init__(self, vertical=False, low=-12, high=12, parent=None):
        super().__init__(Qt.Orientation.Vertical if vertical else Qt.Orientation.Horizontal, parent)
        self.setRange(int(low * 2), int(high * 2))
        self.setSingleStep(1)
        self.setPageStep(2)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        if vertical:
            self.setMinimumSize(32, 112)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        else:
            self.setMinimumHeight(28)
        self.valueChanged.connect(self.update)

    def coordinate(self, value):
        proportion = (value - self.minimum()) / (self.maximum() - self.minimum())
        if self.orientation() == Qt.Orientation.Vertical:
            return 10 + (1 - proportion) * (self.height() - 20)
        return 10 + proportion * (self.width() - 20)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        vertical = self.orientation() == Qt.Orientation.Vertical
        where, zero = self.coordinate(self.value()), self.coordinate(0)
        middle = self.width() / 2 if vertical else self.height() / 2
        p.setPen(QPen(QColor('#34404c'), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        if vertical:
            p.drawLine(int(middle), 10, int(middle), self.height() - 10)
        else:
            p.drawLine(10, int(middle), self.width() - 10, int(middle))
        p.setPen(QPen(QColor(GREEN if self.isEnabled() else '#64715f'), 4,
                      Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        if vertical:
            p.drawLine(int(middle), int(zero), int(middle), int(where))
        else:
            p.drawLine(10, int(middle), int(where), int(middle))
        if vertical:
            p.setPen(QPen(QColor('#64717e'), 1))
            p.drawLine(int(middle) - 8, int(zero), int(middle) - 5, int(zero))
            p.drawLine(int(middle) + 5, int(zero), int(middle) + 8, int(zero))
        center_x, center_y = (middle, where) if vertical else (where, middle)
        if self.hasFocus():
            p.setPen(QPen(QColor(GREEN), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QRectF(center_x - 9, center_y - 9, 18, 18))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor('#d2f3bc' if self.isEnabled() else '#64717e'))
        p.drawEllipse(QRectF(center_x - 6, center_y - 6, 12, 12))

    def position_from_event(self, event):
        if self.orientation() == Qt.Orientation.Vertical:
            proportion = 1 - (event.position().y() - 10) / max(1, self.height() - 20)
        else:
            proportion = (event.position().x() - 10) / max(1, self.width() - 20)
        self.setValue(round(self.minimum() + max(0, min(1, proportion)) * (self.maximum() - self.minimum())))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.setFocus()
            self.setSliderDown(True)
            self.position_from_event(event)
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.isSliderDown():
            self.position_from_event(event)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self.setSliderDown(False)
        super().mouseReleaseEvent(event)


class Switch(QAbstractButton):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(38, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggled.connect(self.update)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(GREEN if self.isChecked() else '#3a4653'))
        p.drawRoundedRect(QRectF(1, 2, 36, 18), 9, 9)
        p.setBrush(QColor('#152310' if self.isChecked() else '#c3cdd5'))
        p.drawEllipse(QRectF(21 if self.isChecked() else 4, 5, 12, 12))
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(GREEN), 1))
            p.drawRoundedRect(QRectF(0, 0, 37, 21), 10, 10)


class ButtonAdapter:
    def __init__(self, window, widget=None, caption=None):
        self.window, self.widget, self.caption = window, widget, caption

    def configure(self, **kwargs):
        if 'text' in kwargs and self.caption:
            self.caption.set(kwargs['text'])
        if self.widget and 'state' in kwargs:
            self.widget.setEnabled(kwargs['state'] != 'disabled')
        self.window.refresh_power()


class ComboAdapter:
    def __init__(self, widget):
        self.widget = widget

    def __setitem__(self, key, values):
        if key != 'values':
            raise KeyError(key)
        blocker = QSignalBlocker(self.widget)
        self.widget.clear()
        self.widget.addItems(values)
        del blocker

    def current(self, index=None):
        if index is None:
            return self.widget.currentIndex()
        set_silently(self.widget, self.widget.setCurrentIndex, index)

    def select_text(self, text):
        index = self.widget.findText(text)
        self.widget.setPlaceholderText(text if index < 0 else '')
        self.current(index)


class Root:
    def __init__(self, window):
        self.window = window

    def after(self, milliseconds, function):
        QTimer.singleShot(milliseconds, self.window, function)

    def withdraw(self):
        self.window.hide()

    def deiconify(self):
        self.window.showNormal()

    def lift(self):
        self.window.raise_()
        self.window.activateWindow()

    def quit(self):
        QApplication.instance().quit()


class Dialogs:
    def __init__(self, window):
        self.window = window

    def showerror(self, title, message, **kwargs):
        QMessageBox.warning(self.window, title, message)

    showwarning = showerror

    def askstring(self, title, message, **kwargs):
        value, accepted = QInputDialog.getText(self.window, title, message)
        return value if accepted else None


class Window(QWidget, Controller):
    def __init__(self, settings_path, preview=False, start_hidden=False, instance=None, processing="classic"):
        self.processing_mode=processing
        QWidget.__init__(self)
        Controller.initialize(self, Root(self), settings_path, preview, start_hidden, instance)
        self.setObjectName('ozixWindow')
        self.setWindowTitle('Ozix Spatial Audio')
        self.resize(800, 600)
        self.setMinimumSize(740, 560)
        self.setWindowIcon(QIcon(str(ROOT / 'icons/128.png')))
        dialogs = self.locale.dialogs(Dialogs(self))
        self.messagebox = self.simpledialog = dialogs
        self.setStyleSheet('''
            QWidget#ozixWindow { background: #101419; color: #f1f5f8; }
            QWidget { color: #f1f5f8; font-family: "Inter", "Noto Sans", sans-serif; font-size: 13px; }
            QLabel { background: transparent; }
            QLabel[role="muted"] { color: #8d9ba9; }
            QFrame[role="card"] { background: #191f27; border: 1px solid #252e38; border-radius: 14px; }
            QPushButton { background: #242d37; border: 1px solid #35404b; border-radius: 8px; padding: 8px 15px; }
            QPushButton:hover { background: #303d49; border-color: #506171; }
            QPushButton:focus { border-color: #a4e681; }
            QPushButton:disabled { color: #61707d; background: #202731; border-color: #29333d; }
            QPushButton[role="primary"] { background: #a4e681; color: #172310; border: 1px solid #a4e681; font-weight: 600; }
            QPushButton[role="primary"]:hover { background: #b7ee99; }
            QPushButton[role="quiet"] { background: transparent; border-color: transparent; color: #a4b3c0; padding: 5px 8px; }
            QPushButton[role="quiet"]:hover { background: #232e38; color: #f1f5f8; }
            QComboBox { background: #232c36; border: 1px solid #35414d; border-radius: 8px; padding: 7px 12px; min-height: 18px; }
            QComboBox:focus { border-color: #a4e681; }
            QComboBox::drop-down { border: none; width: 22px; }
            QComboBox QAbstractItemView { background: #202a34; color: #f1f5f8; selection-background-color: #3a5237; padding: 4px; }
            QToolTip { color: #e8f2e3; background: #26332c; border: 1px solid #536a4c; padding: 5px; }
            QDialog { background: #191f27; }
            QLineEdit { background: #232c36; border: 1px solid #536171; padding: 8px; }
        ''')
        self.build()
        self.refresh_profiles()
        self.fill(self.document['current'])
        self.locale.callbacks.append(self.refresh_power)
        self.refresh_power()
        if self.settings_error and not preview:
            QTimer.singleShot(0, lambda: self.messagebox.showwarning('Ayar okunamadı', self.settings_error))
        QTimer.singleShot(300, self.poll)

    def label(self, raw, role=None, size=None, bold=False):
        label = QLabel()
        if role:
            label.setProperty('role', role)
        if size:
            label.setStyleSheet(f'font-size: {size}px; font-weight: {600 if bold else 400};')
        Caption(self.locale, label, raw)
        return label

    def button(self, raw, callback, role=None):
        button = QPushButton()
        caption = Caption(self.locale, button, raw)
        if role:
            button.setProperty('role', role)
        button.clicked.connect(callback)
        return button, caption

    def build(self):
        base = QVBoxLayout(self)
        base.setContentsMargins(26, 22, 26, 18)
        base.setSpacing(18)
        header = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(self.windowIcon().pixmap(40, 40))
        header.addWidget(icon)
        brand = QVBoxLayout()
        brand.setSpacing(1)
        brand.addWidget(self.label('Ozix', size=23, bold=True))
        brand.addWidget(self.label('Uzamsal ses', 'muted', 12))
        header.addLayout(brand)
        header.addStretch()
        self.language_widget = QComboBox()
        self.language_widget.addItems(list(LANGUAGES))
        self.language_widget.setCurrentText(next(k for k, v in LANGUAGES.items() if v == self.locale.code))
        self.language_selection = Value(self.language_widget.currentText,
            lambda value: set_silently(self.language_widget, self.language_widget.setCurrentText, value))
        self.language_widget.currentIndexChanged.connect(self.change_language)
        header.addWidget(self.language_widget)
        self.power, self.power_caption = self.button('Başlat', self.toggle_power, 'primary')
        self.power.setMinimumWidth(94)
        header.addWidget(self.power)
        base.addLayout(header)

        output = QHBoxLayout()
        badge = self.label('7.1 → Stereo', size=12, bold=True)
        badge.setStyleSheet('font-size: 12px; color: #a4e681; background: #203022; border-radius: 6px; padding: 5px 9px;')
        self.mode_badge=badge
        output.addWidget(badge)
        output.addWidget(self.label('BlackShark V3 X', 'muted', 12))
        output.addStretch()
        output.addWidget(self.label('48 kHz', 'muted', 12))
        base.addLayout(output)

        card = QFrame()
        card.setProperty('role', 'card')
        eq = QVBoxLayout(card)
        eq.setContentsMargins(18, 16, 18, 14)
        eq.setSpacing(12)
        top = QHBoxLayout()
        top.addWidget(self.label('Ekolayzır', size=16, bold=True))
        top.addStretch()
        self.profile_widget = QComboBox()
        self.profile_widget.setMinimumWidth(160)
        self.profile_widget.setAccessibleName(self.locale.t('Profil'))
        self.combo = ComboAdapter(self.profile_widget)
        self.selection = Value(self.profile_widget.currentText, self.combo.select_text)
        self.profile_widget.activated.connect(self.load_preset)
        top.addWidget(self.profile_widget)
        save, _ = self.button('Ayarı kaydet', self.save_preset, 'quiet')
        reset, _ = self.button('Düzleştir', self.flatten, 'quiet')
        top.addWidget(save)
        top.addWidget(reset)
        self.eq_switch = Switch()
        self.enabled = self.switch_value(self.eq_switch)
        self.eq_switch.setAccessibleName(self.locale.t('EQ etkin'))
        self.eq_switch.toggled.connect(self.dirty)
        top.addWidget(self.eq_switch)
        eq.addLayout(top)

        bands = QHBoxLayout()
        bands.setSpacing(6)
        self.gains, self.values, self.sliders, self.band_labels = [], [], [], []
        for hz in UserEQ.FREQUENCIES:
            column = QVBoxLayout()
            column.setSpacing(6)
            number = QLabel()
            number.setAlignment(Qt.AlignmentFlag.AlignCenter)
            number.setStyleSheet('font-size: 12px; color: #d3e2d0;')
            self.values.append(Caption(self.locale, number))
            column.addWidget(number)
            slider = Slider(vertical=True)
            slider.setAccessibleName(f'{hz} Hz')
            slider.valueChanged.connect(self.dirty)
            self.sliders.append(slider)
            self.gains.append(self.slider_value(slider))
            column.addWidget(slider, 1)
            frequency = QLabel(str(hz) if hz < 1000 else str(hz // 1000) + 'k')
            frequency.setAlignment(Qt.AlignmentFlag.AlignCenter)
            frequency.setStyleSheet('color: #8999a8; font-size: 12px;')
            self.band_labels.append(frequency)
            column.addWidget(frequency)
            bands.addLayout(column, 1)
        eq.addLayout(bands, 1)

        toggles = QHBoxLayout()
        toggles.setSpacing(10)
        self.auto_switch, self.center_switch = Switch(), Switch()
        self.auto = self.switch_value(self.auto_switch)
        self.center = self.switch_value(self.center_switch)
        for widget, title in [(self.auto_switch, 'Otomatik seviye payı'), (self.center_switch, 'Merkez düzeltmesi (+4 dB)')]:
            widget.toggled.connect(self.dirty)
            widget.setAccessibleName(self.locale.t(title))
            toggles.addWidget(widget)
            toggles.addWidget(self.label(title, 'muted', 12))
            toggles.addSpacing(12)
        toggles.addStretch()
        eq.addLayout(toggles)
        base.addWidget(card, 1)

        levels = QHBoxLayout()
        levels.setSpacing(24)
        for title, low, key in [('Ön seviye', -24, 'preamp'), ('Çıkış seviyesi', -12, 'output')]:
            panel = QVBoxLayout()
            panel.setSpacing(4)
            row = QHBoxLayout()
            row.addWidget(self.label(title, 'muted', 12))
            row.addStretch()
            text = QLabel()
            setattr(self, key + '_text', Caption(self.locale, text))
            row.addWidget(text)
            if key == 'output':
                reset_output, _ = self.button('Sıfırla', lambda: self.output.set(0.) or self.dirty(), 'quiet')
                reset_output.setToolTip(self.locale.t('Referans seviye'))
                row.addWidget(reset_output)
            panel.addLayout(row)
            slider = Slider(low=low, high=0)
            slider.valueChanged.connect(self.dirty)
            setattr(self, key, self.slider_value(slider))
            panel.addWidget(slider)
            levels.addLayout(panel, 1)
        base.addLayout(levels)
        details = QHBoxLayout()
        reserve_label = QLabel()
        reserve_label.setStyleSheet('font-size: 11px; color: #81919f;')
        self.reserve = Caption(self.locale, reserve_label)
        details.addWidget(reserve_label)
        details.addStretch()
        details.addWidget(self.label('Tepe koruması açık.', 'muted', 11))
        base.addLayout(details)

        footer = QHBoxLayout()
        status = QLabel()
        status.setWordWrap(True)
        status.setStyleSheet('color: #9cabb8; font-size: 12px;')
        self.status = Caption(self.locale, status, 'Ön izleme: ses motoru kapalı.' if self.preview else 'Hazır. Başlat ile ses çıkışını aç.')
        footer.addWidget(status, 1)
        advanced, _ = self.button('Gelişmiş', self.toggle_advanced, 'quiet')
        footer.addWidget(advanced)
        apply, _ = self.button('Uygula ve kaydet', self.apply, 'primary')
        footer.addWidget(apply)
        base.addLayout(footer)
        self.start_button = ButtonAdapter(self)
        self.stop_button = ButtonAdapter(self)
        self.advanced = QDialog(self)
        self.advanced.setWindowTitle(self.locale.t('Gelişmiş'))
        self.advanced.resize(480, 300)
        advanced_layout = QVBoxLayout(self.advanced)
        advanced_layout.setContentsMargins(20, 20, 20, 20)
        advanced_layout.addWidget(self.label('Ses işleme', size=16, bold=True))
        self.processing_widget=QComboBox()
        self.processing_widget.addItems([self.locale.t('Klasik'),self.locale.t('Music adayı (deneysel)')])
        self.processing_widget.setCurrentIndex(1 if self.processing_mode=='music' else 0)
        self.processing_widget.currentIndexChanged.connect(self.change_processing)
        advanced_layout.addWidget(self.processing_widget)
        warning=self.label('Modu değiştirmek için sesi durdur. Music adayı daha yüksek gelebilir.', 'muted')
        warning.setWordWrap(True)
        advanced_layout.addWidget(warning)
        advanced_layout.addWidget(self.label('Oyun tanılaması', size=16, bold=True))
        hint = self.label('Son dakika oyun sesini yalnız isteğinle kaydet.', 'muted')
        hint.setWordWrap(True)
        advanced_layout.addWidget(hint)
        game, game_caption = self.button('Oyunu izle', lambda: self.measure(game=True))
        game.setEnabled(False)
        advanced_layout.addWidget(game)
        self.game_button = ButtonAdapter(self, game, game_caption)
        exit_button, _ = self.button('Çıkış', self.quit, 'quiet')
        advanced_layout.addWidget(exit_button)
        self.locale.callbacks.append(self.refresh_accessibility)
        self.update_processing_labels()

    def refresh_accessibility(self):
        self.profile_widget.setAccessibleName(self.locale.t('Profil'))
        self.eq_switch.setAccessibleName(self.locale.t('EQ etkin'))
        self.auto_switch.setAccessibleName(self.locale.t('Otomatik seviye payı'))
        self.center_switch.setAccessibleName(self.locale.t('Merkez düzeltmesi (+4 dB)'))
        self.advanced.setWindowTitle(self.locale.t('Gelişmiş'))
        self.update_processing_labels()
        blocker=QSignalBlocker(self.processing_widget)
        self.processing_widget.setItemText(0,self.locale.t('Klasik'))
        self.processing_widget.setItemText(1,self.locale.t('Music adayı (deneysel)'))
        del blocker

    def change_processing(self,index):
        if self.child and self.child.poll() is None:
            blocker=QSignalBlocker(self.processing_widget)
            self.processing_widget.setCurrentIndex(1 if self.processing_mode=='music' else 0)
            del blocker
            return
        self.processing_mode='music' if index==1 else 'classic'
        self.update_processing_labels()
        self.dirty()
        self.status.set('Music adayı seçildi. Rahat bir ses seviyesiyle başlat.' if index==1 else 'Klasik işleme seçildi.')

    def update_processing_labels(self):
        music=self.processing_mode=='music'
        self.mode_badge.setText(self.locale.t('Music · Deneysel') if music else '7.1 → Stereo')
        for label,hz in zip(self.band_labels,MusicEQ.FREQUENCIES if music else UserEQ.FREQUENCIES):
            label.setText(str(hz) if hz<1000 else str(hz//1000)+'k')
        self.auto_switch.setEnabled(not music)
        self.auto_switch.setToolTip(self.locale.t('Music modunda seviye payını tepe koruması yönetir.') if music else '')

    def slider_value(self, widget):
        return Value(lambda: widget.value() / 2,
                     lambda number: set_silently(widget, widget.setValue, round(number * 2)))

    def switch_value(self, widget):
        return Value(widget.isChecked, lambda enabled: set_silently(widget, widget.setChecked, bool(enabled)))

    def show(self):
        self.start_hidden=False
        QWidget.showNormal(self)
        if not self.preview:
            self.raise_()
            self.activateWindow()

    def toggle_power(self):
        if self.child and self.child.poll() is None:
            self.stop()
        else:
            self.start()
        self.refresh_power()

    def refresh_power(self):
        if not hasattr(self, 'power'):
            return
        active = bool(self.child and self.child.poll() is None)
        self.power_caption.set('Durdur' if active else 'Başlat')
        self.power.setEnabled(not self.preview and not self.closing)
        if hasattr(self,'processing_widget'):self.processing_widget.setEnabled(not active)

    def toggle_advanced(self):
        self.advanced.show()
        self.advanced.raise_()

    def poll(self):
        Controller.poll(self)
        self.refresh_power()

    def closeEvent(self, event):
        event.ignore()
        Controller.close(self)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and self.isMinimized() and self.tray and self.tray.ready:
            QTimer.singleShot(0, self.hide)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Ozix Spatial Audio')
    parser.add_argument('--check-files', action='store_true')
    parser.add_argument('--preview', action='store_true')
    parser.add_argument('--tray', action='store_true')
    parser.add_argument('--start', action='store_true')
    parser.add_argument('--settings', type=Path)
    parser.add_argument('--music-candidate',action='store_true')
    args = parser.parse_args(argv)
    instance = window = None
    try:
        integrity()
        if args.check_files:
            print('Package files verified. Audio was not started.')
            return 0
        if not args.preview:
            from Instance import Instance
            instance = Instance()
            if not instance.owner:
                if not args.tray:
                    instance.show_existing()
                return 0
        app = QApplication.instance() or QApplication(['ozix-spatial-audio'])
        app.setApplicationName('Ozix Spatial Audio')
        app.setWindowIcon(QIcon(str(ROOT/'icons/128.png')))
        app.setDesktopFileName('ozix-spatial-audio')
        app.setQuitOnLastWindowClosed(False)
        window = Window(args.settings or UserEQ.config_path(), args.preview, args.tray, instance, processing="music" if args.music_candidate else "classic")
        if not args.preview:
            window.attach_tray()
        if not args.tray or args.preview:
            window.show()
        if args.start and not args.preview:
            QTimer.singleShot(400, window.start)
        def stop_signal(_number, _frame):
            window.quit()
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            signal.signal(sig, stop_signal)
        # Wake Python periodically so desktop session shutdown signals are handled.
        wake = QTimer()
        wake.timeout.connect(lambda: None)
        wake.start(250)
        return app.exec()
    finally:
        if window:
            window.cleanup()
            window.deleteLater()
        if instance:
            instance.close()


if __name__ == '__main__':
    raise SystemExit(main())
