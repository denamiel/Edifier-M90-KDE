%global commit d5a7b63ce3ce3d9b792fcb380ee53607a96a9ef7
%global appletid org.denamiel.edifierm90

Name:           edifier-m90-kde-widget
Version:        0.1.0
Release:        0.5.rc5%{?dist}
Summary:        Plasmoïde natif configurable pour Edifier M90
License:        MIT
URL:            https://github.com/denamiel/Edifier-M90-KDE
Source0:        %{url}/archive/%{commit}.tar.gz#/Edifier-M90-KDE-%{commit}.tar.gz
BuildRequires:  cmake
BuildRequires:  gcc-c++
BuildRequires:  qt6-qtbase-devel
BuildRequires:  qt6-qtdeclarative-devel
BuildRequires:  python3-devel
BuildRequires:  python3-dbus-next
BuildRequires:  python3-pyside6
BuildRequires:  plasma-sdk
BuildRequires:  plasma-desktop
BuildRequires:  dbus-daemon
BuildRequires:  xorg-x11-server-Xvfb
BuildRequires:  xorg-x11-xauth
BuildRequires:  mesa-dri-drivers
BuildRequires:  libglvnd-glx
BuildRequires:  python3-pillow
Requires:       edifier-m90-kde >= 0.1.0-0.9.rc9
Requires:       plasma-workspace >= 6
Requires:       kf6-kirigami
Requires:       qt6-qtdeclarative
Requires:       python3-dbus-next

%description
Composant graphique natif Plasma 6 configurable : bureau et panneau, style
minimaliste ou détaillé, fond Plasma standard, transparent ou verre dépoli. Tous les
réglages du M90, dont l'égaliseur, affichables indépendamment.
Réutilise le moteur BLE du paquet edifier-m90-kde ; aucun appairage
audio automatique et aucune répétition d'une écriture incertaine.

%prep
%autosetup -n Edifier-M90-KDE-%{commit}

%build
cmake -S widget/backend -B build -DCMAKE_BUILD_TYPE=RelWithDebInfo -DQML_INSTALL_DIR=%{_libdir}/qt6/qml
cmake --build build --parallel %{_smp_build_ncpus}

%install
DESTDIR=%{buildroot} cmake --install build --prefix %{_prefix}
install -Dpm0755 widget/backend/helper.py %{buildroot}%{_libexecdir}/edifier-m90-kde-widget-helper
install -d %{buildroot}%{_datadir}/plasma/plasmoids/%{appletid}
cp -a widget/package/. %{buildroot}%{_datadir}/plasma/plasmoids/%{appletid}/

%check
export PYTHONPATH="$PWD"
export PYTHONDONTWRITEBYTECODE=1
%{python3} -m unittest discover -s tests -v
QT_QPA_PLATFORM=offscreen timeout 30 %{python3} -m edifier_m90.ui --smoke-test
%{python3} -m unittest discover -s widget/backend -p test_helper.py -v
ctest --test-dir build --output-on-failure
export QT_QPA_PLATFORM=xcb QT_QUICK_BACKEND=software QT_QPA_PLATFORMTHEME=generic QT_NO_XDG_DESKTOP_PORTAL=1 QT_FORCE_STDERR_LOGGING=1
export XDG_CURRENT_DESKTOP=KDE QT_LOGGING_RULES='*.warning=true;*.critical=true'
export EDIFIER_WIDGET_SMOKE_TEST=1
export EDIFIER_WIDGET_SMOKE_HELPER="%{buildroot}%{_libexecdir}/edifier-m90-kde-widget-helper"
export QML_IMPORT_PATH="%{buildroot}%{_libdir}/qt6/qml"
export XDG_DATA_DIRS="%{buildroot}%{_datadir}:%{_datadir}"
for form in planar horizontal; do
    export XDG_RUNTIME_DIR=$(mktemp -d)
    chmod 700 "$XDG_RUNTIME_DIR"
    export XDG_CONFIG_HOME=$(mktemp -d) XDG_CACHE_HOME=$(mktemp -d) XDG_DATA_HOME=$(mktemp -d)
    set +e
    timeout --kill-after=5s 35s xvfb-run -a -s "-screen 0 1280x720x24" dbus-run-session -- plasmoidviewer -a "%{buildroot}%{_datadir}/plasma/plasmoids/%{appletid}" -l floating -f "$form" -s 600x480 > "widget-$form.log" 2>&1
    rc=$?
    set -e
    cat "widget-$form.log"
    test "$rc" = 124 -o "$rc" = 0
    grep -F 'EdifierWidget smoke: root' "widget-$form.log"
    grep -F 'EdifierWidget smoke: controls' "widget-$form.log"
    grep -F 'EdifierWidget smoke: configuration chargée' "widget-$form.log"
    grep -F 'EdifierWidget smoke: pourcentage du flou confirmé 0 55 100' "widget-$form.log"
    grep -F 'EdifierWidget smoke: configuration appliquée' "widget-$form.log"
    grep -F 'EdifierWidget smoke: EQ confirmé' "widget-$form.log"
    ! grep -E 'Error loading QML file|is not a type|Cannot assign|ReferenceError|module .* is not installed|Binding loop' "widget-$form.log"
done
# Test du rendu réel OpenGL et du repli sans shaders (papier peint fictif).
bash widget/tests/test_plasma_viewer_glass.sh

%files
%license LICENSE
%{_libexecdir}/edifier-m90-kde-widget-helper
%{_libdir}/qt6/qml/org/denamiel/edifierm90/
%{_datadir}/plasma/plasmoids/%{appletid}/

%changelog
* Mon Dec 28 2026 Edifier M90 KDE contributors - 0.1.0-0.5.rc5
- Candidat : partage du mécanisme d’arbitrage du moteur RC9.
* Mon Dec 28 2026 Edifier M90 KDE contributors - 0.1.0-0.4.rc4
- Affiche en direct le pourcentage du flou dans la configuration.
* Mon Dec 28 2026 Edifier M90 KDE contributors - 0.1.0-0.3.rc3
- Déplace l’état de lecture dans l’infobulle Actualiser et réduit la hauteur minimale.
* Mon Dec 28 2026 Edifier M90 KDE contributors - 0.1.0-0.2.rc2
- Ajoute le verre dépoli réglable et son repli sûr pour Plasma 6.
* Mon Dec 28 2026 Edifier M90 KDE contributors - 0.1.0-0.1.rc1
- Premier plasmoïde natif configurable, application indépendante.
