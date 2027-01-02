#include <QObject>
#include <QProcess>
#include <QTimer>
#include <QJsonDocument>
#include <QJsonObject>
#include <QQmlExtensionPlugin>
#include <QtQml/qqml.h>
#include <QDateTime>
#include <QDebug>
#include <QVariantMap>
#include <cstdio>

class M90Controller : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool busy READ busy NOTIFY changed)
    Q_PROPERTY(bool available READ available NOTIFY changed)
    Q_PROPERTY(QVariantMap state READ state NOTIFY changed)
    Q_PROPERTY(QString message READ message NOTIFY changed)
    Q_PROPERTY(bool demo READ demo CONSTANT)
public:
    explicit M90Controller(QObject *parent = nullptr): QObject(parent) {
        process.setProcessChannelMode(QProcess::SeparateChannels);
        deadline.setSingleShot(true);
        deadline.setInterval(240000);
        connect(&deadline, &QTimer::timeout, this, [this] {
            stopping = true;
            fail(tr("Délai expiré ; actualise avant toute nouvelle commande."));
            process.terminate();
            QTimer::singleShot(20000, this, [this] { if (stopping && process.state() != QProcess::NotRunning) process.kill(); });
        });
        connect(&process, &QProcess::started, this, [this] { sendPending(); });
        connect(&process, &QProcess::readyReadStandardOutput, this, [this] {
            while (process.canReadLine()) {
                auto line = process.readLine();
                if (!active) continue;
                const auto doc = QJsonDocument::fromJson(line);
                if (!doc.isObject()) { fail(tr("Réponse invalide.")); continue; }
                const auto result = doc.object();
                if (!result.value("ok").toBool()) {
                    fail(result.value("message").toString(tr("État non confirmé.")));
                    continue;
                }
                const auto next = result.value("state").toObject().toVariantMap();
                if (next.value("name").toString() != "EDIFIER M90" || !next.contains("firmware")) {
                    fail(tr("Identification non confirmée.")); continue;
                }
                const bool partial = next.value("_partial").toBool();
                if (!partial || values.value("firmware") != next.value("firmware")) values.clear();
                values.remove("_notice");
                for (auto it = next.cbegin(); it != next.cend(); ++it) values.insert(it.key(), it.value());
                detail = partial ? tr("Réglage relu · autres valeurs : lecture précédente") : tr("Lecture confirmée");
                if (next.contains("_notice")) detail += " · " + next.value("_notice").toString();
                valid = true;
                stamp = QDateTime::currentMSecsSinceEpoch();
                active = false; deadline.stop(); emit changed();
            }
        });
        connect(&process, &QProcess::readyReadStandardError, this, [this] {
            // Only fixed, privacy-preserving diagnostics from the BLE engine.
            // Never forward arbitrary D-Bus paths or helper exception strings.
            const auto data = process.readAllStandardError();
            if (data.contains("libération non confirmée"))
                qWarning("Edifier M90 : libération de la liaison BLE non confirmée.");
            if (data.contains("résultat de connexion inconnu"))
                qWarning("Edifier M90 : résultat de connexion BLE inconnu.");
        });
        connect(&process, &QProcess::errorOccurred, this, [this](QProcess::ProcessError error) {
            if (error == QProcess::FailedToStart) fail(tr("Moteur du widget indisponible."));
        });
        connect(&process, qOverload<int,QProcess::ExitStatus>(&QProcess::finished), this,
                [this](int, QProcess::ExitStatus) { if (active) fail(tr("Connexion interrompue ; commande non confirmée.")); if (stopping) { stopping=false; emit changed(); } });
    }
    ~M90Controller() override {
        disconnect(&process, nullptr, this, nullptr);
        if (process.state() != QProcess::NotRunning) {
            process.closeWriteChannel();
            process.terminate();
            if (!process.waitForFinished(700)) { process.kill(); process.waitForFinished(200); }
        }
    }
    bool busy() const { return active || stopping; }
    bool available() const { return valid && values.value("firmware").toString() == "2.5.1"; }
    QVariantMap state() const { return values; }
    QString message() const { return detail; }
    bool demo() const { return qEnvironmentVariableIntValue("EDIFIER_WIDGET_SMOKE_TEST") == 1; }
    Q_INVOKABLE void reportSmoke(const QString &stage) const {
        if (demo()) { std::fprintf(stderr,"EdifierWidget smoke: %s\n",qPrintable(stage)); std::fflush(stderr); }
    }
    Q_INVOKABLE void refresh() { start({}); }
    Q_INVOKABLE void refreshIfStale() {
        if (!valid || QDateTime::currentMSecsSinceEpoch() - stamp > 30000) refresh();
    }
    Q_INVOKABLE void changeEq(int index, int hi, int lo, int gain) {
        change(QStringLiteral("eq"), QVariantList{index, hi, lo, gain});
    }
    Q_INVOKABLE void change(const QString &key, const QVariant &value, int approvedFloor = -1) {
        if (!available() || active || !values.contains(key) || values.value(key).isNull()) return;
        if (!QStringList{"volume","source","profile","sub","multipoint","power_save","tone","timer","eq"}.contains(key)) return;
        if (key == "eq" && values.value("profile").toInt() != 3) return;
        QJsonObject req{{"key",key},{"value",QJsonValue::fromVariant(value)}};
        if (key == "volume") {
            const int previous = values.value(key).toInt();
            const int target = value.toInt();
            if (target < 0 || target > 50 || target == previous) return;
            if (target - previous >= 12) {
                if (approvedFloor != previous) return;
                req.insert("approved_floor", approvedFloor);
            }
        }
        start(req);
    }
signals:
    void changed();
private:
    void sendPending() {
        if (active && !pending.isEmpty()) { process.write(pending); pending.clear(); }
    }
    void start(const QJsonObject &req) {
        if (active || stopping || process.state() == QProcess::Starting) return;
        active = true;
        pending = QJsonDocument(req).toJson(QJsonDocument::Compact) + '\n';
        detail = req.isEmpty() ? tr("Lecture Bluetooth…") : tr("Application et vérification…");
        emit changed(); deadline.start();
        if (process.state() == QProcess::Running) { sendPending(); return; }
        if (demo()) {
            process.setProgram("/usr/bin/python3");
            process.setArguments({qEnvironmentVariable("EDIFIER_WIDGET_SMOKE_HELPER"), "--demo"});
        } else {
            process.setProgram("/usr/libexec/edifier-m90-kde-widget-helper");
            process.setArguments({});
        }
        process.start();
    }
    void fail(const QString &error) {
        pending.clear(); valid = false; active = false; deadline.stop();
        detail = tr("Non confirmé : ") + error; emit changed();
    }
    QProcess process;
    QTimer deadline;
    QByteArray pending;
    QVariantMap values;
    QString detail = tr("Actualise pour lire les enceintes.");
    bool active = false, valid = false, stopping = false;
    qint64 stamp = 0;
};

class EdifierPlugin : public QQmlExtensionPlugin {
    Q_OBJECT
    Q_PLUGIN_METADATA(IID QQmlExtensionInterface_iid)
public:
    void registerTypes(const char *uri) override {
        qmlRegisterType<M90Controller>(uri, 1, 0, "M90Controller");
    }
};
#include "controller.moc"
