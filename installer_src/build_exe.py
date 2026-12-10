import os
import gzip
import json
import shutil
import zipfile
import subprocess
import sys
import UnityPy

REPO_DIR = r"E:\AI agenti\DDLC preklad"
SRC_DIR = os.path.join(REPO_DIR, "installer_src")
DATA_DIR = os.path.join(SRC_DIR, "data")
MEDIA_DIR = os.path.join(SRC_DIR, "media")
BUILD_DIR = os.path.join(SRC_DIR, "build")
DIST_DIR = os.path.join(SRC_DIR, "dist")
ICON_PATH = os.path.join(MEDIA_DIR, "monika_icon.ico")

os.makedirs(DATA_DIR, exist_ok=True)

# 1. Recompress czech_sdf_pack.zip with LZMA for ~40% smaller size
pack_path = os.path.join(DATA_DIR, "czech_sdf_pack.zip")
pack_lzma = pack_path + ".lzma.tmp"
with zipfile.ZipFile(pack_path, "r") as zin, zipfile.ZipFile(pack_lzma, "w", compression=zipfile.ZIP_LZMA) as zout:
    for item in zin.infolist():
        zout.writestr(item.filename, zin.read(item.filename))
os.replace(pack_lzma, pack_path)
print(f"LZMA-compressed czech_sdf_pack.zip -> {os.path.getsize(pack_path)/1024:.1f} KB")

# 2. Build exact (label -> {str(int32_key): czech_text}) keymap directly from repo langde-de.cy
repo_cy = os.path.join(REPO_DIR, "langde-de.cy")
with open(repo_cy, "rb") as f:
    raw = bytes(b ^ 0x28 for b in f.read())
env = UnityPy.load(raw)
keymap = {}
total_keys = 0
for o in env.objects:
    if o.type.name == "MonoBehaviour":
        t = o.read_typetree()
        if "linesdict" in t:
            for e in t["linesdict"]:
                lbl = e["label"]
                ks = e.get("keys", [])
                vs = e.get("values", [])
                keymap[lbl] = {str(k): v for k, v in zip(ks, vs)}
                total_keys += len(keymap[lbl])
assert total_keys >= 16000, f"Unexpected keymap size: {total_keys}"

keymap_gz = os.path.join(DATA_DIR, "ddlc_cs_keymap.json.gz")
with gzip.open(keymap_gz, "wt", encoding="utf-8", compresslevel=9) as fo:
    json.dump(keymap, fo, ensure_ascii=False)
print(f"Built ddlc_cs_keymap.json.gz ({total_keys} exact keys, {os.path.getsize(keymap_gz)/1024:.1f} KB)")

special_pack_path = os.path.join(DATA_DIR, "special_poems_pack.zip")
assert os.path.isfile(special_pack_path), f"Missing {special_pack_path}"
print(f"Found special_poems_pack.zip ({os.path.getsize(special_pack_path)/1024:.1f} KB)")

# 3. Write a clean lean PyInstaller .spec file that strips unused PIL codecs, tcl/tk locales, and dead deps
spec_path = os.path.join(SRC_DIR, "DDLC_Plus_Cestina_Instalator.spec")
spec_content = f'''# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

unitypy_datas = collect_data_files("UnityPy")
# Keep only lzma.tpk (drop uncompressed.tpk or tests if any)
unitypy_datas = [(s, d) for (s, d) in unitypy_datas if not s.lower().endswith("uncompressed.tpk")]

a = Analysis(
    [r"{os.path.join(SRC_DIR, 'ddlc_cz_installer.py')}"],
    pathex=[r"{SRC_DIR}"],
    binaries=[],
    datas=[
        (r"{pack_path}", "data"),
        (r"{keymap_gz}", "data"),
        (r"{special_pack_path}", "data"),
        (r"{MEDIA_DIR}", "media"),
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
    hooksconfig={{}},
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
    "tzdata", "\\\\msgs\\\\", "/msgs/", "\\\\demos\\\\", "/demos/",
    "\\\\images\\\\", "/images/", "certifi",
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
    icon=r"{ICON_PATH}",
)
'''

with open(spec_path, "w", encoding="utf-8") as f:
    f.write(spec_content)

cmd = [
    sys.executable, "-m", "PyInstaller",
    "--noconfirm",
    "--clean",
    "--distpath", DIST_DIR,
    "--workpath", BUILD_DIR,
    spec_path,
]
print("Running lean PyInstaller build...")
subprocess.run(cmd, check=True)

built_exe = os.path.join(DIST_DIR, "DDLC_Plus_Cestina_Instalator.exe")
target_exe = os.path.join(REPO_DIR, "DDLC_Plus_Cestina_Instalator.exe")
shutil.copy2(built_exe, target_exe)
sz_mb = os.path.getsize(target_exe) / (1024 * 1024)
print(f"\nSUCCESS! Built lean {target_exe} ({sz_mb:.2f} MB)")
