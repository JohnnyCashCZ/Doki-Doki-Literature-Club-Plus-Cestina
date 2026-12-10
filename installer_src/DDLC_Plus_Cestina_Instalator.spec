# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

unitypy_datas = collect_data_files("UnityPy")
# Keep only lzma.tpk (drop uncompressed.tpk or tests if any)
unitypy_datas = [(s, d) for (s, d) in unitypy_datas if not s.lower().endswith("uncompressed.tpk")]

a = Analysis(
    [r"E:\AI agenti\DDLC preklad\installer_src\ddlc_cz_installer.py"],
    pathex=[r"E:\AI agenti\DDLC preklad\installer_src"],
    binaries=[],
    datas=[
        (r"E:\AI agenti\DDLC preklad\installer_src\data\czech_sdf_pack.zip", "data"),
        (r"E:\AI agenti\DDLC preklad\installer_src\data\ddlc_cs_keymap.json.gz", "data"),
        (r"E:\AI agenti\DDLC preklad\installer_src\data\special_poems_pack.zip", "data"),
        (r"E:\AI agenti\DDLC preklad\installer_src\media", "media"),
    ] + unitypy_datas,
    hiddenimports=[
        "lz4.block",
        "UnityPy",
        "UnityPy.helpers.TypeTreeNode",
        "UnityPy.helpers.CompressionHelper",
        "UnityPy.enums",
        "UnityPy.streams",
        "UnityPy.classes",
        "PIL._tkinter_finder",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "TypeTreeGeneratorAPI",
        "astc_encoder",
        "archspec",
        "etcpak",
        "texture2ddecoder",
        "fmod_toolkit",
        "scipy",
        "numpy",
        "fontTools",
        "matplotlib",
        "pandas",
        "pytest",
        "IPython",
        "setuptools",
        "pkg_resources",
        "wheel",
        "pip",
        "urllib3",
        "requests",
        "certifi",
        "charset_normalizer",
        "idna",
        "unittest",
        "pydoc",
        "doctest",
        "pdb",
        "sqlite3",
        "xmlrpc",
        "ftplib",
        "imaplib",
        "poplib",
        "smtplib",
        "telnetlib",
        "PIL.AvifImagePlugin",
        "PIL.WebPImagePlugin",
        "PIL.ImageCms",
        "PIL.ImageMath",
        "PIL.ImageMorph",
        "PIL.PdfParser",
        "PIL.TiffImagePlugin",
        "PIL.PsdImagePlugin",
        "PIL.FpxImagePlugin",
        "PIL.MicImagePlugin",
    ],
    noarchive=False,
    optimize=1,
)

# Filter out heavy unused binaries (AVIF 4.2MB, FreeType 1MB, WebP, image decoders, debug files)
DROP_BIN_SUBSTR = (
    "_avif", "_imagingft", "_webp", "_imagingcms", "_imagingmath", "_imagingmorph",
    "_sqlite", "astc_encoder", "etcpak", "texture2ddecoder", "fmod", ".iobj", ".ipdb",
)
a.binaries = [b for b in a.binaries if not any(sub in b[0].lower() for sub in DROP_BIN_SUBSTR)]

# Filter out unused Tcl/Tk message catalogs, tzdata, demos, and unused encodings
DROP_DATA_SUBSTR = (
    "tzdata", "\\msgs\\", "/msgs/", "\\demos\\", "/demos/",
    "\\images\\", "/images/", "certifi",
)
a.datas = [d for d in a.datas if not any(sub in d[0].lower() for sub in DROP_DATA_SUBSTR)]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="DDLC_Plus_Cestina_Instalator",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=r"E:\AI agenti\DDLC preklad\installer_src\media\monika_icon.ico",
)
