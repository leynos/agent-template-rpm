Epoch:          2
BuildArch:      noarch
BuildRequires:  meson
BuildRequires:  ninja-build
BuildRequires:  gcc
%build
%meson
%meson_build

%install
%meson_install
%changelog
* Mon Jan 05 2026 Example Maintainer <maintainer@example.com> - 2:3.2.1-1
- Initial package of 3.2.1
