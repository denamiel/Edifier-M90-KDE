"""Qt 6 controls using the active Plasma palette and widget style."""
import asyncio
import sys
from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QLabel,QPushButton,QComboBox,
    QSpinBox,QDoubleSpinBox,QCheckBox,QVBoxLayout,QHBoxLayout,QFormLayout,QGroupBox,
    QMessageBox,QSlider,QTabWidget)
from . import APP_ID, VERSION
from .bluez import execute, KNOWN_FIRMWARE
from .demo import Demo
from .protocol import SOURCES,PROFILES,SUB,FREQUENCIES

class Worker(QThread):
    result=Signal(object)
    failure=Signal(str)
    def __init__(self, backend,key,value):
        super().__init__();self.backend,self.key,self.value=backend,key,value
    def run(self):
        try:self.result.emit(asyncio.run(self.backend(self.key,self.value)))
        except Exception as e:self.failure.emit(str(e) or type(e).__name__)

class Window(QMainWindow):
    def __init__(self,demo=False):
        super().__init__();self.backend=Demo().execute if demo else execute
        self.demo=demo;self.worker=None;self.state={};self.buttons={};self.controls={};self.eq_controls=[]
        self.setWindowTitle("Edifier M90 KDE"+(" — simulation" if demo else ""))
        self.resize(650,460)
        root=QWidget();self.setCentralWidget(root);layout=QVBoxLayout(root)
        header=QHBoxLayout();title=QLabel("Edifier M90");font=title.font();font.setPointSize(font.pointSize()+7);font.setBold(True);title.setFont(font)
        header.addWidget(title);header.addStretch();self.refresh=QPushButton("Actualiser");self.refresh.setIcon(QIcon.fromTheme("view-refresh"));self.refresh.clicked.connect(lambda:self.start());header.addWidget(self.refresh);layout.addLayout(header)
        self.status=QLabel("Lecture à la demande ; aucune commande au démarrage.");self.status.setWordWrap(True);layout.addWidget(self.status)
        tabs=QTabWidget();layout.addWidget(tabs)
        general=QWidget();form=QFormLayout(general)
        self.add_row(form,"source","Entrée audio",self.combobox(SOURCES))
        self.volume=QSlider(Qt.Orientation.Horizontal);self.volume.setRange(0,50);self.volume_label=QLabel("—");self.volume.valueChanged.connect(lambda v:self.volume_label.setText(f"{v}/50"))
        box=QWidget();r=QHBoxLayout(box);r.setContentsMargins(0,0,0,0);r.addWidget(self.volume);r.addWidget(self.volume_label)
        self.add_row(form,"volume","Volume interne",box,self.volume)
        self.add_row(form,"profile","Profil sonore",self.combobox(PROFILES))
        self.add_row(form,"sub","Sortie caisson",self.combobox(SUB))
        for key,label in (("multipoint","Multipoint"),("power_save","Économie d'énergie"),("tone","Signal de connexion")):
            self.add_row(form,key,label,QCheckBox("Activé"))
        self.add_row(form,"timer","Arrêt programmé",self.combobox({0:"Désactivé",15:"15 minutes"}))
        tabs.addTab(general,"Commandes")
        eq=QWidget();eq_layout=QVBoxLayout(eq);eq_layout.addWidget(QLabel("Choisis le profil Custom, puis applique chaque bande séparément."))
        bands=QHBoxLayout();eq_layout.addLayout(bands)
        for i,f in enumerate(FREQUENCIES):
            col=QVBoxLayout(); lab=QLabel(f"{f} Hz");lab.setAlignment(Qt.AlignmentFlag.AlignHCenter);col.addWidget(lab)
            slider=QSlider(Qt.Orientation.Vertical);slider.setRange(-6,6);slider.setTickPosition(QSlider.TickPosition.TicksBothSides);col.addWidget(slider,alignment=Qt.AlignmentFlag.AlignHCenter)
            val=QLabel("0 dB");val.setAlignment(Qt.AlignmentFlag.AlignHCenter);slider.valueChanged.connect(lambda n,l=val:l.setText(f"{n/2:+.1f} dB"));col.addWidget(val);button=QPushButton("OK");button.setToolTip(f"Appliquer la bande {f} Hz");button.clicked.connect(lambda _,index=i:self.apply_eq(index));col.addWidget(button);self.eq_controls.append((slider,button));bands.addLayout(col)
        tabs.addTab(eq,"Égaliseur")
        info=QLabel("Préversion "+VERSION+" · Connexion locale BlueZ · Aucun appairage audio automatique.");info.setWordWrap(True);layout.addWidget(info)
        self.configure()
    def combobox(self,values):
        x=QComboBox()
        for v,label in values.items():x.addItem(label,v)
        return x
    def add_row(self,form,key,label,widget,control=None):
        row=QHBoxLayout();row.addWidget(widget,1);button=QPushButton("Appliquer");button.clicked.connect(lambda _,k=key:self.apply(k));row.addWidget(button);form.addRow(label,row);self.controls[key]=control or widget;self.buttons[key]=button
    def configure(self):
        busy=self.worker is not None and self.worker.isRunning()
        self.refresh.setEnabled(not busy)
        allowed=self.state.get("firmware")==KNOWN_FIRMWARE and not busy
        for key,control in self.controls.items():
            enable=allowed and self.state.get(key) is not None
            if key=="timer" and self.state.get(key) not in (0,15):enable=False
            control.setEnabled(enable);self.buttons[key].setEnabled(enable)
        for slider,button in self.eq_controls:
            enable=allowed and self.state.get("profile")==3 and self.state.get("eq") is not None
            slider.setEnabled(enable);button.setEnabled(enable)
    def show_state(self,state):
        self.state=state
        self.status.setText(f"Connecté · micrologiciel {state['firmware']} · dernière lecture confirmée" + (" · simulation" if self.demo else ""))
        if state.get("_notice"):self.status.setText(self.status.text()+" · "+state["_notice"])
        if state["firmware"]!=KNOWN_FIRMWARE:self.status.setText(self.status.text()+" · lecture seule")
        for key,control in self.controls.items():
            value=state.get(key)
            if value is None:continue
            if isinstance(control,QComboBox):control.setCurrentIndex(control.findData(value))
            elif isinstance(control,QCheckBox):control.setChecked(value)
            elif isinstance(control,QSlider):control.setValue(value)
        if state.get("eq"):
            for record,(slider,_) in zip(state["eq"],self.eq_controls):slider.setValue(record[3]-6)
    def failure(self,msg):
        self.state={};self.status.setText("Dernières valeurs non confirmées : "+msg+" · Actualise avant une nouvelle commande.")
    def finished(self):
        if self.worker:
            self.worker.deleteLater();self.worker=None
        self.configure()
    def start(self,key=None,value=None):
        if self.worker is not None:return
        self.status.setText("Lecture Bluetooth en cours…" if key is None else "Application et vérification du réglage…")
        self.worker=Worker(self.backend,key,value);self.worker.result.connect(self.show_state);self.worker.failure.connect(self.failure);self.worker.finished.connect(self.finished);self.worker.start();self.configure()
    def apply(self,key):
        c=self.controls[key]
        value=c.currentData() if isinstance(c,QComboBox) else c.isChecked() if isinstance(c,QCheckBox) else c.value()
        if value==self.state.get(key):return
        if key in ("volume","source") and not self.demo and QMessageBox.question(self,"Confirmer le réglage","Ce réglage peut modifier le niveau sonore ou la source. Continuer ?")!=QMessageBox.StandardButton.Yes:return
        self.start(key,value)
    def apply_eq(self,index):
        old=list(self.state["eq"][index]);old[3]=self.eq_controls[index][0].value()+6;self.start("eq",old)
    def closeEvent(self,event):
        if self.worker is not None:
            self.status.setText("Attends la fin de la liaison Bluetooth avant de fermer.");event.ignore()
        else:event.accept()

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
        w.start();QTimer.singleShot(100,finished)
    return app.exec()
if __name__=="__main__":sys.exit(main())
