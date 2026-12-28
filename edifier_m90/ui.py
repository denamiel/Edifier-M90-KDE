"""Qt 6 controls using the active Plasma palette and widget style."""
import asyncio
import sys
from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QLabel,QPushButton,QComboBox,
    QSpinBox,QDoubleSpinBox,QCheckBox,QVBoxLayout,QHBoxLayout,QFormLayout,QGroupBox,
    QMessageBox,QSlider,QTabWidget)
from . import APP_ID, VERSION
from .bluez import ReuseBackend, KNOWN_FIRMWARE
from .demo import Demo
from .protocol import SOURCES,PROFILES,SUB,FREQUENCIES

class Worker(QThread):
    result=Signal(object)
    failure=Signal(str)
    def __init__(self, backend,key,value,approved_floor=None):
        super().__init__();self.backend,self.key,self.value=backend,key,value
        self.approved_floor=approved_floor
    def run(self):
        try:
            kwargs={"approved_floor":self.approved_floor} if self.approved_floor is not None else {}
            self.result.emit(asyncio.run(self.backend(self.key,self.value,**kwargs)))
        except Exception as e:self.failure.emit(str(e) or type(e).__name__)

class Window(QMainWindow):
    def __init__(self,demo=False):
        super().__init__();self.connection=None if demo else ReuseBackend()
        self.backend=Demo().execute if demo else self.connection.execute
        self.demo=demo;self.worker=None;self.state={};self.controls={};self.eq_controls=[];self.slider_timers=[]
        self.initial_read_started=False;self.initial_read_queued=False
        self.setWindowTitle("Edifier M90 KDE"+(" — simulation" if demo else ""))
        self.resize(550,420)
        root=QWidget();self.setCentralWidget(root);layout=QVBoxLayout(root)
        header=QHBoxLayout();title=QLabel("Edifier M90");font=title.font();font.setPointSize(font.pointSize()+7);font.setBold(True);title.setFont(font)
        header.addWidget(title);header.addStretch();self.refresh=QPushButton("Actualiser");self.refresh.setIcon(QIcon.fromTheme("view-refresh"));self.refresh.clicked.connect(lambda:self.start());header.addWidget(self.refresh);layout.addLayout(header)
        self.status=QLabel("Lecture automatique des réglages…");self.status.setWordWrap(True);layout.addWidget(self.status)
        tabs=QTabWidget();layout.addWidget(tabs)
        general=QWidget();form=QFormLayout(general)
        self.add_row(form,"source","Entrée audio",self.combobox(SOURCES))
        self.volume=QSlider(Qt.Orientation.Horizontal);self.volume.setRange(0,50);self.volume_label=QLabel("—");self.volume.valueChanged.connect(lambda v:self.volume_label.setText(f"{v}/50"))
        box=QWidget();r=QHBoxLayout(box);r.setContentsMargins(0,0,0,0);r.addWidget(self.volume);r.addWidget(self.volume_label)
        self.add_row(form,"volume","Volume interne",box,self.volume)
        self.add_row(form,"profile","Profil sonore",self.combobox(PROFILES))
        self.add_row(form,"sub","Sortie caisson",self.combobox(SUB))
        self.controls["sub"].setToolTip("Le M90 expose trois niveaux de sortie caisson : faible, moyen et élevé.")
        for key,label in (("multipoint","Multipoint"),("power_save","Économie d'énergie"),("tone","Signal de connexion")):
            self.add_row(form,key,label,QCheckBox("Activé"))
        self.add_row(form,"timer","Arrêt programmé",self.combobox({0:"Désactivé",15:"15 minutes"}))
        tabs.addTab(general,"Commandes")
        eq=QWidget();eq_layout=QVBoxLayout(eq);eq_layout.addWidget(QLabel("Choisis le profil Custom. Les réglages sont transmis au relâchement des curseurs."))
        bands=QHBoxLayout();eq_layout.addLayout(bands)
        for i,f in enumerate(FREQUENCIES):
            col=QVBoxLayout(); lab=QLabel(f"{f} Hz");lab.setAlignment(Qt.AlignmentFlag.AlignHCenter);col.addWidget(lab)
            slider=QSlider(Qt.Orientation.Vertical);slider.setRange(-6,6);slider.setTickPosition(QSlider.TickPosition.TicksBothSides);col.addWidget(slider,alignment=Qt.AlignmentFlag.AlignHCenter)
            val=QLabel("0 dB");val.setAlignment(Qt.AlignmentFlag.AlignHCenter);slider.valueChanged.connect(lambda n,l=val:l.setText(f"{n/2:+.1f} dB"));col.addWidget(val)
            self.eq_controls.append(slider);self.bind_slider(slider,lambda index=i:self.apply_eq(index));bands.addLayout(col)
        tabs.addTab(eq,"Égaliseur")
        info=QLabel("Préversion "+VERSION+" · Commandes directes · Vérification après chaque réglage.");info.setWordWrap(True);layout.addWidget(info)
        self.configure()
    def combobox(self,values):
        x=QComboBox()
        for v,label in values.items():x.addItem(label,v)
        x.setPlaceholderText("Non lu");x.setCurrentIndex(-1)
        return x
    def add_row(self,form,key,label,widget,control=None):
        c=control or widget
        self.controls[key]=c
        form.addRow(label,widget)
        if isinstance(c,QComboBox):
            # activated is emitted only by a user choice, not by setCurrentIndex.
            c.activated.connect(lambda _,k=key:self.apply(k))
        elif isinstance(c,QCheckBox):
            c.clicked.connect(lambda _,k=key:self.apply(k))
        elif isinstance(c,QSlider):
            self.bind_slider(c,lambda k=key:self.apply(k))
    def bind_slider(self,slider,callback):
        timer=QTimer(self);timer.setSingleShot(True);timer.setInterval(300)
        timer.timeout.connect(callback)
        self.slider_timers.append(timer)
        slider.sliderPressed.connect(timer.stop)
        slider.sliderReleased.connect(lambda:timer.start() if slider.isEnabled() else None)
        # actionTriggered handles keyboard/wheel actions, including track clicks.
        # Programmatic setValue used when reloading state does not emit it.
        slider.actionTriggered.connect(lambda _:timer.start() if slider.isEnabled() and not slider.isSliderDown() else None)
    def cancel_pending(self):
        for timer in self.slider_timers:timer.stop()
    def configure(self):
        busy=self.worker is not None
        self.refresh.setEnabled(not busy)
        allowed=self.state.get("firmware")==KNOWN_FIRMWARE and not busy
        for key,control in self.controls.items():
            enable=allowed and self.state.get(key) is not None
            if key=="timer" and self.state.get(key) not in (0,15):enable=False
            control.setEnabled(enable)
        for slider in self.eq_controls:
            slider.setEnabled(allowed and self.state.get("profile")==3 and self.state.get("eq") is not None)
    def show_state(self,state):
        partial=bool(state.get("_partial"))
        same_device=(self.state.get("name")==state.get("name") and
                     self.state.get("firmware")==state.get("firmware"))
        self.state=({**self.state,**state} if partial and same_device else dict(state))
        if "_notice" not in state:self.state.pop("_notice",None)
        status=f"M90 identifié · micrologiciel {state['firmware']}"
        status+=(" · Réglage relu (autres valeurs : lectures précédentes)" if partial else " · Lecture complète terminée")
        if self.demo:status+=" · simulation"
        if state.get("_notice"):status+=" · "+state["_notice"]
        if state["firmware"]!=KNOWN_FIRMWARE:status+=" · lecture seule"
        self.status.setText(status)
        # Repaint from merged confirmed state; no widget signal issues a write.
        for key,control in self.controls.items():
            value=self.state.get(key)
            if value is None:
                if isinstance(control,QComboBox):control.setCurrentIndex(-1)
                continue
            if isinstance(control,QComboBox):control.setCurrentIndex(control.findData(value))
            elif isinstance(control,QCheckBox):control.setChecked(value)
            elif isinstance(control,QSlider):control.setValue(value)
        if self.state.get("eq"):
            for record,slider in zip(self.state["eq"],self.eq_controls):slider.setValue(record[3]-6)
    def failure(self,msg):
        self.state={};self.status.setText("Dernières valeurs non confirmées : "+msg+" · Actualise avant une nouvelle commande.")
    def finished(self):
        if self.worker:
            self.worker.deleteLater();self.worker=None
        self.configure()
    def showEvent(self,event):
        super().showEvent(event)
        if not self.initial_read_started and not self.initial_read_queued:
            self.initial_read_queued=True
            QTimer.singleShot(0,self.initial_read)
    def initial_read(self):
        self.initial_read_queued=False
        if self.isVisible() and not self.initial_read_started:
            self.start()
    def start(self,key=None,value=None,approved_floor=None):
        if self.worker is not None:return
        self.initial_read_started=True
        self.cancel_pending()
        self.status.setText("Lecture Bluetooth en cours…" if key is None else "Application et vérification du réglage…")
        self.worker=Worker(self.backend,key,value,approved_floor);self.worker.result.connect(self.show_state);self.worker.failure.connect(self.failure);self.worker.finished.connect(self.finished);self.worker.start();self.configure()
    def apply(self,key):
        c=self.controls[key]
        if self.worker is not None or not c.isEnabled() or self.state.get(key) is None:return
        value=c.currentData() if isinstance(c,QComboBox) else c.isChecked() if isinstance(c,QCheckBox) else c.value()
        previous=self.state[key]
        if value==previous:return
        # A large sudden volume increase deserves one explicit confirmation.
        approved_floor=None
        if key=="volume" and not self.demo and value-previous>=12:
            self.cancel_pending()
            if QMessageBox.question(self,"Confirmer le volume",f"Augmenter le volume de {previous}/50 à {value}/50 ?")!=QMessageBox.StandardButton.Yes:
                c.setValue(previous)
                return
            approved_floor=previous
        self.start(key,value,approved_floor)
    def apply_eq(self,index):
        slider=self.eq_controls[index]
        if self.worker is not None or not slider.isEnabled() or not self.state.get("eq"):return
        old=list(self.state["eq"][index])
        gain=slider.value()+6
        if gain==old[3]:return
        old[3]=gain
        self.start("eq",old)
    def closeEvent(self,event):
        if self.worker is not None:
            self.status.setText("Attends la fin de la liaison Bluetooth avant de fermer.");event.ignore()
        else:
            self.cancel_pending();event.accept()

def main():
    demo="--demo" in sys.argv or "--smoke-test" in sys.argv
    smoke="--smoke-test" in sys.argv
    app=QApplication([sys.argv[0]]);app.setApplicationName("Edifier M90 KDE");app.setApplicationVersion(VERSION);app.setDesktopFileName(APP_ID);app.setWindowIcon(QIcon.fromTheme(APP_ID))
    w=Window(demo);w.show()
    if smoke:
        def finished():
            if w.worker is not None:QTimer.singleShot(100,finished);return
            valid = w.state.get("source")==2 and w.volume.value()==12 and w.controls["profile"].currentData()==0
            app.exit(0 if valid else 1)
        QTimer.singleShot(100,finished)
    try:return app.exec()
    finally:
        if w.connection is not None:w.connection.close()
if __name__=="__main__":sys.exit(main())
