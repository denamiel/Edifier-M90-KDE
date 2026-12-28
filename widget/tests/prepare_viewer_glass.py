import sys,json,pathlib
work=pathlib.Path(sys.argv[1])
meta=work/'containment/metadata.json'
obj=json.loads(meta.read_text())
obj['KPlugin']['Id']='org.denamiel.edifierm90.qacontainment'
obj['KPlugin']['Name']='Edifier M90 KDE QA desktop containment'
meta.write_text(json.dumps(obj))
main=work/'containment/contents/ui/main.qml'
s=main.read_text()
needle='ContainmentItem {\n    id: root'
assert s.count(needle)==1
s=s.replace(needle,needle+'''
    Item {
        id: qaWallpaper
        anchors.fill: parent
        z: -10000
        Rectangle { anchors.fill: parent; color: "black" }
        Repeater {
            model: Math.ceil(qaWallpaper.width/8)
            Rectangle { required property int index; x: index*8; width:4; height:qaWallpaper.height; color:"white" }
        }
    }
    Timer {
        interval: 1000; running: true; repeat: false
        onTriggered: {
            Plasmoid.containment.wallpaperGraphicsObject=qaWallpaper
            console.info("EDIFIER_KDE_QA wallpaper assigned",Plasmoid.containment.wallpaperGraphicsObject===qaWallpaper)
        }
    }
''')
main.write_text(s)
config=work/'widget/contents/config/main.xml'
s=config.read_text().replace('<entry name="backgroundMode" type="Int"><default>0','<entry name="backgroundMode" type="Int"><default>2')
config.write_text(s)
main=work/'widget/contents/ui/main.qml'
s=main.read_text()
needle='        ColumnLayout {\n        id: view'
assert s.count(needle)==1
# Only instrument the temporary applet, never the distributed source.
instrument='''
        Timer {
            interval: 1500; running: true; repeat:true; property int phase:0
            onTriggered: {
                if (phase===3) {
                    Plasmoid.configuration.backgroundMode=1
                    phase=4
                    return
                } else if (phase===4) {
                    console.info("EDIFIER_KDE_QA transparent", !glass.ready && Plasmoid.backgroundHints===PlasmaCore.Types.NoBackground)
                    Plasmoid.configuration.backgroundMode=0
                    phase=5
                    return
                } else if (phase===5) {
                    console.info("EDIFIER_KDE_QA standard", !glass.ready && Plasmoid.backgroundHints===(PlasmaCore.Types.DefaultBackground | PlasmaCore.Types.ConfigurableBackground))
                    if (m90.available && refreshButton.Accessible.description===m90.message && refreshButton.icon.name==="view-refresh" && controlsList.implicitHeight>0 && scroll.contentHeight>=controlsList.implicitHeight)
                        console.info("EDIFIER_KDE_QA compact tooltip and controls",true)
                    stop()
                    return
                }
                if (!glass.requested) return
                if (!glass.graphicsAvailable) {
                    if (root.wallpaperItem && !glass.ready && Plasmoid.backgroundHints===PlasmaCore.Types.DefaultBackground)
                        console.info("EDIFIER_KDE_QA fallback",true)
                    if (root.wallpaperItem) phase=3
                    return
                }
                if (!glass.ready || !root.glassReady) return
                if (phase===0) {
                    Plasmoid.configuration.blurStrength=0
                    phase=1
                } else if (phase===1) {
                    phase=2
                    glass.grabToImage(result => {
                        console.info("EDIFIER_KDE_QA sharp",result.saveToFile(SHARP))
                        Plasmoid.configuration.blurStrength=100
                    })
                } else if (phase===2) {
                    phase=3
                    glass.grabToImage(result => { console.info("EDIFIER_KDE_QA blurred",result.saveToFile(BLURRED)) })
                }
            }
        }
'''
instrument=instrument.replace('SHARP',json.dumps(str(work/'sharp.png'))).replace('BLURRED',json.dumps(str(work/'blurred.png')))
main.write_text(s.replace(needle,instrument+needle))
