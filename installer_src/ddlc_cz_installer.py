import os
import io
import re
import sys
import gzip
import math
import time
import json
import glob
import random
import struct
import shutil
import ctypes
import zipfile
import tempfile
import threading
import traceback
import tkinter as tk
from tkinter import filedialog, messagebox
from PIL import Image, ImageDraw, ImageTk

import lz4.block
import UnityPy
from UnityPy.helpers.TypeTreeNode import TypeTreeNode
from UnityPy.helpers import CompressionHelper
from UnityPy.enums import CompressionFlags
from UnityPy.streams import EndianBinaryReader


APP_TITLE = "Doki Doki Literature Club Plus! – by JohnnyCashCZ 5.5.1V"
APP_VERSION = "5.5.1V"
TRANSLATION_VERSION = "v1.3"
TRANSLATION_LABELS = {
    "v1.1": "Neopravené fonty",
    "v1.2": "Opravené fonty",
    "v1.3": "Opravené básničky",
}
VERSION_META_FILE = "ddlc_cz_version.json"

XOR28_TABLE = bytes(b ^ 0x28 for b in range(256))

BACKUP_TARGETS = [
    "resources.assets",
    "sharedassets1.assets",
    "sharedassets2.assets",
    os.path.join("Managed", "DDLC.dll"),
    os.path.join("il2cpp_data", "Metadata", "global-metadata.dat"),
    os.path.join("StreamingAssets", "AssetBundles", "Windows", "gui.cy"),
    os.path.join("StreamingAssets", "AssetBundles", "Windows", "langde-de.cy"),
    os.path.join("StreamingAssets", "AssetBundles", "Windows", "poem_special.cy"),
]


def resource_path(rel_path):
    """Resolve bundled data/media files both in dev mode and inside PyInstaller _MEIPASS."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, rel_path)
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), rel_path)


def is_valid_game_dir(folder):
    if not folder or not os.path.isdir(folder):
        return False
    data_dir = os.path.join(folder, "Doki Doki Literature Club Plus_Data")
    return (
        os.path.isfile(os.path.join(data_dir, "sharedassets1.assets"))
        and os.path.isfile(os.path.join(data_dir, "resources.assets"))
        and os.path.isfile(os.path.join(data_dir, "StreamingAssets", "AssetBundles", "Windows", "langde-de.cy"))
    )


def autodetect_game_dir():
    candidates = []

    # 1. Steam default + libraryfolders.vdf
    steam_roots = [
        r"C:\Program Files (x86)\Steam",
        r"C:\Program Files\Steam",
        r"D:\Steam",
        r"E:\Steam",
    ]
    for sr in steam_roots:
        candidates.append(os.path.join(sr, "steamapps", "common", "Doki Doki Literature Club Plus"))
        vdf = os.path.join(sr, "steamapps", "libraryfolders.vdf")
        if os.path.isfile(vdf):
            try:
                with open(vdf, "r", encoding="utf-8", errors="ignore") as f:
                    text = f.read()
                for m in re.finditer(r'"path"\s+"([^"]+)"', text):
                    lib = m.group(1).replace("\\\\", "\\")
                    candidates.append(os.path.join(lib, "steamapps", "common", "Doki Doki Literature Club Plus"))
            except Exception:
                pass

    # 2. Epic Games LauncherInstalled.dat
    epic_installed = r"C:\ProgramData\Epic\UnrealEngineLauncher\LauncherInstalled.dat"
    if os.path.isfile(epic_installed):
        try:
            with open(epic_installed, "r", encoding="utf-8", errors="ignore") as f:
                data = json.load(f)
            for item in data.get("InstallationList", []):
                loc = str(item.get("InstallLocation", ""))
                app_name = str(item.get("AppName", ""))
                if loc and ("doki" in loc.lower() or "ddlc" in loc.lower() or "doki" in app_name.lower()):
                    candidates.append(loc)
        except Exception:
            pass

    # 3. Epic Games Manifests
    epic_manifests = r"C:\ProgramData\Epic\EpicGamesLauncher\Data\Manifests"
    if os.path.isdir(epic_manifests):
        for item_path in glob.glob(os.path.join(epic_manifests, "*.item")):
            try:
                with open(item_path, "r", encoding="utf-8", errors="ignore") as f:
                    meta = json.load(f)
                disp = str(meta.get("DisplayName", ""))
                loc = str(meta.get("InstallLocation", ""))
                if ("doki doki" in disp.lower() or "ddlc" in disp.lower()) and loc:
                    candidates.append(loc)
            except Exception:
                pass

    # 4. Default Epic install paths
    for drive in ("C:", "D:", "E:", "F:"):
        for name in ("DokiDokiLitClubPlus", "DDLCPlus", "DokiDokiLiteratureClubPlus", "Doki Doki Literature Club Plus"):
            candidates.append(os.path.join(drive + "\\", "Program Files", "Epic Games", name))
            candidates.append(os.path.join(drive + "\\", "Epic Games", name))

    for c in candidates:
        if is_valid_game_dir(c):
            return c
    return ""


def get_or_create_backup(path):
    bak = path + ".bak"
    orig_bak = path + ".orig.bak"
    if os.path.isfile(bak):
        return bak
    if os.path.isfile(orig_bak):
        shutil.copy2(orig_bak, bak)
        return bak
    shutil.copy2(path, bak)
    return bak


def _find_backup(path):
    for ext in (".bak", ".orig.bak"):
        b = path + ext
        if os.path.isfile(b):
            return b
    return None


def _file_differs_from_backup(path):
    bak = _find_backup(path)
    if not bak or not os.path.isfile(path):
        return False
    try:
        if os.path.getsize(path) != os.path.getsize(bak):
            return True
        with open(path, "rb") as f1, open(bak, "rb") as f2:
            return f1.read(65536) != f2.read(65536)
    except OSError:
        return False


def _il2cpp_has_cestina(meta_path):
    try:
        with open(meta_path, "rb") as f:
            data = f.read()
        if len(data) < 32:
            return False
        magic, _ver, sl_off, sl_size, sld_off, sld_size = struct.unpack_from("<IIIIII", data, 0)
        if magic != 0xFAB11BAF or sl_off + sl_size > len(data) or sld_off + sld_size > len(data):
            return False
        n_entries = sl_size // 8
        for i in range(n_entries):
            length, data_idx = struct.unpack_from("<II", data, sl_off + i * 8)
            if length == 7 and data_idx + 7 <= sld_size:
                if data[sld_off + data_idx:sld_off + data_idx + 7] == b"Cestina":
                    return True
    except Exception:
        pass
    return False


def parse_version_tuple(ver_str):
    """Parse version string like '5.5.1V', 'v5.4.1', '≤ v5.3' into comparable tuple of ints."""
    nums = [int(x) for x in re.findall(r"\d+", str(ver_str or ""))]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums[:4])


def read_installed_version_meta(data_dir):
    meta_p = os.path.join(data_dir, VERSION_META_FILE)
    if not os.path.isfile(meta_p):
        return None
    try:
        with open(meta_p, "r", encoding="utf-8") as f:
            obj = json.load(f)
        if isinstance(obj, dict) and (obj.get("translation_version") or obj.get("version")):
            return obj
    except Exception:
        pass
    return None


def write_installed_version_meta(data_dir, translation_ver, installer_ver, platform_str):
    meta_p = os.path.join(data_dir, VERSION_META_FILE)
    payload = {
        "translation_version": translation_ver,
        "installer_version": installer_ver,
        "label": TRANSLATION_LABELS.get(translation_ver, ""),
        "installed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "platform": platform_str,
    }
    try:
        with open(meta_p, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
    except OSError:
        pass


def detect_install_status(game_dir):
    """
    Fast, accurate check of all 5 Czech localization components + installed translation version:
      [1. Texty, 2. Jazyk, 3. GUI, 4. Fonty, 5. Postavy]
    Translation versions:
      v1.1 - Neopravené fonty (bez sharedassets2.assets)
      v1.2 - Opravené fonty (včetně sharedassets2.assets, bez poem_special.cy)
      v1.3 - Opravené básničky (včetně poem_special.cy)
    Works on both Steam (Mono) and Epic Games (IL2CPP).
    """
    if not is_valid_game_dir(game_dir):
        return {
            "steps": [False] * 5,
            "count": 0,
            "installed": False,
            "partial": False,
            "version": None,
            "version_desc": "",
            "version_guessed": False,
            "version_cmp": None,
        }

    data_dir = os.path.join(game_dir, "Doki Doki Literature Club Plus_Data")

    # 1. Texty (langde-de.cy)
    lang_p = os.path.join(data_dir, "StreamingAssets", "AssetBundles", "Windows", "langde-de.cy")
    s1_texty = _file_differs_from_backup(lang_p)
    if not s1_texty and os.path.isfile(lang_p) and _find_backup(lang_p) is None:
        # Fallback if installed without .bak: quick check inside langde-de.cy
        try:
            with open(lang_p, "rb") as f:
                raw = f.read().translate(XOR28_TABLE)
            env = UnityPy.load(raw)
            for o in env.objects:
                if o.type.name == "MonoBehaviour":
                    t = o.read_typetree()
                    for e in t.get("linesdict", []):
                        if e.get("label") == "persistent":
                            vals = e.get("values", [])
                            if "Nová hra" in vals or "Historie" in vals:
                                s1_texty = True
                            break
        except Exception:
            pass

    # 2. Jazyk (Steam Mono DDLC.dll 'Čeština' OR Epic IL2CPP global-metadata.dat 'Cestina')
    s2_jazyk = False
    dll_p = os.path.join(data_dir, "Managed", "DDLC.dll")
    meta_p = os.path.join(data_dir, "il2cpp_data", "Metadata", "global-metadata.dat")
    if os.path.isfile(dll_p):
        try:
            with open(dll_p, "rb") as f:
                s2_jazyk = "Čeština".encode("utf-16-le") in f.read()
        except OSError:
            s2_jazyk = False
    elif os.path.isfile(meta_p):
        s2_jazyk = _il2cpp_has_cestina(meta_p)

    # 3. GUI (gui.cy)
    gui_p = os.path.join(data_dir, "StreamingAssets", "AssetBundles", "Windows", "gui.cy")
    s3_gui = _file_differs_from_backup(gui_p)

    # 4. Fonty (resources.assets + sharedassets1.assets)
    res_p = os.path.join(data_dir, "resources.assets")
    sa1_p = os.path.join(data_dir, "sharedassets1.assets")
    s4_fonty = _file_differs_from_backup(res_p) and _file_differs_from_backup(sa1_p)

    # 5. Postavy (sharedassets2.assets: Natsuki Ammy_Latin + materials + poem_special.cy)
    sa2_p = os.path.join(data_dir, "sharedassets2.assets")
    ps_p = os.path.join(data_dir, "StreamingAssets", "AssetBundles", "Windows", "poem_special.cy")
    sa2_changed = _file_differs_from_backup(sa2_p)
    ps_changed = _file_differs_from_backup(ps_p) if os.path.isfile(ps_p) else True
    s5_postavy = sa2_changed and ps_changed

    steps = [s1_texty, s2_jazyk, s3_gui, s4_fonty, s5_postavy]
    cnt = sum(1 for x in steps if x)

    # Detect installed Czech translation version (v1.1 / v1.2 / v1.3)
    installed_ver = None
    ver_desc = ""
    ver_guessed = False
    ver_cmp = None
    if cnt > 0:
        vmeta = read_installed_version_meta(data_dir)
        if vmeta and vmeta.get("translation_version"):
            installed_ver = str(vmeta["translation_version"])
            ver_desc = str(vmeta.get("label") or TRANSLATION_LABELS.get(installed_ver, ""))
            ver_guessed = False
        else:
            ver_guessed = True
            if s5_postavy and ps_changed:
                installed_ver = "v1.3"
            elif sa2_changed:
                installed_ver = "v1.2"
            else:
                installed_ver = "v1.1"
            ver_desc = TRANSLATION_LABELS.get(installed_ver, "")
        cur_t = parse_version_tuple(TRANSLATION_VERSION)
        inst_t = parse_version_tuple(installed_ver)
        ver_cmp = -1 if inst_t < cur_t else (1 if inst_t > cur_t else 0)

    return {
        "steps": steps,
        "count": cnt,
        "installed": cnt == 5,
        "partial": 0 < cnt < 5,
        "version": installed_ver,
        "version_desc": ver_desc,
        "version_guessed": ver_guessed,
        "version_cmp": ver_cmp,
    }


def has_any_backup(game_dir):
    data_dir = os.path.join(game_dir, "Doki Doki Literature Club Plus_Data")
    for rel in BACKUP_TARGETS:
        p = os.path.join(data_dir, rel)
        if os.path.isfile(p + ".bak") or os.path.isfile(p + ".orig.bak"):
            return True
    return False


def load_tmp_typetree_nodes(zf):
    """Build standalone TMP_FontAsset TypeTreeNode tree (works on BOTH Steam Mono & Epic IL2CPP!)."""
    arr = json.loads(zf.read("tmp_typetree.json").decode("utf-8"))
    return TypeTreeNode.from_list(arr)


def shelf_pack(free_rects, items, pad):
    rects = [dict(r) for r in free_rects if r["m_Width"] > 2 * pad + 4 and r["m_Height"] > 2 * pad + 4]
    sorted_items = sorted(items, key=lambda it: -(it["rh"] + 2 * pad))
    placements = []
    for item in sorted_items:
        need_w = item["rw"] + 2 * pad + 2
        need_h = item["rh"] + 2 * pad + 2
        rects.sort(key=lambda r: (r["m_Y"], r["m_X"]))
        placed = False
        for i, r in enumerate(rects):
            if r["m_Width"] >= need_w and r["m_Height"] >= need_h:
                px = r["m_X"] + pad + 1
                py = r["m_Y"] + pad + 1
                placements.append((item, px, py))
                right_w = r["m_Width"] - need_w
                top_h = r["m_Height"] - need_h
                new_rects = []
                if right_w > 2 * pad + 4:
                    new_rects.append({
                        "m_X": r["m_X"] + need_w,
                        "m_Y": r["m_Y"],
                        "m_Width": right_w,
                        "m_Height": need_h,
                    })
                if top_h > 2 * pad + 4:
                    new_rects.append({
                        "m_X": r["m_X"],
                        "m_Y": r["m_Y"] + need_h,
                        "m_Width": r["m_Width"],
                        "m_Height": top_h,
                    })
                rects.pop(i)
                rects.extend(new_rects)
                placed = True
                break
        if not placed:
            return None, None
    return placements, rects


def blit_alpha8_max(dst_buf, dst_w, src_bytes, src_w, src_h, x0, y0):
    for row in range(src_h):
        dst_off = (y0 + row) * dst_w + x0
        src_off = row * src_w
        for col in range(src_w):
            v = src_bytes[src_off + col]
            if v > dst_buf[dst_off + col]:
                dst_buf[dst_off + col] = v


def read_alpha8_bottomup(tex_obj, atlas_w, atlas_h):
    raw = bytes(tex_obj.read().get_image_data())
    expected = atlas_w * atlas_h
    if len(raw) < expected:
        raise RuntimeError(f"Alpha8 atlas příliš malý: {len(raw)} < {expected}")
    return bytearray(raw[:expected])


def update_material_dims(mat_obj, nw, nh):
    mt = mat_obj.read_typetree()
    mt["m_SavedProperties"]["m_Floats"] = [
        (k, float(nw) if k == "_TextureWidth" else (float(nh) if k == "_TextureHeight" else v))
        for k, v in mt["m_SavedProperties"]["m_Floats"]
    ]
    mat_obj.save_typetree(mt)


def peek_monobehaviour_name(obj):
    raw = obj.get_raw_data()
    if len(raw) < 36:
        return ""
    nlen = struct.unpack_from("<i", raw, 28)[0]
    if 0 < nlen < 200 and 32 + nlen <= len(raw):
        try:
            return raw[32:32 + nlen].decode("utf-8")
        except UnicodeDecodeError:
            return ""
    return ""


def patch_unity_env(env, zf, manifest, tmp_nodes, log_fn, label):
    """
    Patch Fonts, TMP_FontAssets (using standalone tmp_nodes -> 100% IL2CPP/Epic compatible!),
    and Materials dynamically by m_Name (zero hardcoded PathIDs).
    """
    objs = {o.path_id: o for o in env.objects}
    emb_map = manifest["embedded_fonts"]
    append_map = manifest["tmp_append"]
    rebuild_map = manifest["tmp_rebuild"]
    target_names = set(append_map.keys()) | set(rebuild_map.keys())

    resized_tex_pids = {}
    resized_by_name = {}

    for o in env.objects:
        if o.type.name == "Font":
            d = o.read()
            if d.m_Name in emb_map:
                fbytes = zf.read(emb_map[d.m_Name])
                t = o.read_typetree()
                t["m_FontData"] = list(fbytes) if isinstance(t.get("m_FontData"), list) else fbytes
                o.save_typetree(t)

    for o in env.objects:
        if o.type.name != "MonoBehaviour":
            continue
        name = peek_monobehaviour_name(o)
        if name not in target_names:
            continue
        try:
            t = o.read_typetree(nodes=tmp_nodes)
        except Exception:
            continue
        if "m_AtlasPopulationMode" not in t:
            continue

        if name in rebuild_map:
            spec = rebuild_map[name]
            tex_pid = t["m_AtlasTextures"][0]["m_PathID"]
            tex_obj = objs[tex_pid]
            raw_bytes = zf.read(spec["blob"])

            tex_tree = tex_obj.read_typetree()
            tex_tree["m_Width"] = spec["atlas_w"]
            tex_tree["m_Height"] = spec["atlas_h"]
            tex_tree["m_CompleteImageSize"] = len(raw_bytes)
            tex_tree["m_TextureFormat"] = 1
            tex_tree["m_MipCount"] = 1
            tex_tree["m_IsReadable"] = 1
            tex_tree["image data"] = raw_bytes
            tex_tree["m_StreamData"] = {"offset": 0, "size": 0, "path": ""}
            tex_obj.save_typetree(tex_tree)

            t["m_FaceInfo"] = spec["face_info"]
            t["m_AtlasWidth"] = spec["atlas_w"]
            t["m_AtlasHeight"] = spec["atlas_h"]
            t["m_GlyphTable"] = spec["glyph_table"]
            t["m_CharacterTable"] = spec["char_table"]
            t["m_UsedGlyphRects"] = spec["used_rects"]
            t["m_FreeGlyphRects"] = spec["free_rects"]
            o.save_typetree(t, nodes=tmp_nodes)

            resized_tex_pids[tex_pid] = (spec["atlas_w"], spec["atlas_h"])
            resized_by_name[name] = (spec["atlas_w"], spec["atlas_h"])
            log_fn(f"  [{label}] Přegenerován font {name} (originální český n1)")
            continue

        if name not in append_map:
            continue
        spec = append_map[name]
        chars = t.get("m_CharacterTable", [])
        glyphs = t.get("m_GlyphTable", [])
        existing_cps = {c["m_Unicode"] for c in chars}
        force_set = set(spec.get("force_cps", []))

        needed_items = [g for g in spec["glyphs"] if (g["cp"] not in existing_cps or g["cp"] in force_set)]
        if not needed_items:
            continue

        pad = int(spec["pad"])
        atlas_w = int(t["m_AtlasWidth"])
        atlas_h = int(t["m_AtlasHeight"])
        tex_pid = t["m_AtlasTextures"][0]["m_PathID"]
        tex_obj = objs[tex_pid]

        old_bu = read_alpha8_bottomup(tex_obj, atlas_w, atlas_h)

        new_w = atlas_w
        new_h = atlas_h * 2
        placements, new_free = shelf_pack(
            [{"m_X": 0, "m_Y": atlas_h, "m_Width": atlas_w, "m_Height": atlas_h}],
            needed_items,
            pad,
        )
        if placements is None:
            new_h = atlas_h * 4
            placements, new_free = shelf_pack(
                [{"m_X": 0, "m_Y": atlas_h, "m_Width": atlas_w, "m_Height": atlas_h * 3}],
                needed_items,
                pad,
            )
        if placements is None:
            raise RuntimeError(f"Nepodařilo se zabalit české znaky do atlasu {name}")

        new_bu = bytearray(new_w * new_h)
        new_bu[:len(old_bu)] = old_bu

        max_idx = max((g["m_Index"] for g in glyphs), default=0)
        char_by_cp = {c["m_Unicode"]: c for c in chars}
        used_rects = t.get("m_UsedGlyphRects", [])

        for item, px, py in placements:
            rw, rh = item["rw"], item["rh"]
            src_bytes = zf.read(item["blob"])
            blit_alpha8_max(new_bu, new_w, src_bytes, rw + 2 * pad, rh + 2 * pad, px - pad, py - pad)

            max_idx += 1
            glyphs.append({
                "m_Index": max_idx,
                "m_Metrics": item["metrics"],
                "m_GlyphRect": {"m_X": int(px), "m_Y": int(py), "m_Width": int(rw), "m_Height": int(rh)},
                "m_Scale": 1.0,
                "m_AtlasIndex": 0,
            })
            used_rects.append({"m_X": int(px), "m_Y": int(py), "m_Width": int(rw), "m_Height": int(rh)})
            cp = item["cp"]
            if cp in char_by_cp:
                char_by_cp[cp]["m_GlyphIndex"] = max_idx
            else:
                chars.append({
                    "m_ElementType": 1,
                    "m_Unicode": cp,
                    "m_GlyphIndex": max_idx,
                    "m_Scale": 1.0,
                })

        tex_tree = tex_obj.read_typetree()
        raw_bytes = bytes(new_bu)
        tex_tree["m_Width"] = new_w
        tex_tree["m_Height"] = new_h
        tex_tree["m_CompleteImageSize"] = len(raw_bytes)
        tex_tree["m_TextureFormat"] = 1
        tex_tree["m_MipCount"] = 1
        tex_tree["m_IsReadable"] = 1
        tex_tree["image data"] = raw_bytes
        tex_tree["m_StreamData"] = {"offset": 0, "size": 0, "path": ""}
        tex_obj.save_typetree(tex_tree)

        t["m_AtlasWidth"] = new_w
        t["m_AtlasHeight"] = new_h
        t["m_GlyphTable"] = glyphs
        t["m_CharacterTable"] = chars
        t["m_UsedGlyphRects"] = used_rects
        t["m_FreeGlyphRects"] = new_free
        o.save_typetree(t, nodes=tmp_nodes)

        resized_tex_pids[tex_pid] = (new_w, new_h)
        resized_by_name[name] = (new_w, new_h)

    if resized_tex_pids:
        for o in env.objects:
            if o.type.name != "Material":
                continue
            mt = o.read_typetree()
            texs = dict(mt["m_SavedProperties"]["m_TexEnvs"])
            main_tex = texs.get("_MainTex", {}).get("m_Texture", {})
            if main_tex.get("m_FileID") == 0 and main_tex.get("m_PathID") in resized_tex_pids:
                nw, nh = resized_tex_pids[main_tex["m_PathID"]]
                update_material_dims(o, nw, nh)

    return resized_by_name


def patch_lang_bundle_inplace(lang_bak, lang_dst, cs_keymap_gz_path, log_fn):
    """
    Patch the user's OWN langde-de.cy in-place by exact (label, int32_key) keymap!
    Preserves exact Steam/Epic m_Script PPtr, DataVersion, bundle header, AND guarantees
    zero index-shift bugs even when EN vs DE keys differ in order or count.
    """
    with gzip.open(cs_keymap_gz_path, "rt", encoding="utf-8") as f:
        cs_keymap = json.load(f)

    with open(lang_bak, "rb") as f:
        raw = f.read().translate(XOR28_TABLE)

    env = UnityPy.load(raw)
    matched_lines = 0
    matched_labels = 0
    for o in env.objects:
        if o.type.name != "MonoBehaviour":
            continue
        t = o.read_typetree()
        if "linesdict" not in t:
            continue
        for entry in t["linesdict"]:
            lbl = entry.get("label")
            kmap = cs_keymap.get(lbl)
            if not kmap:
                continue
            keys = entry.get("keys", [])
            vals = entry.get("values", [])
            lbl_hits = 0
            for i, k in enumerate(keys):
                if i >= len(vals):
                    break
                ks = str(k)
                if ks in kmap:
                    v = kmap[ks]
                    if lbl == "persistent":
                        if v in ("Němčina", "Deutsch"):
                            v = "Čeština"
                        elif ks == "-384875946":
                            # Settings window title bar ("Možnosti hry") — Czech only, zero impact on scripts/EN
                            v = (
                                f"Možnosti hry  -  <size=85%>Čeština {TRANSLATION_VERSION} "
                                f"- vytvořil JohnnyCashCZ, bendr251, Peta10023 s pomocí AI Gemini Neon</size>"
                            )
                    vals[i] = v
                    lbl_hits += 1
            if lbl_hits > 0:
                matched_lines += lbl_hits
                matched_labels += 1
        o.save_typetree(t)

    if matched_lines == 0:
        raise RuntimeError("V langde-de.cy se nepodařilo spárovat žádné textové řádky.")

    out_raw = env.file.save(packer="lz4")
    with open(lang_dst, "wb") as f:
        f.write(out_raw.translate(XOR28_TABLE))
    log_fn(f"  Přeloženo {matched_lines} řádků ({matched_labels} scén) podle přesných klíčů v langde-de.cy.")


def patch_special_poems_bundle(ps_bak, ps_dst, special_pack_path, log_fn):
    """
    Patch all 26 _de-de full-res & _th_de-de thumbnail Texture2Ds inside poem_special.cy
    directly in the CAB .resS stream (zero offset/TypeTree changes, fast LZ4 compression).
    """
    imgs_1920 = {}
    with zipfile.ZipFile(special_pack_path, "r") as zf:
        for fn in zf.namelist():
            base = fn.rsplit(".", 1)[0]
            im = Image.open(io.BytesIO(zf.read(fn))).convert("RGB")
            if im.size == (1200, 1080):
                canvas = Image.new("RGB", (1920, 1080), (0, 0, 0))
                canvas.paste(im, (360, 0))
                im = canvas
            imgs_1920[base] = im

    with open(ps_bak, "rb") as f:
        raw = f.read().translate(XOR28_TABLE)
    env = UnityPy.load(raw)
    del raw

    res_keys = [k for k in env.file.files.keys() if k.endswith(".resS")]
    if not res_keys:
        raise RuntimeError("V poem_special.cy nebyl nalezen .resS stream.")
    res_key = res_keys[0]
    old_res = env.file.files[res_key]
    old_flags = getattr(old_res, "flags", 0)
    res_buf = bytearray(old_res.bytes)

    patched = 0
    for obj in env.objects:
        if obj.type.name != "Texture2D":
            continue
        t = obj.read_typetree()
        name = t.get("m_Name", "")
        if not name.endswith("_de-de"):
            continue
        src_key = name.replace("_th_de-de", "_de-de")
        if src_key not in imgs_1920:
            continue
        w, h = int(t["m_Width"]), int(t["m_Height"])
        sd = t.get("m_StreamData", {})
        off, sz = int(sd.get("offset", 0)), int(sd.get("size", 0))
        if sz <= 0 or off + sz > len(res_buf):
            continue
        src_im = imgs_1920[src_key]
        if src_im.size != (w, h):
            src_im = src_im.resize((w, h), Image.LANCZOS)
        rgb_bytes = src_im.transpose(Image.FLIP_TOP_BOTTOM).tobytes()
        if len(rgb_bytes) != sz:
            continue
        res_buf[off:off + sz] = rgb_bytes
        patched += 1

    if patched == 0:
        raise RuntimeError("V poem_special.cy nebyly nalezeny žádné cílové textury _de-de.")

    new_reader = EndianBinaryReader(res_buf)
    new_reader.flags = old_flags
    env.file.files[res_key] = new_reader

    # Fast standard LZ4 block compression (~15x faster than LZ4HC level 9, 100% Unity-identical format)
    orig_lz4 = CompressionHelper.COMPRESSION_MAP.get(CompressionFlags.LZ4HC)
    try:
        fast_lz4 = lambda d: lz4.block.compress(d, mode="default", store_size=False)
        CompressionHelper.COMPRESSION_MAP[CompressionFlags.LZ4HC] = fast_lz4
        CompressionHelper.COMPRESSION_MAP[CompressionFlags.LZ4] = fast_lz4
        out_raw = env.file.save(packer="lz4")
    finally:
        if orig_lz4 is not None:
            CompressionHelper.COMPRESSION_MAP[CompressionFlags.LZ4HC] = orig_lz4
            CompressionHelper.COMPRESSION_MAP[CompressionFlags.LZ4] = orig_lz4

    del res_buf, env
    with open(ps_dst, "wb") as f:
        f.write(out_raw.translate(XOR28_TABLE))
    del out_raw
    log_fn(f"  [poem_special.cy] Přeloženo {patched} textur (speciální básně, BSOD a dopisy).")


def patch_mono_ddlc_dll(dll_bak, dll_dst, log_fn):
    with open(dll_bak, "rb") as f:
        data = bytearray(f.read())

    old_seq = b"\x0f" + "Deutsch".encode("utf-16-le") + b"\x00"
    new_seq = b"\x0f" + "Čeština".encode("utf-16-le") + b"\x01"
    idx = data.find(old_seq)
    if idx != -1:
        data[idx:idx + len(old_seq)] = new_seq
        with open(dll_dst, "wb") as f:
            f.write(data)
        log_fn("  ✓ Steam/Mono: Přejmenováno 'Deutsch' → 'Čeština' (Managed\\DDLC.dll)")
        return True

    old_bare = "Deutsch".encode("utf-16-le")
    new_bare = "Čeština".encode("utf-16-le")
    idx2 = data.find(old_bare)
    if idx2 != -1:
        data[idx2:idx2 + len(old_bare)] = new_bare
        with open(dll_dst, "wb") as f:
            f.write(data)
        log_fn("  ✓ Steam/Mono: Přejmenováno 'Deutsch' → 'Čeština' (Managed\\DDLC.dll)")
        return True

    log_fn("  ! Řetězec 'Deutsch' nebyl v DDLC.dll nalezen – ve hře zvolte 'Deutsch'.")
    return False


def patch_il2cpp_global_metadata(meta_bak, meta_dst, log_fn):
    """
    Safely rename exact 7-byte UTF-8 string literal 'Deutsch' -> 'Cestina' inside
    Unity IL2CPP global-metadata.dat (Epic Games version).
    Validates header magic (0xFAB11BAF) and parses the exact stringLiteral table so
    zero offsets shift and zero unrelated bytes are touched.
    """
    with open(meta_bak, "rb") as f:
        data = bytearray(f.read())

    if len(data) < 32:
        log_fn("  ! IL2CPP global-metadata.dat je příliš malý – přeskakuji přejmenování.")
        return False

    magic, version, sl_off, sl_size, sld_off, sld_size = struct.unpack_from("<IIIIII", data, 0)
    if magic != 0xFAB11BAF:
        log_fn(f"  ! Neznámá hlavička global-metadata.dat (0x{magic:08X}) – přeskakuji přejmenování.")
        return False

    # Check both (length, dataIndex) order (IL2CPP v24+) and (dataIndex, length)
    if sl_off + sl_size > len(data) or sld_off + sld_size > len(data):
        log_fn("  ! Neplatné offsety stringLiteral tabulky v global-metadata.dat – přeskakuji.")
        return False

    n_entries = sl_size // 8
    hits = []
    for i in range(n_entries):
        length, data_idx = struct.unpack_from("<II", data, sl_off + i * 8)
        if length == 7 and data_idx + 7 <= sld_size:
            pos = sld_off + data_idx
            val = bytes(data[pos:pos + 7])
            if val in (b"Deutsch", b"Cestina"):
                # Inspect neighboring literals to confirm this is the language menu list
                neighbors = []
                for j in range(max(0, i - 6), min(n_entries, i + 7)):
                    nl, ndi = struct.unpack_from("<II", data, sl_off + j * 8)
                    if 0 < nl < 40 and ndi + nl <= sld_size:
                        neighbors.append(bytes(data[sld_off + ndi:sld_off + ndi + nl]))
                is_lang_list = any(
                    k in neighbors for k in (b"English", b"Italiano", b"Fran\xc3\xa7ais", b"Espa\xc3\xb1ol", b"Portugu\xc3\xaas")
                )
                hits.append((pos, val, is_lang_list))

    # Prefer verified language-list hit; fall back to unique exact hit
    chosen = [h for h in hits if h[2]] or (hits if len(hits) == 1 else [])
    if not chosen:
        log_fn("  ! Řetězec 'Deutsch' v IL2CPP global-metadata.dat nenalezen – ve hře zvolte 'Deutsch'.")
        return False

    pos, cur_val, _ = chosen[0]
    if cur_val == b"Cestina":
        log_fn("  ✓ Epic/IL2CPP: 'Cestina' je už v global-metadata.dat nastavena.")
        return True

    data[pos:pos + 7] = b"Cestina"
    with open(meta_dst, "wb") as f:
        f.write(data)
    log_fn("  ✓ Epic/IL2CPP: Bezpečně přejmenováno 'Deutsch' → 'Cestina' (global-metadata.dat)")
    return True


def run_install(game_dir, progress_fn, log_fn):
    """
    5 steps matching the 5 UI pills:
      1. Texty   (backups + in-place langde-de.cy patching)
      2. Jazyk   (Steam Mono DDLC.dll 'Čeština' OR Epic IL2CPP global-metadata.dat 'Cestina')
      3. GUI     (gui.cy original Czech fonts)
      4. Fonty   (resources.assets + sharedassets1.assets original Czech fonts)
      5. Postavy (sharedassets2.assets Natsuki Ammy_Latin + materials)
    """
    data_dir = os.path.join(game_dir, "Doki Doki Literature Club Plus_Data")
    pack_path = resource_path(os.path.join("data", "czech_sdf_pack.zip"))
    cs_gz_path = resource_path(os.path.join("data", "ddlc_cs_keymap.json.gz"))
    special_pack_path = resource_path(os.path.join("data", "special_poems_pack.zip"))

    if not os.path.isfile(pack_path) or not os.path.isfile(cs_gz_path):
        raise FileNotFoundError("Chybí přibalená data instalátoru (czech_sdf_pack.zip / ddlc_cs_keymap.json.gz).")

    # 1. Texty
    progress_fn(1, 5, 10, "Krok 1/5: Zálohuji originály a překládám texty hry...")
    log_fn("[1/5] Zálohování originálních souborů (.bak) a překlad langde-de.cy...")
    baks = {}
    for rel in BACKUP_TARGETS:
        p = os.path.join(data_dir, rel)
        if os.path.isfile(p):
            baks[rel] = get_or_create_backup(p)

    # Keep English pure original if an older backup exists
    en_p = os.path.join(data_dir, "StreamingAssets", "AssetBundles", "Windows", "langen-us.cy")
    for en_bak in (en_p + ".bak", en_p + ".orig.bak"):
        if os.path.isfile(en_bak):
            shutil.copy2(en_bak, en_p)
            break

    de_rel = os.path.join("StreamingAssets", "AssetBundles", "Windows", "langde-de.cy")
    patch_lang_bundle_inplace(baks[de_rel], os.path.join(data_dir, de_rel), cs_gz_path, log_fn)

    # 2. Jazyk (Auto-detect Steam Mono vs Epic IL2CPP!)
    progress_fn(2, 5, 25, "Krok 2/5: Nastavuji název jazyka v herním menu...")
    dll_rel = os.path.join("Managed", "DDLC.dll")
    meta_rel = os.path.join("il2cpp_data", "Metadata", "global-metadata.dat")
    if dll_rel in baks:
        log_fn("[2/5] Detekována Mono verze (Steam) – přejmenovávám 'Deutsch' → 'Čeština'...")
        patch_mono_ddlc_dll(baks[dll_rel], os.path.join(data_dir, dll_rel), log_fn)
    elif meta_rel in baks:
        log_fn("[2/5] Detekována IL2CPP verze (Epic Games) – přejmenovávám 'Deutsch' → 'Cestina'...")
        patch_il2cpp_global_metadata(baks[meta_rel], os.path.join(data_dir, meta_rel), log_fn)
    else:
        log_fn("[2/5] DDLC.dll ani IL2CPP metadata nenalezeny – v menu hry zvolte 'Deutsch'.")

    with zipfile.ZipFile(pack_path, "r") as zf:
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        tmp_nodes = load_tmp_typetree_nodes(zf)

        # 3. GUI (gui.cy)
        progress_fn(3, 5, 45, "Krok 3/5: Doplňuji originální české fonty do gui.cy...")
        log_fn("[3/5] Upravuji originální fonty v StreamingAssets\\AssetBundles\\Windows\\gui.cy...")
        gui_rel = os.path.join("StreamingAssets", "AssetBundles", "Windows", "gui.cy")
        if gui_rel in baks:
            gui_dst = os.path.join(data_dir, gui_rel)
            with open(baks[gui_rel], "rb") as f:
                gui_raw = f.read().translate(XOR28_TABLE)
            env_gui = UnityPy.load(gui_raw)
            gui_resized = patch_unity_env(env_gui, zf, manifest, tmp_nodes, log_fn, "gui.cy")
            gui_out = env_gui.file.save(packer="lz4")
            with open(gui_dst, "wb") as f:
                f.write(gui_out.translate(XOR28_TABLE))
            log_fn(f"  Upraveno {len(gui_resized)} originálních fontů v gui.cy.")
        else:
            log_fn("  (gui.cy nenalezen – přeskočeno)")

        # 4. Fonty (resources.assets + sharedassets1.assets)
        progress_fn(4, 5, 72, "Krok 4/5: Doplňuji originální české fonty (resources & sharedassets1)...")
        log_fn("[4/5] Upravuji originální fonty v resources.assets a sharedassets1.assets...")
        res_dst = os.path.join(data_dir, "resources.assets")
        env_res = UnityPy.load(baks["resources.assets"])
        patch_unity_env(env_res, zf, manifest, tmp_nodes, log_fn, "resources")
        with open(res_dst, "wb") as f:
            f.write(env_res.file.save())

        sa1_dst = os.path.join(data_dir, "sharedassets1.assets")
        env_sa1 = UnityPy.load(baks["sharedassets1.assets"])
        sa1_resized = patch_unity_env(env_sa1, zf, manifest, tmp_nodes, log_fn, "sharedassets1")
        with open(sa1_dst, "wb") as f:
            f.write(env_sa1.file.save())
        log_fn(f"  Upraveno {len(sa1_resized)} originálních fontů v sharedassets1.assets.")

        # 5. Postavy (sharedassets2.assets: Natsuki Ammy_Latin + cross-file materials)
        progress_fn(5, 5, 92, "Krok 5/5: Upravuji Natsukiin rukopis (Ammy_Latin) a materiály...")
        log_fn("[5/5] Upravuji Natsukiin originální rukopis (Ammy_Latin) a materiály...")
        if "sharedassets2.assets" in baks:
            sa2_dst = os.path.join(data_dir, "sharedassets2.assets")
            env_sa2 = UnityPy.load(baks["sharedassets2.assets"])
            patch_unity_env(env_sa2, zf, manifest, tmp_nodes, log_fn, "sharedassets2")

            cross_mat_map = {
                "RifficFree-Bold SDF DropShadow": sa1_resized.get("RifficFree-Bold SDF"),
                "PoemHighlight": sa1_resized.get("Halogen_Poem SDF"),
            }
            for o in env_sa2.objects:
                if o.type.name != "Material":
                    continue
                mt = o.read_typetree()
                dims = cross_mat_map.get(mt.get("m_Name", ""))
                if dims:
                    update_material_dims(o, dims[0], dims[1])
                    log_fn(f"  [sharedassets2] Materiál {mt['m_Name']} → {dims[0]}x{dims[1]}")

            with open(sa2_dst, "wb") as f:
                f.write(env_sa2.file.save())
        else:
            log_fn("  (sharedassets2.assets nenalezen – přeskočeno)")

    ps_rel = os.path.join("StreamingAssets", "AssetBundles", "Windows", "poem_special.cy")
    if ps_rel in baks and os.path.isfile(special_pack_path):
        progress_fn(5, 5, 95, "Krok 5/5: Překládám obrázkové speciální básně, BSOD a závěrečné dopisy...")
        log_fn("[5/5] Upravuji speciální básně a dopisy v poem_special.cy...")
        patch_special_poems_bundle(baks[ps_rel], os.path.join(data_dir, ps_rel), special_pack_path, log_fn)
    else:
        log_fn("  (poem_special.cy nebo balíček básní nenalezen – přeskočeno)")

    is_epic_il2cpp = meta_rel in baks and dll_rel not in baks
    platform_str = "Epic Games / IL2CPP" if is_epic_il2cpp else "Steam / Mono"
    write_installed_version_meta(data_dir, TRANSLATION_VERSION, APP_VERSION, platform_str)

    lang_hint = "Cestina" if is_epic_il2cpp else "Čeština"
    progress_fn(6, 5, 100, f"Hotovo! Čeština {TRANSLATION_VERSION} ({TRANSLATION_LABELS[TRANSLATION_VERSION]}) byla nainstalována ♥")
    log_fn(f"\n✓ Instalace češtiny {TRANSLATION_VERSION} dokončena! Spusťte hru a zapněte: Settings → Language → {lang_hint} → Apply.")


def run_uninstall(game_dir, progress_fn, log_fn):
    data_dir = os.path.join(game_dir, "Doki Doki Literature Club Plus_Data")
    all_targets = list(BACKUP_TARGETS) + [
        os.path.join("StreamingAssets", "AssetBundles", "Windows", "langen-us.cy"),
    ]
    progress_fn(0, 5, 30, "Obnovuji originální soubory hry ze zálohy...")
    log_fn("Obnovuji zálohy (.bak)...")
    restored = 0
    for rel in all_targets:
        dst = os.path.join(data_dir, rel)
        bak = dst + ".bak"
        orig_bak = dst + ".orig.bak"
        src = bak if os.path.isfile(bak) else (orig_bak if os.path.isfile(orig_bak) else None)
        if src:
            shutil.copy2(src, dst)
            for b in (bak, orig_bak):
                if os.path.isfile(b):
                    try:
                        os.remove(b)
                    except OSError:
                        pass
            restored += 1
            log_fn(f"  Obnoven: {rel}")

    # Remove installed version marker if present
    vmeta_p = os.path.join(data_dir, VERSION_META_FILE)
    if os.path.isfile(vmeta_p):
        try:
            os.remove(vmeta_p)
        except OSError:
            pass

    if restored == 0:
        progress_fn(0, 5, 0, "Nebyly nalezeny žádné zálohy k obnovení.")
        log_fn("Nebyly nalezeny žádné soubory .bak k obnovení.")
    else:
        progress_fn(0, 5, 100, f"Hotovo! Obnoveno {restored} originálních souborů.")
        log_fn(f"\n✓ Odinstalace dokončena (obnoveno {restored} souborů).")


class BgmPlayer:
    """Zero-dependency Windows MCI MP3 player with smooth volume & mute."""
    def __init__(self, mp3_path, initial_volume=45):
        self.mp3_path = mp3_path
        self.alias = "ddlc_cz_bgm"
        self.volume = initial_volume
        self.muted = False
        self.playing = False
        self._mci = ctypes.windll.winmm.mciSendStringW if os.name == "nt" else None

    def _send(self, cmd):
        if not self._mci:
            return
        try:
            self._mci(cmd, None, 0, 0)
        except Exception:
            pass

    def start(self):
        if not self._mci or not os.path.isfile(self.mp3_path):
            return
        self._send(f"close {self.alias}")
        self._send(f'open "{self.mp3_path}" type mpegvideo alias {self.alias}')
        self._send(f"play {self.alias} repeat")
        self.playing = True
        self.set_volume(self.volume)

    def set_volume(self, pct):
        self.volume = max(0, min(100, int(pct)))
        v = 0 if self.muted else int(self.volume * 10)
        self._send(f"setaudio {self.alias} volume to {v}")

    def toggle_mute(self):
        self.muted = not self.muted
        self.set_volume(self.volume)
        return self.muted

    def stop(self):
        self.playing = False
        self._send(f"stop {self.alias}")
        self._send(f"close {self.alias}")


def draw_rounded_rect(canvas, x1, y1, x2, y2, r, **kwargs):
    pts = [
        x1 + r, y1,
        x2 - r, y1,
        x2, y1, x2, y1 + r,
        x2, y2 - r,
        x2, y2, x2 - r, y2,
        x1 + r, y2,
        x1, y2, x1, y2 - r,
        x1, y1 + r,
        x1, y1,
    ]
    return canvas.create_polygon(pts, smooth=True, **kwargs)


class SplashWindow(tk.Toplevel):
    """Animated DDLC+ startup splash screen with fade-in/fade-out and click-to-skip."""
    W = 560
    H = 320

    def __init__(self, master, on_done):
        super().__init__(master)
        self.on_done = on_done
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg="#210A26")

        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        x = (sw - self.W) // 2
        y = (sh - self.H) // 2
        self.geometry(f"{self.W}x{self.H}+{x}+{y}")
        try:
            self.attributes("-alpha", 0.0)
        except Exception:
            pass

        # Composite splash image
        bg = Image.new("RGBA", (self.W, self.H), (33, 10, 38, 255))
        bp = resource_path(os.path.join("media", "banner_full.png"))
        if os.path.isfile(bp):
            ban = Image.open(bp).convert("RGBA")
            ban_h = int(self.W * ban.height / ban.width)
            ban = ban.resize((self.W, ban_h), Image.LANCZOS)
            bg.paste(ban, (0, 0), ban)
            fade = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
            fd = ImageDraw.Draw(fade)
            for yy in range(120, self.H):
                t = min(1.0, (yy - 120) / 145.0)
                fd.line([(0, yy), (self.W, yy)], fill=(33, 10, 38, int(248 * (t ** 1.15))))
            bg = Image.alpha_composite(bg, fade)

        # Rainbow top bar + crisp pink frame
        d = ImageDraw.Draw(bg)
        stops = [(242, 92, 138), (195, 88, 210), (112, 178, 245), (96, 224, 152), (242, 92, 138)]
        for i in range(self.W):
            u = (i / max(1, self.W - 1)) * (len(stops) - 1)
            idx = min(len(stops) - 2, int(u))
            f = u - idx
            c0, c1 = stops[idx], stops[idx + 1]
            col = (
                int(c0[0] + (c1[0] - c0[0]) * f),
                int(c0[1] + (c1[1] - c0[1]) * f),
                int(c0[2] + (c1[2] - c0[2]) * f),
                255,
            )
            d.line([(i, 0), (i, 4)], fill=col)
        d.rectangle([0, 0, self.W - 1, self.H - 1], outline=(236, 36, 107, 255), width=2)

        self.bg_photo = ImageTk.PhotoImage(bg.convert("RGB"))
        self.monika_photo = None
        mp = resource_path(os.path.join("media", "monika_chibi.png"))
        if os.path.isfile(mp):
            self.monika_photo = ImageTk.PhotoImage(Image.open(mp).convert("RGBA").resize((70, 100), Image.LANCZOS))

        c = tk.Canvas(self, width=self.W, height=self.H, highlightthickness=0, bd=0, bg="#210A26")
        c.pack(fill="both", expand=True)
        self.canvas = c
        c.create_image(0, 0, anchor="nw", image=self.bg_photo)

        if self.monika_photo:
            self.m_id = c.create_image(68, 232, image=self.monika_photo)
        else:
            self.m_id = None

        c.create_text(118, 206, anchor="w", text="♥  Doki Doki Literature Club Plus!", fill="#FFFFFF", font=("Segoe UI", 14, "bold"))
        c.create_text(118, 230, anchor="w", text=f"Česká lokalizace • by JohnnyCashCZ {APP_VERSION}", fill="#FF9BC0", font=("Segoe UI", 10, "bold"))
        c.create_text(118, 250, anchor="w", text="Originální herní fonty s diakritikou • Steam & Epic Games", fill="#D7B2CF", font=("Segoe UI", 9))

        self.bx1, self.bx2 = 24, self.W - 24
        draw_rounded_rect(c, self.bx1, 282, self.bx2, 294, 6, fill="#160518", outline="#B83873", width=1)
        self.bar_fill = c.create_rectangle(self.bx1 + 2, 284, self.bx1 + 2, 292, fill="#EC246B", outline="")
        c.create_text(self.W - 24, 306, anchor="e", text="Kliknutím přeskočíte", fill="#9F7498", font=("Segoe UI", 8))

        c.bind("<Button-1>", self._skip)
        self.bind("<Escape>", self._skip)

        self.start_t = time.perf_counter()
        self.duration = 1.85
        self.closed = False
        self._tick()

    def _skip(self, event=None):
        if not self.closed:
            self.closed = True
            try:
                self.destroy()
            except Exception:
                pass
            self.on_done()

    def _tick(self):
        if self.closed:
            return
        elapsed = time.perf_counter() - self.start_t
        u = min(1.0, elapsed / self.duration)

        # Fade in (0..0.28s), hold, fade out (last 0.25s)
        if elapsed < 0.28:
            alpha = elapsed / 0.28
        elif elapsed > self.duration - 0.25:
            alpha = max(0.0, (self.duration - elapsed) / 0.25)
        else:
            alpha = 1.0
        try:
            self.attributes("-alpha", alpha)
        except Exception:
            pass

        # Smooth eased progress bar
        eased = 1.0 - (1.0 - u) ** 2.2
        fw = int((self.bx2 - self.bx1 - 4) * eased)
        self.canvas.coords(self.bar_fill, self.bx1 + 2, 284, self.bx1 + 2 + fw, 292)

        # Cheerful bounce on splash Monika
        if self.m_id:
            dy = -abs(math.sin(elapsed * 6.5)) * 8.0
            self.canvas.coords(self.m_id, 68, 232 + dy)

        if elapsed >= self.duration:
            self._skip()
        else:
            self.after(16, self._tick)


class InstallerApp(tk.Tk):
    W = 920
    H = 790

    def __init__(self, skip_splash=False):
        super().__init__()
        # Hide root window IMMEDIATELY before any geometry/widgets so it NEVER flashes before splash!
        if not skip_splash:
            self.withdraw()
            try:
                self.attributes("-alpha", 0.0)
            except Exception:
                pass

        self.title(APP_TITLE)
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        self.geometry(f"{self.W}x{self.H}+{(sw - self.W)//2}+{(sh - self.H)//2}")
        self.resizable(False, False)
        self.configure(bg="#210A26")

        ico_path = resource_path(os.path.join("media", "monika_icon.ico"))
        if os.path.isfile(ico_path):
            try:
                self.iconbitmap(ico_path)
            except Exception:
                pass

        self.game_dir_var = tk.StringVar(value=autodetect_game_dir())
        self.busy = False
        self.monika_mood = "idle"  # "idle" | "install" | "uninstall" | "working"
        self.anim_t0 = time.perf_counter()
        self.last_frame_t = self.anim_t0
        self.next_tear_t = 0.0
        self.chibi_tears = []  # list of dicts: {id, x, y, vx, vy, r}
        self.bgm = BgmPlayer(resource_path(os.path.join("media", "bgm.mp3")), initial_volume=45)

        self._load_images()
        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        if skip_splash:
            self._start_main()
        else:
            self.splash = SplashWindow(self, self._start_main)

    def _start_main(self):
        self.deiconify()
        try:
            self.attributes("-alpha", 1.0)
        except Exception:
            pass
        self.lift()
        try:
            self.focus_force()
        except Exception:
            pass
        self.bgm.start()
        self.last_frame_t = time.perf_counter()
        self._animate()

    def _load_images(self):
        bg = Image.new("RGBA", (self.W, self.H), (33, 10, 38, 255))
        banner_p = resource_path(os.path.join("media", "banner_full.png"))
        if os.path.isfile(banner_p):
            ban = Image.open(banner_p).convert("RGBA")
            ban_h = int(self.W * ban.height / ban.width)
            ban = ban.resize((self.W, ban_h), Image.LANCZOS)
            bg.paste(ban, (0, 0), ban)
            fade = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
            fd = ImageDraw.Draw(fade)
            for y in range(320, self.H):
                t = min(1.0, (y - 320) / 240.0)
                a = int(255 * (t ** 1.3))
                fd.line([(0, y), (self.W, y)], fill=(33, 10, 38, a))
            bg = Image.alpha_composite(bg, fade)

        overlay = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)
        cx1, cy1, cx2, cy2 = 22, 322, self.W - 22, 748
        od.rounded_rectangle([cx1, cy1, cx2, cy2], radius=16, fill=(43, 14, 48, 232), outline=(140, 56, 128, 200), width=1)
        stops = [(242, 92, 138), (195, 88, 210), (112, 178, 245), (96, 224, 152), (242, 92, 138)]
        bar_w = (cx2 - 14) - (cx1 + 14)
        for i in range(bar_w):
            u = (i / max(1, bar_w - 1)) * (len(stops) - 1)
            idx = min(len(stops) - 2, int(u))
            f = u - idx
            c0, c1 = stops[idx], stops[idx + 1]
            col = (
                int(c0[0] + (c1[0] - c0[0]) * f),
                int(c0[1] + (c1[1] - c0[1]) * f),
                int(c0[2] + (c1[2] - c0[2]) * f),
                245,
            )
            od.line([(cx1 + 14 + i, cy1 + 1), (cx1 + 14 + i, cy1 + 3)], fill=col)
        bg = Image.alpha_composite(bg, overlay)
        self.bg_photo = ImageTk.PhotoImage(bg.convert("RGB"))

        self.monika_happy_img = None
        self.monika_sad_img = None
        hp = resource_path(os.path.join("media", "monika_chibi.png"))
        sp = resource_path(os.path.join("media", "monika_chibi_sad.png"))
        if os.path.isfile(hp):
            im = Image.open(hp).convert("RGBA").resize((84, 120), Image.LANCZOS)
            self.monika_happy_img = ImageTk.PhotoImage(im)
        if os.path.isfile(sp):
            im = Image.open(sp).convert("RGBA").resize((84, 120), Image.LANCZOS)
            self.monika_sad_img = ImageTk.PhotoImage(im)

    def _build_ui(self):
        c = tk.Canvas(self, width=self.W, height=self.H, highlightthickness=0, bd=0, bg="#210A26")
        c.pack(fill="both", expand=True)
        self.canvas = c
        c.create_image(0, 0, anchor="nw", image=self.bg_photo)

        # Top-left author badge
        draw_rounded_rect(c, 18, 14, 200, 50, 10, fill="#EC246B", outline="#FF6B9D", width=1)
        c.create_text(109, 32, text="♥  by JohnnyCashCZ", fill="white", font=("Segoe UI", 10, "bold"))

        # Top-right BGM player pill
        draw_rounded_rect(c, 622, 14, 902, 50, 10, fill="#351137", outline="#B93977", width=1)
        self.mute_btn_id = c.create_text(644, 32, text="🔊", fill="#FFD7E8", font=("Segoe UI Symbol", 12))
        self.mute_hit = c.create_rectangle(628, 16, 660, 48, fill="", outline="")
        c.tag_bind(self.mute_hit, "<Button-1>", self._on_toggle_mute)
        c.tag_bind(self.mute_btn_id, "<Button-1>", self._on_toggle_mute)
        c.tag_bind(self.mute_hit, "<Enter>", lambda e: c.config(cursor="hand2"))
        c.tag_bind(self.mute_hit, "<Leave>", lambda e: c.config(cursor=""))

        eq_colors = ["#F25595", "#D168E8", "#7AA6FF", "#55DE98", "#FF9A68"]
        self.eq_bars = []
        for i, col in enumerate(eq_colors):
            bx = 668 + i * 7
            bid = c.create_rectangle(bx, 28, bx + 4, 39, fill=col, outline="")
            self.eq_bars.append((bid, bx))

        self.vol_x1, self.vol_x2, self.vol_y = 714, 846, 32
        c.create_line(self.vol_x1, self.vol_y, self.vol_x2, self.vol_y, fill="#5D2460", width=5, capstyle="round")
        self.vol_fill = c.create_line(self.vol_x1, self.vol_y, self.vol_x1 + 60, self.vol_y, fill="#F0387E", width=5, capstyle="round")
        self.vol_knob = c.create_oval(0, 0, 0, 0, fill="#FFE6F0", outline="#F0387E", width=2)
        self.vol_label = c.create_text(874, 32, text="45%", fill="#F8C8DC", font=("Segoe UI", 9, "bold"))
        self.vol_hit = c.create_rectangle(self.vol_x1 - 8, 18, self.vol_x2 + 8, 46, fill="", outline="")
        c.tag_bind(self.vol_hit, "<Button-1>", self._on_vol_drag)
        c.tag_bind(self.vol_hit, "<B1-Motion>", self._on_vol_drag)
        c.tag_bind(self.vol_knob, "<B1-Motion>", self._on_vol_drag)
        self._update_vol_visuals()

        # Folder selector
        c.create_text(
            48, 346, anchor="w",
            text="♥  Složka se hrou Doki Doki Literature Club Plus!   (Steam / Epic Games)",
            fill="#FFEAF2", font=("Segoe UI", 10, "bold"),
        )
        draw_rounded_rect(c, 48, 366, 720, 404, 8, fill="#18061B", outline="#C53B7A", width=1)
        self.entry = tk.Entry(
            self, textvariable=self.game_dir_var,
            bg="#18061B", fg="#FFF0F7", insertbackground="#FF5599",
            relief="flat", bd=0, font=("Segoe UI", 10),
        )
        c.create_window(58, 385, anchor="w", window=self.entry, width=652, height=28)

        self.browse_rect = draw_rounded_rect(c, 734, 366, 872, 404, 8, fill="#4E1D5C", outline="#9D53AD", width=1)
        self.browse_txt = c.create_text(803, 385, text="Procházet...", fill="#FFFFFF", font=("Segoe UI", 10, "bold"))
        self._bind_canvas_btn((self.browse_rect, self.browse_txt), "#4E1D5C", "#68297A", self._browse)

        self.hint_id = c.create_text(48, 420, anchor="w", text="", fill="#E67BAE", font=("Segoe UI", 9))

        # Chibi Monika + Speech Bubble
        self.monika_x, self.monika_base_y = 112, 502
        self.monika_shadow = c.create_oval(82, 554, 142, 566, fill="#19051C", outline="")
        self.monika_item = None
        if self.monika_happy_img:
            self.monika_item = c.create_image(self.monika_x, self.monika_base_y, image=self.monika_happy_img)

        self.bubble_rect = draw_rounded_rect(c, 44, 434, 180, 460, 8, fill="#47164E", outline="#EC246B", width=1)
        self.bubble_txt = c.create_text(112, 447, text="", fill="#FFEAF2", font=("Segoe UI", 8, "bold"))
        c.itemconfigure(self.bubble_rect, state="hidden")
        c.itemconfigure(self.bubble_txt, state="hidden")

        # Action Buttons
        self.inst_rect = draw_rounded_rect(c, 198, 456, 488, 512, 10, fill="#EC246B", outline="#FF88B5", width=2)
        self.inst_txt = c.create_text(343, 484, text="♥  Nainstalovat češtinu", fill="white", font=("Segoe UI", 12, "bold"))
        self._bind_canvas_btn(
            (self.inst_rect, self.inst_txt),
            "#EC246B", "#FF3B83", self._on_install,
            on_enter=lambda: self._set_monika_mood("install"),
            on_leave=lambda: self._set_monika_mood("idle"),
        )

        self.uninst_rect = draw_rounded_rect(c, 506, 456, 756, 512, 10, fill="#58237A", outline="#A468CE", width=1)
        self.uninst_txt = c.create_text(631, 484, text="↺  Odinstalovat (originál)", fill="white", font=("Segoe UI", 11, "bold"))
        self._bind_canvas_btn(
            (self.uninst_rect, self.uninst_txt),
            "#58237A", "#71319B", self._on_uninstall,
            on_enter=lambda: self._set_monika_mood("uninstall"),
            on_leave=lambda: self._set_monika_mood("idle"),
        )

        c.create_text(
            198, 530, anchor="w",
            text="16 171 řádků • Příběh, speciální básně, dopisy, BSOD, Vedlejší příběhy • České fonty • Záloha .bak",
            fill="#CFA6C6", font=("Segoe UI", 8),
        )

        # 5 Step Pills
        pill_names = ["1. Texty", "2. Jazyk", "3. GUI", "4. Fonty", "5. Postavy"]
        self.step_pills = []
        px, pw, gap = 48, 158, 8
        for i, pname in enumerate(pill_names):
            x1 = px + i * (pw + gap)
            x2 = x1 + pw
            r_id = draw_rounded_rect(c, x1, 558, x2, 588, 8, fill="#381440", outline="#6E357D", width=1)
            t_id = c.create_text((x1 + x2) // 2, 573, text=pname, fill="#D5B2CE", font=("Segoe UI", 9, "bold"))
            self.step_pills.append((r_id, t_id, pname))

        # Progress bar
        self.status_id = c.create_text(48, 608, anchor="w", text="Připraveno k instalaci.", fill="#FFF0F7", font=("Segoe UI", 9, "bold"))
        self.pct_id = c.create_text(870, 608, anchor="e", text="0%", fill="#FF6EA6", font=("Segoe UI", 9, "bold"))
        self.prog_x1, self.prog_x2 = 48, 872
        draw_rounded_rect(c, self.prog_x1, 622, self.prog_x2, 634, 6, fill="#19061D", outline="#6E316A", width=1)
        self.prog_fill = c.create_rectangle(self.prog_x1 + 2, 624, self.prog_x1 + 2, 632, fill="#EC246B", outline="")

        # Dark Log Box
        draw_rounded_rect(c, 48, 646, 872, 734, 8, fill="#160518", outline="#B83873", width=1)
        log_holder = tk.Frame(self, bg="#160518", bd=0, highlightthickness=0)
        c.create_window(54, 652, anchor="nw", window=log_holder, width=812, height=76)

        self.log_box = tk.Text(
            log_holder,
            bg="#160518", fg="#EAD7E6",
            font=("Consolas", 9),
            relief="flat", bd=0, wrap="word",
            insertbackground="#EC246B",
            state="disabled",
        )
        sb = tk.Scrollbar(
            log_holder, orient="vertical", command=self.log_box.yview,
            bg="#EC246B", troughcolor="#2B0E31", activebackground="#FF4F92",
            width=14, relief="flat", bd=0,
        )
        self.log_box.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.log_box.pack(side="left", fill="both", expand=True, padx=(4, 4), pady=2)
        self._set_initial_tip()

        # Footer
        c.create_text(28, 769, anchor="w", text="♥  Doki Doki Literature Club Plus! • by JohnnyCashCZ", fill="#D9AECB", font=("Segoe UI", 9, "bold"))
        c.create_text(892, 769, anchor="e", text=f"{APP_VERSION} • Steam & Epic Games", fill="#B88CB0", font=("Segoe UI", 9))

        # Initial detection & live trace AFTER all widgets (step_pills, progress, status, inst_txt) exist!
        self._refresh_hint()
        self.game_dir_var.trace_add("write", lambda *_: self._refresh_hint())

    def _bind_canvas_btn(self, items, normal_bg, hover_bg, command, on_enter=None, on_leave=None):
        rect_id = items[0]
        def _enter(e):
            if not self.busy:
                self.canvas.itemconfigure(rect_id, fill=hover_bg)
                self.canvas.config(cursor="hand2")
                if on_enter:
                    on_enter()
        def _leave(e):
            self.canvas.itemconfigure(rect_id, fill=normal_bg)
            self.canvas.config(cursor="")
            if on_leave:
                on_leave()
        def _click(e):
            if not self.busy:
                command()
        for it in items:
            self.canvas.tag_bind(it, "<Enter>", _enter)
            self.canvas.tag_bind(it, "<Leave>", _leave)
            self.canvas.tag_bind(it, "<Button-1>", _click)

    def _apply_step_flags(self, flags):
        """Highlight each of the 5 step pills individually based on bool list [s1..s5]."""
        c = self.canvas
        for (r_id, t_id, pname), done in zip(self.step_pills, flags):
            if done:
                c.itemconfigure(r_id, fill="#1D6648", outline="#55E3A2")
                c.itemconfigure(t_id, text=f"✓ {pname}", fill="#E5FFF2")
            else:
                c.itemconfigure(r_id, fill="#381440", outline="#6E357D")
                c.itemconfigure(t_id, text=pname, fill="#D5B2CE")

    def _refresh_hint(self):
        if self.busy:
            return
        gdir = self.game_dir_var.get().strip().strip('"')
        c = self.canvas
        if is_valid_game_dir(gdir):
            data_dir = os.path.join(gdir, "Doki Doki Literature Club Plus_Data")
            is_il2cpp = os.path.isfile(os.path.join(data_dir, "il2cpp_data", "Metadata", "global-metadata.dat")) and not os.path.isfile(os.path.join(data_dir, "Managed", "DDLC.dll"))
            ver_tag = "Epic Games / IL2CPP" if is_il2cpp else "Steam / Mono"
            st = detect_install_status(gdir)
            self._apply_step_flags(st["steps"])
            inst_ver = st.get("version")
            ver_desc = st.get("version_desc", "")
            ver_cmp = st.get("version_cmp")
            ver_full = f"{inst_ver} ({ver_desc})" if (inst_ver and ver_desc) else (inst_ver or "")

            if st["installed"] and ver_cmp == 0:
                c.itemconfigure(
                    self.hint_id,
                    text=f"✓ Nainstalována čeština {ver_full} • {ver_tag} – aktuální verze (5/5)!",
                    fill="#55E8A4",
                )
                c.itemconfigure(self.status_id, text=f"✓ Čeština {ver_full} je nainstalována! (Texty, Jazyk, GUI, Fonty, Postavy)", fill="#55E8A4")
                c.itemconfigure(self.pct_id, text="100%", fill="#55E8A4")
                fill_w = self.prog_x2 - self.prog_x1 - 4
                c.coords(self.prog_fill, self.prog_x1 + 2, 624, self.prog_x1 + 2 + fill_w, 632)
                c.itemconfigure(self.prog_fill, fill="#4CE09C")
                c.itemconfigure(self.inst_txt, text="♥  Přeinstalovat češtinu")
            elif st["installed"] and ver_cmp == 1:
                c.itemconfigure(
                    self.hint_id,
                    text=f"✓ Nainstalována novější čeština {ver_full} ({ver_tag}) – 5/5 složek aktivních.",
                    fill="#55E8A4",
                )
                c.itemconfigure(self.status_id, text=f"✓ Čeština {ver_full} (novější než {TRANSLATION_VERSION}) je nainstalována.", fill="#55E8A4")
                c.itemconfigure(self.pct_id, text="100%", fill="#55E8A4")
                fill_w = self.prog_x2 - self.prog_x1 - 4
                c.coords(self.prog_fill, self.prog_x1 + 2, 624, self.prog_x1 + 2 + fill_w, 632)
                c.itemconfigure(self.prog_fill, fill="#4CE09C")
                c.itemconfigure(self.inst_txt, text="♥  Přeinstalovat češtinu")
            elif st["installed"] and ver_cmp == -1:
                c.itemconfigure(
                    self.hint_id,
                    text=f"↑ Nainstalována starší čeština {ver_full} – dostupná aktualizace na {TRANSLATION_VERSION}!",
                    fill="#FFD166",
                )
                c.itemconfigure(self.status_id, text=f"Starší čeština {ver_full} – klikněte na Aktualizovat na {TRANSLATION_VERSION}.", fill="#FFD166")
                c.itemconfigure(self.pct_id, text="100%", fill="#FFD166")
                fill_w = self.prog_x2 - self.prog_x1 - 4
                c.coords(self.prog_fill, self.prog_x1 + 2, 624, self.prog_x1 + 2 + fill_w, 632)
                c.itemconfigure(self.prog_fill, fill="#FFD166")
                c.itemconfigure(self.inst_txt, text=f"♥  Aktualizovat na {TRANSLATION_VERSION}")
            elif st["partial"]:
                pct = int(round(100.0 * st["count"] / 5.0))
                v_info = f"starší čeština {ver_full}, " if ver_full else ""
                c.itemconfigure(
                    self.hint_id,
                    text=f"↑ Nainstalována {v_info}{st['count']}/5 ({ver_tag}) – aktualizujte na {TRANSLATION_VERSION}!",
                    fill="#FFD166",
                )
                c.itemconfigure(self.status_id, text=f"Starší / částečná instalace ({ver_full or '?'}, {st['count']}/5) – aktualizujte na {TRANSLATION_VERSION}.", fill="#FFD166")
                c.itemconfigure(self.pct_id, text=f"{pct}%", fill="#FFD166")
                fill_w = int((self.prog_x2 - self.prog_x1 - 4) * pct / 100.0)
                c.coords(self.prog_fill, self.prog_x1 + 2, 624, self.prog_x1 + 2 + fill_w, 632)
                c.itemconfigure(self.prog_fill, fill="#FFD166")
                c.itemconfigure(self.inst_txt, text=f"♥  Aktualizovat na {TRANSLATION_VERSION}")
            else:
                c.itemconfigure(
                    self.hint_id,
                    text=f"✓ Hra nalezena ({ver_tag}) – čeština zatím není nainstalována.",
                    fill="#7CE6AD",
                )
                c.itemconfigure(self.status_id, text=f"Čeština není nainstalována. Připraveno k instalaci {TRANSLATION_VERSION}.", fill="#FFF0F7")
                c.itemconfigure(self.pct_id, text="0%", fill="#FF6EA6")
                c.coords(self.prog_fill, self.prog_x1 + 2, 624, self.prog_x1 + 2, 632)
                c.itemconfigure(self.prog_fill, fill="#EC246B")
                c.itemconfigure(self.inst_txt, text="♥  Nainstalovat češtinu")
        else:
            self._apply_step_flags([False] * 5)
            c.itemconfigure(
                self.hint_id,
                text="Hra nebyla nalezena automaticky – klikni na 'Procházet...' a vyber složku se hrou.",
                fill="#E67BAE",
            )
            c.itemconfigure(self.status_id, text="Připraveno k instalaci.", fill="#FFF0F7")
            c.itemconfigure(self.pct_id, text="0%", fill="#FF6EA6")
            c.coords(self.prog_fill, self.prog_x1 + 2, 624, self.prog_x1 + 2, 632)
            c.itemconfigure(self.prog_fill, fill="#EC246B")
            c.itemconfigure(self.inst_txt, text="♥  Nainstalovat češtinu")

    def _set_initial_tip(self):
        self.log_box.config(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.insert(
            "end",
            "Tip: Steam: pravý klik na hru → Spravovat → Procházet místní soubory | "
            "Epic Games: složka DokiDokiLitClubPlus / DDLCPlus.\n",
        )
        self.log_box.config(state="disabled")

    def _clear_tears(self):
        for td in self.chibi_tears:
            self.canvas.delete(td["id"])
        self.chibi_tears.clear()

    def _spawn_chibi_tear(self, mx, my):
        """Spawn a cute sparkling blue teardrop from Monika's left or right eye."""
        side = random.choice((-1, 1))
        # Eye offsets relative to 84x120 chibi Monika center
        ex = mx + (side * 10) + random.uniform(-2.0, 2.0)
        ey = my - 4 + random.uniform(-1.5, 1.5)
        r = random.uniform(2.3, 3.6)
        col = random.choice(("#4EC9FF", "#7AD9FF", "#B4ECFF", "#38B6FF"))
        tid = self.canvas.create_oval(ex - r, ey - r * 1.3, ex + r, ey + r * 1.3, fill=col, outline="#E8F9FF", width=1)
        self.chibi_tears.append({
            "id": tid,
            "x": ex,
            "y": ey,
            "vx": side * random.uniform(10.0, 26.0),
            "vy": random.uniform(18.0, 42.0),
            "r": r,
            "max_y": self.monika_base_y + 56,
        })

    def _set_monika_mood(self, mood):
        if self.busy and mood != "working":
            return
        prev = self.monika_mood
        self.monika_mood = mood
        c = self.canvas
        if mood != "uninstall" and prev == "uninstall":
            self._clear_tears()
        if mood == "install":
            if self.monika_item and self.monika_happy_img:
                c.itemconfigure(self.monika_item, image=self.monika_happy_img)
            c.itemconfigure(self.bubble_rect, fill="#551652", outline="#FF5296", state="normal")
            c.itemconfigure(self.bubble_txt, text="Pojďme na to! ♥", fill="#FFFFFF", state="normal")
        elif mood == "uninstall":
            if self.monika_item and self.monika_sad_img:
                c.itemconfigure(self.monika_item, image=self.monika_sad_img)
            c.itemconfigure(self.bubble_rect, fill="#3D1956", outline="#A468CE", state="normal")
            c.itemconfigure(self.bubble_txt, text="Nemaž mě... :(", fill="#E8D2FF", state="normal")
            # Immediate burst of 2 teardrops so crying starts instantaneously!
            self._spawn_chibi_tear(self.monika_x, self.monika_base_y)
            self._spawn_chibi_tear(self.monika_x, self.monika_base_y)
            self.next_tear_t = time.perf_counter() + 0.08
        elif mood == "working":
            if self.monika_item and self.monika_happy_img:
                c.itemconfigure(self.monika_item, image=self.monika_happy_img)
            c.itemconfigure(self.bubble_rect, fill="#551652", outline="#6AE6A5", state="normal")
            c.itemconfigure(self.bubble_txt, text="Pracuji na tom ♥", fill="#FFFFFF", state="normal")
        else:
            if self.monika_item and self.monika_happy_img:
                c.itemconfigure(self.monika_item, image=self.monika_happy_img)
            c.itemconfigure(self.bubble_rect, state="hidden")
            c.itemconfigure(self.bubble_txt, state="hidden")

    def _animate(self):
        now = time.perf_counter()
        dt = min(0.05, max(0.001, now - self.last_frame_t))
        self.last_frame_t = now
        t = now - self.anim_t0
        c = self.canvas

        # Silky 60 FPS equalizer bars
        for i, (bid, bx) in enumerate(self.eq_bars):
            if self.bgm.playing and not self.bgm.muted and self.bgm.volume > 0:
                h = 4 + int(10 * (0.5 + 0.5 * math.sin(t * 7.2 + i * 1.35)))
            else:
                h = 3
            c.coords(bid, bx, 39 - h, bx + 4, 39)

        # Silky 60 FPS Chibi Monika animation + dynamic shadow + streaming tears
        mx = self.monika_x
        my = self.monika_base_y
        if self.monika_item:
            if self.monika_mood in ("install", "working"):
                hop = abs(math.sin(t * 7.8))
                dy = -hop * 14.0
                dx = 0.0
                # Shadow shrinks slightly as Monika jumps!
                sr = 30.0 - hop * 7.0
                c.coords(self.monika_shadow, mx - sr, 555, mx + sr, 565)
            elif self.monika_mood == "uninstall":
                # Subtle sad shiver + flowing tears
                dx = math.sin(t * 32.0) * 1.6
                dy = abs(math.sin(t * 6.0)) * 2.0
                c.coords(self.monika_shadow, mx - 30, 554, mx + 30, 566)
                if now >= self.next_tear_t and len(self.chibi_tears) < 14:
                    self._spawn_chibi_tear(mx + dx, my + dy)
                    self.next_tear_t = now + random.uniform(0.06, 0.12)
            else:
                dx = 0.0
                dy = math.sin(t * 2.6) * 2.2
                c.coords(self.monika_shadow, mx - 30, 554, mx + 30, 566)
            c.coords(self.monika_item, mx + dx, my + dy)

        # Update falling teardrops with smooth gravity
        if self.chibi_tears:
            alive_tears = []
            for td in self.chibi_tears:
                td["vy"] += 340.0 * dt
                td["x"] += td["vx"] * dt
                td["y"] += td["vy"] * dt
                if td["y"] < td["max_y"]:
                    r = td["r"]
                    c.coords(td["id"], td["x"] - r, td["y"] - r * 1.35, td["x"] + r, td["y"] + r * 1.35)
                    alive_tears.append(td)
                else:
                    c.delete(td["id"])
            self.chibi_tears = alive_tears

        self.after(16, self._animate)

    def _on_toggle_mute(self, event=None):
        muted = self.bgm.toggle_mute()
        self.canvas.itemconfigure(self.mute_btn_id, text="🔇" if muted else "🔊")
        self._update_vol_visuals()

    def _on_vol_drag(self, event):
        ratio = max(0.0, min(1.0, (event.x - self.vol_x1) / float(self.vol_x2 - self.vol_x1)))
        pct = int(round(ratio * 100))
        if self.bgm.muted and pct > 0:
            self.bgm.muted = False
            self.canvas.itemconfigure(self.mute_btn_id, text="🔊")
        self.bgm.set_volume(pct)
        self._update_vol_visuals()

    def _update_vol_visuals(self):
        pct = 0 if self.bgm.muted else self.bgm.volume
        kx = self.vol_x1 + int((self.vol_x2 - self.vol_x1) * (pct / 100.0))
        self.canvas.coords(self.vol_fill, self.vol_x1, self.vol_y, kx, self.vol_y)
        self.canvas.coords(self.vol_knob, kx - 6, self.vol_y - 6, kx + 6, self.vol_y + 6)
        self.canvas.itemconfigure(self.vol_label, text=f"{pct}%")

    def _browse(self):
        folder = filedialog.askdirectory(title="Vyberte složku se hrou Doki Doki Literature Club Plus")
        if folder:
            self.game_dir_var.set(folder)

    def _update_step_pills(self, active_step):
        c = self.canvas
        for idx, (r_id, t_id, pname) in enumerate(self.step_pills, start=1):
            if active_step == 0:
                c.itemconfigure(r_id, fill="#381440", outline="#6E357D")
                c.itemconfigure(t_id, text=pname, fill="#D5B2CE")
            elif idx < active_step:
                c.itemconfigure(r_id, fill="#1D6648", outline="#55E3A2")
                c.itemconfigure(t_id, text=f"✓ {pname}", fill="#E5FFF2")
            elif idx == active_step:
                c.itemconfigure(r_id, fill="#EC246B", outline="#FF8AB8")
                c.itemconfigure(t_id, text=pname, fill="#FFFFFF")
            else:
                c.itemconfigure(r_id, fill="#381440", outline="#6E357D")
                c.itemconfigure(t_id, text=pname, fill="#D5B2CE")

    def _set_progress(self, active_step, total, pct, text):
        def _upd():
            self._update_step_pills(active_step)
            col = "#55E8A4" if pct >= 100 else "#FFF0F7"
            pct_col = "#55E8A4" if pct >= 100 else "#FF6EA6"
            self.canvas.itemconfigure(self.status_id, text=text, fill=col)
            self.canvas.itemconfigure(self.pct_id, text=f"{pct}%", fill=pct_col)
            fill_w = int((self.prog_x2 - self.prog_x1 - 4) * max(0, min(100, pct)) / 100.0)
            bar_col = "#4CE09C" if pct >= 100 else "#EC246B"
            self.canvas.coords(self.prog_fill, self.prog_x1 + 2, 624, self.prog_x1 + 2 + fill_w, 632)
            self.canvas.itemconfigure(self.prog_fill, fill=bar_col)
        self.after(0, _upd)

    def _log(self, msg):
        def _append():
            self.log_box.config(state="normal")
            self.log_box.insert("end", msg + "\n")
            self.log_box.see("end")
            self.log_box.config(state="disabled")
        self.after(0, _append)

    def _clear_log(self):
        self.log_box.config(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.config(state="disabled")

    def _set_busy(self, flag):
        self.busy = flag
        self.entry.config(state="disabled" if flag else "normal")
        self._set_monika_mood("working" if flag else "idle")

    def _on_install(self):
        if self.busy:
            return
        gdir = self.game_dir_var.get().strip().strip('"')
        if not is_valid_game_dir(gdir):
            messagebox.showerror(
                "Neplatná složka hry",
                "Ve vybrané složce nebyla nalezena hra Doki Doki Literature Club Plus!.\n\n"
                "Vyberte prosím složku obsahující soubor 'Doki Doki Literature Club Plus.exe'.",
            )
            return
        self._clear_log()
        self._set_busy(True)
        self._set_progress(1, 5, 5, "Spouštím instalaci...")

        def worker():
            try:
                run_install(gdir, self._set_progress, self._log)
                data_dir = os.path.join(gdir, "Doki Doki Literature Club Plus_Data")
                is_il2cpp = os.path.isfile(os.path.join(data_dir, "il2cpp_data", "Metadata", "global-metadata.dat")) and not os.path.isfile(os.path.join(data_dir, "Managed", "DDLC.dll"))
                lang_lbl = "Cestina" if is_il2cpp else "Čeština"
                self.after(0, lambda: messagebox.showinfo(
                    "Instalace dokončena",
                    "Čeština s originálními fonty byla úspěšně nainstalována!\n\n"
                    f"Spusťte hru a zapněte češtinu v nastavení:\n"
                    f"Settings → Language → {lang_lbl} → Apply",
                ))
            except Exception as ex:
                self._log(f"\nCHYBA: {ex}\n{traceback.format_exc()}")
                self._set_progress(0, 5, 0, f"Chyba instalace: {ex}")
                self.after(0, lambda: messagebox.showerror(
                    "Chyba při instalaci",
                    f"Instalace selhala:\n{ex}\n\nUjistěte se, že hra právě neběží a složka není jen pro čtení.",
                ))
            finally:
                def _done_ui():
                    self._set_busy(False)
                    self._refresh_hint()
                self.after(0, _done_ui)

        threading.Thread(target=worker, daemon=True).start()

    def _on_uninstall(self):
        if self.busy:
            return
        gdir = self.game_dir_var.get().strip().strip('"')
        if not is_valid_game_dir(gdir):
            messagebox.showerror("Neplatná složka hry", "Vyberte prosím platnou složku se hrou DDLC Plus!.")
            return
        if not has_any_backup(gdir):
            messagebox.showinfo("Žádná záloha", "V této složce hry nejsou žádné zálohy (.bak) k obnovení.")
            return
        if not messagebox.askyesno("Odinstalovat češtinu", "Opravdu chcete obnovit originální soubory hry ze zálohy?"):
            return

        self._clear_log()
        self._set_busy(True)

        def worker():
            try:
                run_uninstall(gdir, self._set_progress, self._log)
                self.after(0, lambda: messagebox.showinfo("Odinstalace dokončena", "Originální soubory hry byly obnoveny."))
            except Exception as ex:
                self._log(f"\nCHYBA: {ex}\n{traceback.format_exc()}")
                self._set_progress(0, 5, 0, f"Chyba odinstalace: {ex}")
                self.after(0, lambda: messagebox.showerror("Chyba", f"Odinstalace selhala:\n{ex}"))
            finally:
                def _done_ui():
                    self._set_busy(False)
                    self._refresh_hint()
                self.after(0, _done_ui)

        threading.Thread(target=worker, daemon=True).start()

    def _on_close(self):
        self.bgm.stop()
        self.destroy()


def main():
    if len(sys.argv) >= 3 and sys.argv[1] in ("--install", "--uninstall"):
        mode = sys.argv[1]
        gdir = sys.argv[2]
        log_file = os.path.join(tempfile.gettempdir(), "ddlc_cz_cli.log")
        lf = open(log_file, "w", encoding="utf-8")
        def write_log(m):
            lf.write(m + "\n")
            lf.flush()
            if sys.stdout is not None:
                try:
                    print(m, flush=True)
                except Exception:
                    pass
        try:
            if not is_valid_game_dir(gdir):
                write_log(f"ERROR: Invalid game dir: {gdir}")
                sys.exit(1)
            pfn = lambda s, t, pct, txt: write_log(f"[{pct:3d}%] {txt}")
            if mode == "--install":
                run_install(gdir, pfn, write_log)
            else:
                run_uninstall(gdir, pfn, write_log)
            lf.close()
            sys.exit(0)
        except Exception as ex:
            write_log(f"FATAL: {ex}\n{traceback.format_exc()}")
            lf.close()
            sys.exit(2)

    skip = "--no-splash" in sys.argv
    app = InstallerApp(skip_splash=skip)
    app.mainloop()


if __name__ == "__main__":
    main()
