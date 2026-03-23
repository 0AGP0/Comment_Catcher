# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

datas = [('ui.py', '.'), ('main.py', '.'), ('config.yaml', '.'), ('keywords.csv', '.'), ('config.example.yaml', '.'), ('keywords.example.csv', '.'), ('requirements.txt', '.'), ('.streamlit', '.streamlit')]
datas += copy_metadata('streamlit')
datas += collect_data_files('streamlit')
streamlit_hidden = collect_submodules('streamlit')
gp_hidden = collect_submodules('google_play_scraper')


a = Analysis(
    ['launcher.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=streamlit_hidden + gp_hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='CommentScraper',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='CommentScraper',
)
