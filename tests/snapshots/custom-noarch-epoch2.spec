Epoch:          2
BuildArch:      noarch
BuildRequires:  make
%build
# TODO: replace with the upstream build invocation.
%make_build

%install
# TODO: replace with the upstream install invocation.
%make_install DESTDIR=%{buildroot}
%changelog
* Mon Jan 05 2026 Example Maintainer <maintainer@example.com> - 2:3.2.1-1
- Initial package of 3.2.1
