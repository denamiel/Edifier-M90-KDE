import QtQuick
import QtQuick.Layouts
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
    property alias cfg_backgroundMode: background.currentIndex
    property alias cfg_blurStrength: blurLevel.value
    readonly property alias blurPercentageText: blurPercentage.text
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
    QQC2.ComboBox { id: background; Kirigami.FormData.label: "Fond du widget :"; model: ["Fond Plasma", "Aucun fond", "Verre dépoli"] }
    RowLayout {
        Kirigami.FormData.label: "Intensité du flou :"
        visible: background.currentIndex === 2
        Layout.fillWidth: true
        QQC2.Slider {
            id: blurLevel
            from: 0
            to: 100
            stepSize: 5
            snapMode: QQC2.Slider.SnapAlways
            live: true
            Layout.fillWidth: true
            Accessible.name: "Intensité du flou"
        }
        QQC2.Label {
            id: blurPercentage
            text: Math.round(blurLevel.value) + "\u00a0%"
            Layout.minimumWidth: Kirigami.Units.gridUnit * 3
            horizontalAlignment: Text.AlignRight
            Accessible.name: "Intensité actuelle : " + text
        }
    }
    QQC2.Label { visible: background.currentIndex === 2; text: "Le verre dépoli floute uniquement le papier peint situé derrière le widget sur le bureau. Dans un panneau ou si l’effet graphique est indisponible, le fond Plasma reste utilisé."; wrapMode: Text.Wrap; Layout.preferredWidth: Kirigami.Units.gridUnit * 20; Layout.fillWidth: true }
}
