Epoch:          2
BuildArch:      noarch
BuildRequires:  cmake
BuildRequires:  make
BuildRequires:  gcc
%build
%cmake
%cmake_build

%install
%cmake_install
%changelog
* Mon Jan 05 2026 Example Maintainer <maintainer@example.com> - 2:3.2.1-1
- Initial package of 3.2.1
