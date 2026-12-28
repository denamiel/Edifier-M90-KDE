import QtQuick
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami

Kirigami.FormLayout {
    property alias cfg_detailed: detailed.checked
    property alias cfg_showTitle: showTitle.checked
    property alias cfg_showVolume: showVolume.checked
    property alias cfg_showSource: showSource.checked
    property alias cfg_showProfile: showProfile.checked
    property alias cfg_showSub: showSub.checked
    property alias cfg_showMultipoint: showMultipoint.checked
    property alias cfg_showPowerSave: showPowerSave.checked
    property alias cfg_showTone: showTone.checked
    property alias cfg_showTimer: showTimer.checked
    property alias cfg_showEq: showEq.checked
    QQC2.CheckBox { id: detailed; Kirigami.FormData.label: "Présentation :"; text: "Afficher les libellés détaillés" }
    QQC2.CheckBox { id: showTitle; text: "Afficher le titre M90" }
    QQC2.CheckBox { id: showVolume; Kirigami.FormData.label: "Commandes visibles :"; text: "Volume interne" }
    QQC2.CheckBox { id: showSource; text: "Entrée audio" }
    QQC2.CheckBox { id: showProfile; text: "Profil sonore" }
    QQC2.CheckBox { id: showSub; text: "Sortie caisson" }
    QQC2.CheckBox { id: showMultipoint; text: "Multipoint" }
    QQC2.CheckBox { id: showPowerSave; text: "Économie d'énergie" }
    QQC2.CheckBox { id: showTone; text: "Signal de connexion" }
    QQC2.CheckBox { id: showTimer; text: "Arrêt programmé" }
    QQC2.CheckBox { id: showEq; text: "Égaliseur 9 bandes" }
    QQC2.Label { text: "Le fond se règle dans les options natives du widget sur le bureau."; wrapMode: Text.Wrap }
}
