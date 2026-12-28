#include <QCoreApplication>
#include <QQmlEngine>
#include <QQmlComponent>
#include <QDebug>
#include <QTimer>
#include <QVariantMap>
#include <memory>
int main(int argc,char **argv) {
    QCoreApplication app(argc,argv);
    qputenv("EDIFIER_WIDGET_SMOKE_TEST", "1");
    qputenv("EDIFIER_WIDGET_SMOKE_HELPER", argv[2]);
    QQmlEngine engine;
    engine.addImportPath(QString::fromLocal8Bit(argv[1]));
    QQmlComponent component(&engine);
    component.setData("import org.denamiel.edifierm90 1.0\nM90Controller {}",QUrl());
    std::unique_ptr<QObject> o(component.create());
    if (!o) { qWarning() << component.errors(); return 1; }
    if (o->property("busy").toBool() || o->property("available").toBool()) return 2;
    QMetaObject::invokeMethod(o.get(),"refresh");
    QTimer poll; int stage=0;
    QObject::connect(&poll,&QTimer::timeout,&app,[&] {
        if (o->property("busy").toBool()) return;
        auto state=o->property("state").toMap();
        if (!o->property("available").toBool()) { qWarning()<<o->property("message"); app.exit(3); return; }
        if(stage==0 && state.value("volume").toInt()==12) {
            QMetaObject::invokeMethod(o.get(),"change",Q_ARG(QString,"volume"),Q_ARG(QVariant,QVariant(40)),Q_ARG(int,-1));
            if(o->property("busy").toBool()) { app.exit(4); return; }
            QMetaObject::invokeMethod(o.get(),"change",Q_ARG(QString,"profile"),Q_ARG(QVariant,QVariant(3)),Q_ARG(int,-1));
            stage=1;
        } else if(stage==1 && state.value("profile").toInt()==3 && state.value("volume").toInt()==12) {
            QMetaObject::invokeMethod(o.get(),"change",Q_ARG(QString,"eq"),Q_ARG(QVariant,QVariant(QVariantList{0,0,62,8})),Q_ARG(int,-1)); stage=2;
        } else if(stage==2 && state.value("eq").toList()[0].toList()[3].toInt()==8) {
            qInfo()<<"Plugin QML : lecture, protection volume, profil et EQ simulés confirmés"; app.exit(0);
        } else app.exit(5);
    });
    poll.start(100);
    QTimer::singleShot(10000,&app,[&]{app.exit(6);});
    return app.exec();
}
