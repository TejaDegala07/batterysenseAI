# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for BatterySense AI Windows desktop application (onedir)."""

from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

root = Path(SPECPATH).parent

datas = [
    (str(root / "frontend" / "dist"), "frontend/dist"),
    (str(root / "config" / "default.toml"), "config"),
    (str(root / "packaging" / "batterysense.ico"), "packaging"),
]
datas += collect_data_files("xgboost")
datas += collect_data_files("shap")

hiddenimports = [
    "wmi",
    "pythoncom",
    "pywintypes",
    "win32com.client",
    "webview",
    "sklearn.utils._typedefs",
    "sklearn.utils._heap",
    "sklearn.utils._sorting",
    "sklearn.utils._vector_sentinel",
    "sklearn.neighbors._partition_nodes",
    "xgboost",
    "shap",
    "matplotlib.backends.backend_pdf",
    "matplotlib.backends.backend_agg",
]
hiddenimports += collect_submodules("batterysense")

a = Analysis(
    [str(root / "src" / "batterysense" / "desktop.py")],
    pathex=[str(root / "src")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "PyQt5", "PyQt6", "PySide6", "IPython", "jupyter", "pytest"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="BatterySenseAI",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(root / "packaging" / "batterysense.ico"),
    version=str(root / "packaging" / "version_info.txt"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="BatterySenseAI",
)
