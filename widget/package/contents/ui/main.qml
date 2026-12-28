import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.components as PC
import org.kde.kirigami as Kirigami
import org.denamiel.edifierm90 1.0

PlasmoidItem {
    id: root
    Plasmoid.icon: "io.github.denamiel.edifier-m90-kde"
    readonly property int backgroundMode: Plasmoid.configuration.backgroundMode
    readonly property Item wallpaperItem: {
        if (Plasmoid.formFactor !== PlasmaCore.Types.Planar || !Plasmoid.containment)
            return null
        var item=Plasmoid.containment.wallpaperGraphicsObject
        return item && typeof item.mapToItem==="function" ? item : null
    }
    readonly property bool glassReady: !!fullRepresentationItem && !!fullRepresentationItem.glassReady
    Plasmoid.backgroundHints: backgroundMode===1 || glassReady
        ? PlasmaCore.Types.NoBackground
        : backgroundMode===2 ? PlasmaCore.Types.DefaultBackground
        : PlasmaCore.Types.DefaultBackground | PlasmaCore.Types.ConfigurableBackground
    preferredRepresentation: Plasmoid.formFactor === PlasmaCore.Types.Planar ? fullRepresentation : compactRepresentation
    toolTipMainText: "Edifier M90 KDE"
    toolTipSubText: m90.message
    M90Controller { id: m90 }
    property bool detailed: Plasmoid.configuration.detailed
    property int pendingVolume: -1
    property int previousVolume: -1
    function has(key) { return m90.state[key] !== undefined && m90.state[key] !== null }
    function allowed(key) { return m90.available && !m90.busy && pendingVolume < 0 && has(key) }
    function change(key, value) { if (allowed(key) && m90.state[key] !== value) m90.change(key, value) }
    function requestVolume(value) {
        if (!allowed("volume") || value === m90.state.volume) return
        if (value - m90.state.volume >= 12) {
            previousVolume = m90.state.volume
            pendingVolume = value
        } else m90.change("volume", value)
    }
    Component.onCompleted: {
        m90.reportSmoke("root")
        if (Plasmoid.formFactor === PlasmaCore.Types.Planar) m90.refresh()
        if (m90.demo) {
            let config = Qt.createComponent("ConfigGeneral.qml")
            if (config.status === Component.Ready) {
                let page = config.createObject(null)
                if (page) {
                    page.cfg_showEq = true
                    page.cfg_backgroundMode = 2
                    page.cfg_blurStrength = 55
                    if (page.cfg_showEq && page.cfg_backgroundMode === 2 && page.cfg_blurStrength === 55) m90.reportSmoke("configuration chargée")
                    const current55 = page.blurPercentageText === "55\u00a0%"
                    page.cfg_blurStrength = 0
                    const current0 = page.blurPercentageText === "0\u00a0%"
                    page.cfg_blurStrength = 100
                    const current100 = page.blurPercentageText === "100\u00a0%"
                    if (current55 && current0 && current100)
                        m90.reportSmoke("pourcentage du flou confirmé 0 55 100")
                    page.destroy()
                }
            }
            Plasmoid.configuration.showEq = true
            Plasmoid.configuration.showMultipoint = true
            Plasmoid.configuration.showPowerSave = true
            Plasmoid.configuration.showTone = true
            Plasmoid.configuration.showTimer = true
            Plasmoid.configuration.detailed = false
            smokeTimer.start()
        }
    }
    onExpandedChanged: if (root.expanded) m90.refreshIfStale()
    Timer {
        id: smokeTimer; interval: 500; repeat: true
        property int stage: 0
        onTriggered: {
            if (stage === 0) {
                root.expanded = true
                m90.refreshIfStale()
                if (m90.available && root.has("volume") && m90.state.volume === 12) {
                    if (!root.detailed && Plasmoid.configuration.showEq) m90.reportSmoke("configuration appliquée")
                    Plasmoid.configuration.detailed = true
                    m90.reportSmoke("lecture simulée")
                    m90.change("profile", 3); stage = 1
                }
            } else if (stage === 1 && !m90.busy && m90.state.profile === 3 && root.has("eq")) {
                m90.reportSmoke("profil et EQ relus")
                let record = m90.state.eq[0]
                m90.changeEq(record[0], record[1], record[2], 8); stage = 2
            } else if (stage === 2 && !m90.busy && m90.state.eq[0][3] === 8) {
                m90.reportSmoke("EQ confirmé"); stop()
            } else if (stage === 2 && !m90.busy) {
                m90.reportSmoke("EQ non confirmé : " + m90.message); stop()
            }
        }
    }
    compactRepresentation: MouseArea {
        implicitWidth: Kirigami.Units.iconSizes.medium
        implicitHeight: Kirigami.Units.iconSizes.medium
        Accessible.name: root.toolTipMainText
        Accessible.role: Accessible.Button
        onClicked: root.expanded = !root.expanded
        Kirigami.Icon { anchors.fill: parent; source: Plasmoid.icon }
    }
    component SettingLabel: Item {
        id: settingLabel
        property string label
        property string symbol
        implicitWidth: root.detailed ? Kirigami.Units.gridUnit * 8 : Kirigami.Units.iconSizes.smallMedium
        implicitHeight: labels.implicitHeight
        RowLayout {
            id: labels
            anchors.fill: parent
            Kirigami.Icon {
                source: settingLabel.symbol
                Layout.preferredWidth: Kirigami.Units.iconSizes.smallMedium
                Layout.preferredHeight: Kirigami.Units.iconSizes.smallMedium
            }
            PC.Label { visible: root.detailed; text: settingLabel.label; Layout.fillWidth: true; elide: Text.ElideRight }
        }
        QQC2.ToolTip.visible: labelHover.hovered
        QQC2.ToolTip.text: label
        HoverHandler { id: labelHover }
    }
    component ChoiceRow: RowLayout {
        id: choiceRow
        property string key
        property string label
        property string symbol
        property var choices
        property var codes
        Layout.fillWidth: true
        SettingLabel { label: choiceRow.label; symbol: choiceRow.symbol }
        PC.ComboBox {
            implicitWidth: Kirigami.Units.gridUnit * 7
            implicitHeight: Kirigami.Units.gridUnit * 1.6
            Layout.fillWidth: true
            model: choiceRow.choices
            currentIndex: root.has(choiceRow.key) ? choiceRow.codes.indexOf(m90.state[choiceRow.key]) : -1
            enabled: root.allowed(choiceRow.key) && currentIndex >= 0
            Accessible.name: choiceRow.label
            onActivated: function(index) { root.change(choiceRow.key, choiceRow.codes[index]) }
        }
    }
    component ToggleRow: RowLayout {
        id: toggleRow
        property string key
        property string label
        property string symbol
        Layout.fillWidth: true
        SettingLabel { label: toggleRow.label; symbol: toggleRow.symbol }
        PC.Switch {
            Layout.alignment: Qt.AlignRight
            checked: root.has(toggleRow.key) && m90.state[toggleRow.key] === true
            enabled: root.allowed(toggleRow.key)
            Accessible.name: toggleRow.label
            text: root.detailed ? (checked ? "Activé" : "Désactivé") : ""
            onClicked: root.change(toggleRow.key, checked)
        }
    }
    fullRepresentation: Item {
        id: cardWrapper
        readonly property bool glassReady: glass.ready
        readonly property int padding: glassReady ? Kirigami.Units.largeSpacing : 0
        Layout.minimumWidth: Kirigami.Units.gridUnit * (root.detailed ? 17 : 10) + 2 * padding
        Layout.minimumHeight: Kirigami.Units.gridUnit * 4 + 2 * padding
        Layout.preferredWidth: Kirigami.Units.gridUnit * (root.detailed ? 23 : 15) + 2 * padding
        Layout.preferredHeight: Kirigami.Units.gridUnit * 15 + 2 * padding
        implicitWidth: Layout.preferredWidth
        implicitHeight: Layout.preferredHeight
        FrostedBackground {
            id: glass
            anchors.fill: parent
            wallpaper: root.wallpaperItem
            requested: root.backgroundMode === 2 && Plasmoid.formFactor === PlasmaCore.Types.Planar
            strength: Plasmoid.configuration.blurStrength / 100
            tintColor: Qt.rgba(Kirigami.Theme.backgroundColor.r, Kirigami.Theme.backgroundColor.g, Kirigami.Theme.backgroundColor.b, 0.55)
            onReadyChanged: if (m90.demo && ready) m90.reportSmoke("verre dépoli actif")
        }
        ColumnLayout {
        id: view
        anchors.fill: parent
        anchors.margins: cardWrapper.padding
        spacing: Kirigami.Units.smallSpacing
        Component.onCompleted: m90.reportSmoke("controls")
        RowLayout {
            Layout.fillWidth: true
            Kirigami.Icon { visible: Plasmoid.configuration.showTitle; source: Plasmoid.icon; Layout.preferredWidth: Kirigami.Units.iconSizes.medium; Layout.preferredHeight: Kirigami.Units.iconSizes.medium }
            PC.Label { visible: Plasmoid.configuration.showTitle; text: "Edifier M90"; font.weight: Font.DemiBold; Layout.fillWidth: true; elide: Text.ElideRight }
            Item { Layout.fillWidth: !Plasmoid.configuration.showTitle }
            Item {
                implicitWidth: refreshButton.implicitWidth
                implicitHeight: refreshButton.implicitHeight
                HoverHandler { id: refreshHover }
                QQC2.ToolTip.visible: refreshHover.hovered
                QQC2.ToolTip.text: "Actualiser\n" + m90.message
                PC.ToolButton {
                    id: refreshButton
                    anchors.fill: parent
                    icon.name: !m90.available && !m90.busy ? "dialog-warning" : "view-refresh"
                    Accessible.name: "Actualiser"
                    Accessible.description: m90.message
                    enabled: !m90.busy
                    onClicked: { root.pendingVolume = -1; m90.refresh() }
                }
            }
        }
        QQC2.ScrollView {
            id: scroll
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentWidth: availableWidth
            contentHeight: controlsList.implicitHeight
            QQC2.ScrollBar.horizontal.policy: QQC2.ScrollBar.AlwaysOff
            ColumnLayout {
                id: controlsList
                width: scroll.availableWidth
                spacing: Kirigami.Units.smallSpacing
                RowLayout {
                    visible: Plasmoid.configuration.showVolume
                    Layout.fillWidth: true
                    SettingLabel { label: "Volume"; symbol: "audio-volume-high" }
                    PC.Slider {
                        id: volume
                        Layout.fillWidth: true
                        from: 0; to: 50; stepSize: 1
                        value: root.has("volume") ? m90.state.volume : 0
                        enabled: root.allowed("volume")
                        Accessible.name: "Volume interne"
                        onMoved: volumeDelay.restart()
                        Timer { id: volumeDelay; interval: 300; repeat: false; onTriggered: if (!volume.pressed && volume.visible && volume.enabled) root.requestVolume(Math.round(volume.value)) }
                        onPressedChanged: if (!pressed && enabled) volumeDelay.restart(); else volumeDelay.stop()
                        Connections { target: m90; function onChanged() { volumeDelay.stop(); if (!volume.pressed && root.has("volume")) volume.value = m90.state.volume } }
                    }
                    PC.Label { text: root.has("volume") ? Math.round(volume.value) + "/50" : "—" }
                }
                RowLayout {
                    visible: root.pendingVolume >= 0
                    Layout.fillWidth: true
                    PC.Label { Layout.fillWidth: true; text: "Volume " + root.previousVolume + " → " + root.pendingVolume + " ?"; wrapMode: Text.Wrap }
                    PC.Button { text: "Oui"; onClicked: { let target = root.pendingVolume; let floor = root.previousVolume; root.pendingVolume = -1; m90.change("volume", target, floor) } }
                    PC.Button { text: "Non"; onClicked: { root.pendingVolume = -1; volume.value = m90.state.volume } }
                }
                ChoiceRow { visible: Plasmoid.configuration.showSource; key: "source"; label: "Entrée audio"; symbol: "audio-card"; choices: ["Bluetooth", "USB", "HDMI", "Optique", "AUX"]; codes: [1,2,3,4,5] }
                ChoiceRow { visible: Plasmoid.configuration.showProfile; key: "profile"; label: "Profil sonore"; symbol: "view-media-equalizer"; choices: ["Classic", "Monitor", "Dynamic", "Custom"]; codes: [0,1,2,3] }
                ChoiceRow { visible: Plasmoid.configuration.showSub; key: "sub"; label: "Sortie caisson"; symbol: "audio-speakers"; choices: ["Faible", "Moyen", "Élevé"]; codes: [0,1,2] }
                ToggleRow { visible: Plasmoid.configuration.showMultipoint; key: "multipoint"; label: "Multipoint"; symbol: "bluetooth" }
                ToggleRow { visible: Plasmoid.configuration.showPowerSave; key: "power_save"; label: "Économie d'énergie"; symbol: "preferences-system-power-management" }
                ToggleRow { visible: Plasmoid.configuration.showTone; key: "tone"; label: "Signal de connexion"; symbol: "preferences-desktop-notification" }
                ChoiceRow { visible: Plasmoid.configuration.showTimer; key: "timer"; label: "Arrêt programmé"; symbol: "chronometer"; choices: ["Désactivé", "15 min"]; codes: [0,15] }
                ColumnLayout {
                    visible: Plasmoid.configuration.showEq
                    Layout.fillWidth: true
                    PC.Label { text: m90.state.profile === 3 ? "Égaliseur (Custom)" : "Égaliseur : choisir Custom"; Layout.fillWidth: true; wrapMode: Text.Wrap }
                    Repeater {
                        model: 9
                        delegate: RowLayout {
                            id: band
                            required property int index
                            property var record: root.has("eq") && m90.state.eq.length === 9 ? m90.state.eq[index] : null
                            Layout.fillWidth: true
                            PC.Label { text: band.record ? (band.record[1]*256 + band.record[2]) + " Hz" : "—"; Layout.minimumWidth: Kirigami.Units.gridUnit * 4 }
                            PC.Slider {
                                id: gain
                                Layout.fillWidth: true
                                from: -6; to: 6; stepSize: 1
                                value: band.record ? band.record[3] - 6 : 0
                                enabled: root.allowed("eq") && m90.state.profile === 3 && band.record !== null
                                Accessible.name: "Bande " + (band.index + 1)
                                onMoved: eqDelay.restart()
                                onPressedChanged: if (!pressed && enabled) eqDelay.restart(); else eqDelay.stop()
                                Timer { id: eqDelay; interval: 300; onTriggered: {
                                    if (!gain.pressed && gain.visible && gain.enabled && band.record && band.record[3] !== Math.round(gain.value)+6) {
                                        m90.changeEq(band.record[0], band.record[1], band.record[2], Math.round(gain.value)+6)
                                    }
                                } }
                                Connections { target: m90; function onChanged() { eqDelay.stop(); if (!gain.pressed && band.record) gain.value = band.record[3] - 6 } }
                            }
                            PC.Label { text: band.record ? (gain.value/2).toFixed(1) + " dB" : "—"; Layout.minimumWidth: Kirigami.Units.gridUnit * 3 }
                        }
                    }
                }
            }
        }
        }
    }
}
