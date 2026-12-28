# Repackages the prebuilt PyInstaller bundle. Driven by scripts/build_linux_packages.py, which passes
# app_version and app_tree (the staged file tree).

# The bundle ships its own libraries and prebuilt tools: don't strip, byte-compile, rewrite shebangs,
# split debuginfo, or derive dependencies from them.
%global debug_package %{nil}
%global __os_install_post %{nil}
%global _build_id_links none
%global _binary_payload w19T0.zstdio

Name:           nandland-studio
Version:        %{app_version}
Release:        1
Summary:        Local beginner-friendly IDE for open-source FPGAs
License:        MIT
URL:            https://nandland.com
Vendor:         Nandland
AutoReqProv:    no
# The soname resolves on every distro, whatever the package is called (libusb1, libusb-1_0-0).
Requires:       libusb-1.0.so.0()(64bit)
# The bundled Python is built on Ubuntu 24.04. Refuse to install on older distros instead of crashing.
Requires:       libc.so.6(GLIBC_2.38)(64bit)
# GHDL links VHDL designs with cc and -lz. Verilog works without them.
Recommends:     gcc
Recommends:     pkgconfig(zlib)

%description
Nandland Studio bundles Yosys, nextpnr, Project IceStorm, Project Trellis,
Apicula, GHDL, Icarus Verilog, and openFPGALoader so you can write, simulate,
build, and program Lattice iCE40, Lattice ECP5, and Gowin FPGA boards from
one window.

%install
mkdir -p %{buildroot}
cp -a %{app_tree}/. %{buildroot}/

%post
if command -v udevadm >/dev/null 2>&1; then
    udevadm control --reload-rules >/dev/null 2>&1 || :
    udevadm trigger >/dev/null 2>&1 || :
fi

%postun
if command -v udevadm >/dev/null 2>&1; then
    udevadm control --reload-rules >/dev/null 2>&1 || :
fi

%files
%defattr(-,root,root,-)
/opt/nandland-studio
/usr/bin/nandland-studio
/usr/share/applications/nandland-studio.desktop
/usr/share/icons/hicolor/512x512/apps/nandland-studio.png
/usr/lib/udev/rules.d/99-nandland-studio.rules
