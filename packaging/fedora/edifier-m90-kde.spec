%global commit d5a7b63ce3ce3d9b792fcb380ee53607a96a9ef7
Name:           edifier-m90-kde
Version:        0.1.0
Release:        0.9.rc9%{?dist}
Summary:        Télécommande Bluetooth locale des enceintes Edifier M90
License:        MIT
URL:            https://github.com/denamiel/Edifier-M90-KDE
Source0:        %{url}/archive/%{commit}.tar.gz#/Edifier-M90-KDE-%{commit}.tar.gz
BuildArch:      noarch
BuildRequires:  python3-devel
BuildRequires:  python3-pyside6
BuildRequires:  python3-dbus-next
BuildRequires:  desktop-file-utils
Requires:       python3-pyside6
Requires:       python3-dbus-next
Requires:       bluez

%description
Télécommande Qt 6 pour les enceintes Edifier M90 à travers BlueZ.
Préversion indépendante, sans appairage audio automatique.

%prep
%autosetup -n Edifier-M90-KDE-%{commit}

%build
# Pure Python

%install
install -d %{buildroot}%{python3_sitelib}/edifier_m90
install -m 0644 edifier_m90/*.py %{buildroot}%{python3_sitelib}/edifier_m90/
install -Dpm0755 data/edifier-m90-kde %{buildroot}%{_bindir}/edifier-m90-kde
install -Dpm0644 data/io.github.denamiel.edifier-m90-kde.desktop %{buildroot}%{_datadir}/applications/io.github.denamiel.edifier-m90-kde.desktop
install -Dpm0644 data/io.github.denamiel.edifier-m90-kde.svg %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/io.github.denamiel.edifier-m90-kde.svg
desktop-file-validate %{buildroot}%{_datadir}/applications/io.github.denamiel.edifier-m90-kde.desktop

%check
QT_QPA_PLATFORM=offscreen %{python3} -m unittest discover -s tests -v
QT_QPA_PLATFORM=offscreen timeout 30 %{python3} -m edifier_m90.ui --smoke-test

%files
%license LICENSE
%doc README.md
%{python3_sitelib}/edifier_m90/
%{_bindir}/edifier-m90-kde
%{_datadir}/applications/io.github.denamiel.edifier-m90-kde.desktop
%{_datadir}/icons/hicolor/scalable/apps/io.github.denamiel.edifier-m90-kde.svg

%changelog
* Mon Dec 28 2026 Edifier M90 KDE contributors - 0.1.0-0.9.rc9
- Candidat : coordination des opérations et des connexions BLE entre clients locaux.
