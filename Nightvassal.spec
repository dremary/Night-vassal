from pathlib import Path


root = Path(SPECPATH)


def data_tree(source: str, destination: str, exclude_names: frozenset[str] = frozenset()):
    base = root / source
    return [(str(path), str(Path(destination) / path.relative_to(base).parent))
            for path in base.rglob("*")
            if path.is_file() and path.suffix.lower() != ".md"
            and path.name not in exclude_names and "__pycache__" not in path.parts]


datas = [(str(root / "LICENSE"), "third_party/licenses")]
datas += data_tree("app/ui/assets", "app/ui/assets")
datas += data_tree("app/data", "app/data")
datas += data_tree("merchant_container/me3", "merchant_container/me3")
datas += data_tree("third_party/licenses", "third_party/licenses")

a = Analysis(
    [str(root / "app/main.py")],
    pathex=[str(root)],
    binaries=[],
    datas=datas,
    hiddenimports=["yaml", "cryptography", "zstandard"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebChannel"],
    noarchive=False,
    optimize=0,
)

# QtGui's broad plugin collection pulls in optional capabilities that the
# native Widgets application does not use. Removing their plugins and private
# dependency chains keeps the onedir build lean without changing hot paths.
excluded_qt_binaries = {
    # Widgets use Qt's raster painter; Mesa's software OpenGL fallback is unused.
    "PySide6/opengl32sw.dll",
    "PySide6/Qt6Pdf.dll",
    "PySide6/Qt6Qml.dll",
    "PySide6/Qt6QmlMeta.dll",
    "PySide6/Qt6QmlModels.dll",
    "PySide6/Qt6QmlWorkerScript.dll",
    "PySide6/Qt6Quick.dll",
    "PySide6/Qt6VirtualKeyboard.dll",
    "PySide6/plugins/imageformats/qpdf.dll",
    "PySide6/plugins/platforminputcontexts/qtvirtualkeyboardplugin.dll",
    "PySide6/plugins/tls/qopensslbackend.dll",
}
# PyInstaller resolves DLLs through PATH, so UCRT copies from unrelated tools
# (e.g. a JDK's bin, first on GitHub's Windows runners) end up in the bundle.
# Windows 10+ always loads the system UCRT regardless, so never ship them.
a.binaries = [
    item for item in a.binaries
    if str(item[0]).replace("\\", "/") not in excluded_qt_binaries
    and not Path(item[0]).name.lower().startswith(("api-ms-win-", "ucrtbase"))
]
a.datas = [
    item for item in a.datas
    if "/translations/" not in "/" + str(item[0]).replace("\\", "/")
    or Path(item[0]).name in {"qt_zh_CN.qm", "qtbase_zh_CN.qm"}
]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Nightvassal",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(root / "app/ui/assets/icon.ico"),
    version=str(root / "version_info.txt"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="Nightvassal",
)
