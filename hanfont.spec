# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec file to build a single standalone hanfont.exe."""

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

hiddenimports = (
    collect_submodules("hanfont")
    + collect_submodules("fontTools")
    + [
        "brotli",
        "PIL",
        "cv2",
        "shapely",
        "shapely.ops",
        "shapely.geometry",
        "numpy",
        "pypdfium2",
    ]
)
binaries = collect_dynamic_libs("shapely") + collect_dynamic_libs("pypdfium2")
datas = [
    ("hanfont/web/index.html", "hanfont/web"),
    # The offline guide has no dependencies on the repository's proof images.
    ("hanfont/skills/AGENT_SKILL.md", "."),
    ("hanfont/skills/README.md", "."),
] + collect_data_files("fontTools")

a = Analysis(
    ["hanfont_entry.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pytest", "scipy.tests"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="hanfont",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
)
