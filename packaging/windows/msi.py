# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Christian Wolf
"""Schreibt die Beschreibung fuer wixl: msi.py FASSUNG ORDNER (darin python/, v2x-probe.exe, v2x.ico)"""
import os
import sys
import uuid
from xml.sax.saxutils import quoteattr as q

version, root = sys.argv[1:3]
NS = uuid.UUID("7e5a0001-4c2b-4f3a-9d61-76327870726f")
ids, comps = [0], []


def guid(s):
    return str(uuid.uuid5(NS, s)).upper()


def folder(path, rel):
    out, files = [], []
    for n in sorted(os.listdir(path)):
        p = os.path.join(path, n)
        ids[0] += 1
        if os.path.isdir(p):
            out.append("<Directory Id='d%d' Name=%s>%s</Directory>" % (ids[0], q(n), folder(p, rel + "/" + n)))
        else:
            files.append("<File Id='f%d' Name=%s Source=%s DiskId='1'%s/>" % (ids[0], q(n), q(p), " KeyPath='yes'" if not files else ""))
    if files:
        ids[0] += 1
        comps.append("c%d" % ids[0])
        out.append("<Component Id='c%d' Guid='%s' Win64='yes'>%s</Component>" % (ids[0], guid(rel), "".join(files)))
    return "".join(out)


tree = folder(os.path.join(root, "python"), "python")
short = "<Shortcut Id='s%s' Directory='%s' Name=\"wuff's v2x probe\" Target='[INSTALLDIR]v2x-probe.exe' WorkingDirectory='INSTALLDIR' Icon='v2x.ico'/>"
print("""<?xml version='1.0' encoding='utf-8'?>
<Wix xmlns='http://schemas.microsoft.com/wix/2006/wi'>
<Product Name="wuff's v2x probe" Id='*' UpgradeCode='%s' Language='1033' Version='%s' Manufacturer='Christian Wolf'>
<Package Id='*' Keywords='Installer' Description="wuff's v2x probe %s" Manufacturer='Christian Wolf' InstallerVersion='200' Languages='1033' Compressed='yes' InstallScope='perMachine'/>
<MajorUpgrade DowngradeErrorMessage='Eine neuere Fassung ist schon installiert. / A newer version is already installed.'/>
<Media Id='1' Cabinet='v2x.cab' EmbedCab='yes'/>
<Icon Id='v2x.ico' SourceFile=%s/>
<Property Id='ARPPRODUCTICON' Value='v2x.ico'/><Property Id='ARPURLINFOABOUT' Value='https://github.com/wwwuff/v2x-probe'/><Property Id='ARPNOMODIFY' Value='1'/>
<Directory Id='TARGETDIR' Name='SourceDir'>
<Directory Id='ProgramFiles64Folder'><Directory Id='INSTALLDIR' Name='v2x-probe'>
<Component Id='cStart' Guid='%s' Win64='yes'><File Id='fStart' Name='v2x-probe.exe' Source=%s DiskId='1' KeyPath='yes'/>%s%s</Component>
<Directory Id='dPython' Name='python'>%s</Directory></Directory></Directory>
<Directory Id='ProgramMenuFolder'/><Directory Id='DesktopFolder'/>
</Directory>
<Feature Id='Alles' Level='1'><ComponentRef Id='cStart'/>%s</Feature>
</Product></Wix>""" % (guid("upgrade"), version, version, q(os.path.join(root, "v2x.ico")), guid("start"),
                       q(os.path.join(root, "v2x-probe.exe")), short % ("Menue", "ProgramMenuFolder"), short % ("Tisch", "DesktopFolder"),
                       tree, "".join("<ComponentRef Id='%s'/>" % c for c in comps)))
