#!/bin/sh
# Baut unter Linux die Windows-Fassungen: tragbare EXE und MSI (beide 64 Bit).
# Braucht: gcc-mingw-w64-x86-64 gcab wixl librsvg2-bin python3-pil unzip curl, zum Vorkompilieren wine (optional)
set -eu
cd "$(dirname "$0")/../.."
V=$(sed -n 's/^__version__ = "\([^"]*\)".*/\1/p' app/v2xprobe/__init__.py)
PY=3.12.10
C=${XDG_CACHE_HOME:-$HOME/.cache}/v2x-probe-bau; mkdir -p "$C/whl" dist
[ -s "$C/python-$PY.nupkg" ] || curl -fsSL -o "$C/python-$PY.nupkg" "https://api.nuget.org/v3-flatcontainer/python/$PY/python.$PY.nupkg"
pip3 download -q --no-deps --platform win_amd64 --python-version 3.12 --only-binary=:all: -d "$C/whl" -r packaging/windows/bausteine.txt
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
mkdir "$W/n" "$W/msi"; unzip -q "$C/python-$PY.nupkg" 'tools/*' -d "$W/n"; mv "$W/n/tools" "$W/python"; P=$W/python
rm -rf "$P/include" "$P/libs" "$P/Lib/test" "$P/Lib/idlelib" "$P/Lib/tkinter" "$P/Lib/turtledemo" "$P/Lib/ensurepip" "$P/Lib/lib2to3" \
  "$P/Lib/sqlite3" "$P/Lib/site-packages" "$P"/DLLs/tcl* "$P"/DLLs/tk* "$P"/DLLs/_t[ek]*.pyd "$P"/DLLs/*sqlite3* "$P/Lib/pydoc_data"
S=$P/Lib/site-packages; mkdir "$S"
for w in $(sed 's/==/ /; s/#.*//' packaging/windows/bausteine.txt | awk 'NF{gsub(/[-.]/,"_",$1); print tolower($1)"-"$2}'); do unzip -qo "$C/whl/$w"-*.whl -d "$S"; done
cp -r app/v2xprobe "$S/"; mkdir -p "$S/firmware"; cp firmware/fertig/v2x-probe.bin "$S/firmware/"
cp LICENSE "$P/LICENSE-v2x-probe.txt"; cp packaging/copyright "$P/COPYRIGHT-v2x-probe.txt"
find "$P" -name __pycache__ -prune -exec rm -rf {} +
if command -v wine >/dev/null; then WINEDEBUG=-all wine "$P/python.exe" -m compileall -q --invalidation-mode unchecked-hash "$P/Lib" >/dev/null 2>&1 || true; fi
for s in 16 24 32 48 64 256; do rsvg-convert -w $s app/v2xprobe/web/icon.svg -o "$W/$s.png"; done
python3 -c "
import sys; from PIL import Image
i=[Image.open('%s/%d.png'%(sys.argv[1],s)) for s in (256,64,48,32,24,16)]; i[0].save(sys.argv[1]+'/v2x.ico',append_images=i[1:],sizes=[x.size for x in i])" "$W"
cat > "$W/r.rc" <<R
1 ICON "$W/v2x.ico"
1 24 "packaging/windows/start.manifest"
1 VERSIONINFO
FILEVERSION $(echo "$V" | tr . ,),0
PRODUCTVERSION $(echo "$V" | tr . ,),0
{ BLOCK "StringFileInfo" { BLOCK "040704B0" { VALUE "CompanyName", "Christian Wolf" VALUE "FileDescription", "wuff's v2x probe" VALUE "FileVersion", "$V" VALUE "LegalCopyright", "(C) 2026 Christian Wolf, GPL-3.0-or-later" VALUE "ProductName", "wuff's v2x probe" VALUE "ProductVersion", "$V" } } BLOCK "VarFileInfo" { VALUE "Translation", 0x0407, 1200 } }
#ifdef TRAGBAR
100 RCDATA "$W/programm.cab"
#endif
R
X=x86_64-w64-mingw32; F="-O2 -s -Wall -Wno-format-truncation -municode -mwindows -finput-charset=UTF-8"
$X-windres "$W/r.rc" "$W/r1.o"
$X-gcc $F packaging/windows/start.c "$W/r1.o" -o "$W/v2x-probe.exe" -lsetupapi
(cd "$P" && find . -type f | sed 's#^\./##' | LC_ALL=C sort > "$W/liste" && gcab -c -z "$W/programm.cab" $(cat "$W/liste"))
$X-windres -DTRAGBAR "$W/r.rc" "$W/r2.o"
$X-gcc $F -DTRAGBAR "-DFASSUNG=L\"$V\"" packaging/windows/start.c "$W/r2.o" -o "dist/v2x-probe_${V}_windows_portable.exe" -lsetupapi
python3 packaging/windows/msi.py "$V" "$W" > "$W/p.wxs"
wixl -a x64 -o "dist/v2x-probe_${V}_windows.msi" "$W/p.wxs"
ls -la dist/v2x-probe_"${V}"_windows*
