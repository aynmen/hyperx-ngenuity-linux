#!/bin/sh
# Build "HyperX NGENUITY Linux": one file that sets up the app, with Python and Qt inside.
# Usage: build.sh DOWNLOADS OUTPUT. DOWNLOADS holds python.tar.gz, pyside.whl, shiboken.whl,
# xlibs/ (libraries some systems lack) and xlic/ (their licences).
# Needs podman, for a compiler with an old glibc.
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
dl=$(cd "$1" && pwd)
out=$(realpath "$2")
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
root=$work/AppDir
mkdir -p "$root" "$work/wheel"

tar -xzf "$dl/python.tar.gz" -C "$root"
site=$(echo "$root"/python/lib/python3.*/site-packages)
lib=$(dirname "$site")
rm -rf "$lib/test" "$lib/idlelib" "$lib/tkinter" "$lib/turtledemo" "$lib/ensurepip" \
  "$lib/lib2to3" "$lib/pydoc_data" "$lib"/config-* "$lib"/lib-dynload/_tkinter* \
  "$root/python/include" "$root/python/share" "$root"/python/lib/tcl* "$root"/python/lib/tk* \
  "$root"/python/lib/itcl* "$root"/python/lib/thread* "$root"/python/lib/libtcl* \
  "$root"/python/lib/libtk* "$root/python/lib/pkgconfig" "$site"/pip*
find "$root/python/bin" -mindepth 1 ! -name 'python3' ! -name 'python3.[0-9]*' -delete
rm -f "$root"/python/bin/*-config

python3 -I -m zipfile -e "$dl/pyside.whl" "$work/wheel"
python3 -I -m zipfile -e "$dl/shiboken.whl" "$work/wheel"
mv "$work/wheel/shiboken6" "$site/"
from=$work/wheel/PySide6
to=$site/PySide6
mkdir -p "$to/Qt/lib" "$to/Qt/plugins" "$to/Qt/translations"
cp "$from"/*.py "$from"/libpyside6.abi3.so* "$to/"
for m in Core Gui Widgets Svg DBus; do cp "$from/Qt$m.abi3.so" "$to/"; done
for l in Core Gui Widgets Svg DBus XcbQpa OpenGL WaylandClient \
  WaylandEglClientHwIntegration WlShellIntegration; do
  cp "$from"/Qt/lib/libQt6$l.so.6 "$to/Qt/lib/" 2>/dev/null || echo "no libQt6$l"
done
cp "$from"/Qt/lib/libicu*.so* "$to/Qt/lib/"
cp "$dl"/xlibs/*.so.[0-9] "$to/Qt/lib/"
for p in platforms iconengines imageformats platforminputcontexts platformthemes xcbglintegrations \
  wayland-shell-integration wayland-decoration-client wayland-graphics-integration-client; do
  [ -d "$from/Qt/plugins/$p" ] && cp -r "$from/Qt/plugins/$p" "$to/Qt/plugins/"
done
rm -f \
  "$to"/Qt/plugins/platforms/libqeglfs.so "$to"/Qt/plugins/platforms/libqlinuxfb.so \
  "$to"/Qt/plugins/platforms/libqvnc.so "$to"/Qt/plugins/platforms/libqminimalegl.so \
  "$to"/Qt/plugins/platforms/libqvkkhrdisplay.so "$to"/Qt/plugins/imageformats/libqpdf.so \
  "$to"/Qt/plugins/platforminputcontexts/libqtvirtualkeyboardplugin.so
cp "$from"/Qt/translations/qtbase_*.qm "$to/Qt/translations/"

mkdir -p "$root/app" "$root/licenses"
cp -r "$here"/app/*.py "$here/app/assets" "$here/app/locales" "$here/app/limiter.c" \
  "$here/README.md" "$here/LICENSE" "$root/app/"
cp "$here"/packaging/licenses/* "$root/licenses/"
cp -r "$dl/xlic" "$root/licenses/x11"
cp "$lib/LICENSE.txt" "$root/licenses/Python.txt" 2>/dev/null || true
cat > "$root/AppRun" <<'D'
#!/bin/sh
here=$(dirname "$(readlink -f "$0")")
export PYTHONDONTWRITEBYTECODE=1
exec "$here/python/bin/python3" "$here/app/setup.py" "$@"
D
chmod 755 "$root/AppRun"

# AlmaLinux 8 has glibc 2.28, the oldest that this Qt runs on.
podman run --rm -v "$work:/w" -v "$here:/src:ro" docker.io/library/almalinux:8 sh -ec '
  dnf install -y -q epel-release >/dev/null 2>&1
  dnf install -y -q --enablerepo=powertools gcc glibc-static patchelf >/dev/null 2>&1
  gcc -O2 -march=x86-64 -mtune=generic -shared -fPIC -s -o /w/AppDir/app/limiter.so \
    /src/app/limiter.c -lm
  gcc -O2 -march=x86-64 -mtune=generic -Wall -static -s -o /w/launcher /src/packaging/launcher.c
  # These libraries need each other: let them look in their own folder.
  cd /w/AppDir/python/lib/python3.*/site-packages/PySide6/Qt/lib
  for f in libxcb-*.so.* libxkbcommon*.so.*; do patchelf --set-rpath "\$ORIGIN" "$f"; done'
tar --owner=0 --group=0 --sort=name -cz -C "$root" -f "$work/app.tar.gz" .
cat "$work/launcher" "$work/app.tar.gz" > "$out.new"
printf %016x "$(stat -c %s "$work/launcher")" >> "$out.new"
chmod 755 "$out.new"
mv "$out.new" "$out"
ls -l "$out"
