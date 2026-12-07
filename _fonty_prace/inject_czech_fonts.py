import os
import math
import shutil
import numpy as np
from scipy.ndimage import distance_transform_edt
from PIL import Image, ImageDraw, ImageFont
from fontTools.ttLib import TTFont
from fontTools.pens.boundsPen import BoundsPen
import UnityPy
from UnityPy.helpers.TypeTreeGenerator import TypeTreeGenerator

GAME_DATA = r"E:\AI agenti\Doki.Doki.Literature.Club.Plus.Build.10766092\Doki Doki Literature Club Plus_Data"
REPO_DIR = r"E:\AI agenti\DDLC preklad"
CZ_DIR = r"E:\AI agenti\DDLC preklad\_fonty_prace\czech_fonts"
ORIG_GUI = r"E:\AI agenti\DDLC preklad\_fonty_prace\original_gui"
PREVIEW_DIR = r"E:\AI agenti\DDLC preklad\_fonty_prace\previews"
os.makedirs(PREVIEW_DIR, exist_ok=True)

CZECH_CHARS = "ÁáČčĎďÉéĚěÍíŇňÓóŘřŠšŤťÚúŮůÝýŽž"
EXTRA_CHARS = ""  # keep lean so atlases stay compact

# Map TMP_FontAsset name -> (font_path, force_replace_chars)
TMP_FONT_MAP = {
    "RifficFree-Bold SDF":         (os.path.join(CZ_DIR, "RifficFree-Bold.ttf"), ""),
    "Halogen SDF":                 (os.path.join(CZ_DIR, "Halogen.ttf"), ""),
    "Halogen-LanguageSelector":    (os.path.join(CZ_DIR, "Halogen.ttf"), ""),
    "Halogen_Poem SDF":            (os.path.join(CZ_DIR, "Halogen_PoemScreen.ttf"), ""),
    "s1 SDF":                      (os.path.join(CZ_DIR, "s1.ttf"), ""),
    "n1 SDF":                      (os.path.join(CZ_DIR, "n1.ttf"), ""),
    "m1 SDF":                      (os.path.join(CZ_DIR, "m1.ttf"), ""),
    "y1 SDF":                      (os.path.join(CZ_DIR, "y1.ttf"), ""),
    "y2 SDF":                      (os.path.join(CZ_DIR, "y2.ttf"), ""),
    "y3 SDF":                      (os.path.join(CZ_DIR, "y3.ttf"), ""),
    "HKGrotesk-Bold SDF":          (os.path.join(ORIG_GUI, "HKGrotesk-Bold.otf"), ""),
    "HKGrotesk-SemiBold SDF":      (os.path.join(ORIG_GUI, "HKGrotesk-SemiBold.otf"), ""),
    "HKGrotesk-Black SDF":         (os.path.join(ORIG_GUI, "HKGrotesk-Black.otf"), ""),
    "VerilySerifMono SDF":         (os.path.join(CZ_DIR, "VerilySerifMonoUnity.ttf"), ""),
    "F25_Bank_Printer SDF":        (os.path.join(CZ_DIR, "F25_Bank_Printer.ttf"), "ý"),
    "atwriter SDF":                (os.path.join(CZ_DIR, "atwriter.ttf"), ""),
    "Vera SDF":                    (os.path.join(CZ_DIR, "Vera.ttf"), ""),
    "Perfect DOS VGA 437 Win SDF": (os.path.join(CZ_DIR, "Perfect DOS VGA 437 Win.ttf"), ""),
}

# Embedded Unity Font objects whose m_FontData should also be upgraded to Czech TTF
EMBEDDED_FONT_MAP = {
    "RifficFree-Bold":         os.path.join(CZ_DIR, "RifficFree-Bold.ttf"),
    "RifficFree-Bold-Unity":   os.path.join(CZ_DIR, "RifficFree-Bold-Unity.ttf"),
    "Halogen":                 os.path.join(CZ_DIR, "Halogen.ttf"),
    "Halogen_PoemScreen":      os.path.join(CZ_DIR, "Halogen_PoemScreen.ttf"),
    "s1":                      os.path.join(CZ_DIR, "s1.ttf"),
    "n1":                      os.path.join(CZ_DIR, "n1.ttf"),
    "m1":                      os.path.join(CZ_DIR, "m1.ttf"),
    "y1":                      os.path.join(CZ_DIR, "y1.ttf"),
    "y2":                      os.path.join(CZ_DIR, "y2.ttf"),
    "y3":                      os.path.join(CZ_DIR, "y3.ttf"),
    "VerilySerifMonoUnity":    os.path.join(CZ_DIR, "VerilySerifMonoUnity.ttf"),
    "F25_Bank_Printer":        os.path.join(CZ_DIR, "F25_Bank_Printer.ttf"),
    "atwriter":                os.path.join(CZ_DIR, "atwriter.ttf"),
    "Vera":                    os.path.join(CZ_DIR, "Vera.ttf"),
    "Perfect DOS VGA 437 Win": os.path.join(CZ_DIR, "Perfect DOS VGA 437 Win.ttf"),
}


def backup_once(path):
    bak = path + ".orig.bak"
    if not os.path.exists(bak):
        shutil.copy2(path, bak)
        print(f"  [BACKUP] Created {os.path.basename(bak)}")
    return bak


def render_glyph_sdf(tt, pil_font_hr, ch, pt, pad, ss=4):
    """
    Render a single glyph as an Alpha8 SDF patch matching Unity TextMeshPro SDFAA.
    Returns (sdf_bottomup_uint8, rect_w, rect_h, metrics_dict) or None.
    """
    cmap = tt.getBestCmap()
    gn = cmap.get(ord(ch))
    if not gn:
        return None

    upm = tt["head"].unitsPerEm
    scale = pt / float(upm)
    gs = tt.getGlyphSet()
    bp = BoundsPen(gs)
    gs[gn].draw(bp)
    if not bp.bounds:
        return None
    xMin, yMin, xMax, yMax = bp.bounds
    adv_u = tt["hmtx"][gn][0]

    m_width = (xMax - xMin) * scale
    m_height = (yMax - yMin) * scale
    m_bx = xMin * scale
    m_by = yMax * scale
    m_adv = adv_u * scale

    rect_w = max(1, int(math.ceil(m_width)))
    rect_h = max(1, int(math.ceil(m_height)))

    # Rasterize at supersampled resolution (pt * ss) on a generous canvas
    # Use getbbox to locate exact ink bounds, then center into (rect_w*ss, rect_h*ss)
    bbox = pil_font_hr.getbbox(ch)
    if not bbox:
        return None
    bx0, by0, bx1, by1 = bbox
    ink_w = bx1 - bx0
    ink_h = by1 - by0

    pad_hr = (pad + 2) * ss
    # Target HR inner box matching exact (rect_w * ss, rect_h * ss)
    inner_w_hr = rect_w * ss
    inner_h_hr = rect_h * ss
    # Canvas includes extra padding on all sides so EDT doesn't hit image edges
    canvas_w = max(inner_w_hr, ink_w) + 2 * pad_hr
    canvas_h = max(inner_h_hr, ink_h) + 2 * pad_hr

    img = Image.new("L", (canvas_w, canvas_h), 0)
    draw = ImageDraw.Draw(img)
    # Place ink centered inside the canvas
    ox = (canvas_w - ink_w) // 2 - bx0
    oy = (canvas_h - ink_h) // 2 - by0
    draw.text((ox, oy), ch, fill=255, font=pil_font_hr)

    arr = np.array(img, dtype=np.uint8)
    inside = arr >= 128
    ys, xs = np.where(inside)
    if len(ys) == 0:
        return None

    # Exact Euclidean Distance Transform (inside positive, outside negative)
    dist_in = distance_transform_edt(inside)
    dist_out = distance_transform_edt(~inside)
    # Shift by 0.5 subpixel so edge sits smoothly between inside & outside
    sdf_hr = (dist_in - dist_out) / float(ss)

    # Crop exact (rect_h + 2*pad) * ss by (rect_w + 2*pad) * ss centered on ACTUAL ink bounds!
    out_w = rect_w + 2 * pad
    out_h = rect_h + 2 * pad
    crop_w_hr = out_w * ss
    crop_h_hr = out_h * ss

    cx = (int(xs.min()) + int(xs.max()) + 1) // 2
    cy = (int(ys.min()) + int(ys.max()) + 1) // 2
    x_start = cx - crop_w_hr // 2
    y_start = cy - crop_h_hr // 2

    # Ensure bounds inside canvas
    if x_start < 0 or y_start < 0 or x_start + crop_w_hr > canvas_w or y_start + crop_h_hr > canvas_h:
        # Pad sdf_hr with -pad*2 if ink slightly exceeded rect
        extra = max(0, -x_start, -y_start, (x_start + crop_w_hr) - canvas_w, (y_start + crop_h_hr) - canvas_h) + 4
        sdf_hr = np.pad(sdf_hr, extra, mode="constant", constant_values=-(pad + 4.0))
        x_start += extra
        y_start += extra

    crop_hr = sdf_hr[y_start:y_start + crop_h_hr, x_start:x_start + crop_w_hr]
    # Exact box downsample (ss x ss average)
    sdf_lr = crop_hr.reshape(out_h, ss, out_w, ss).mean(axis=(1, 3))

    # Map to Unity Alpha8 SDF: GradientScale = pad + 1.0
    grad_scale = float(pad + 1)
    alpha_td = np.clip(np.round(127.5 + 127.5 * sdf_lr / grad_scale), 0, 255).astype(np.uint8)
    # Flip vertically for Unity bottom-up Texture2D layout!
    alpha_bu = alpha_td[::-1, :]

    metrics = {
        "m_Width": float(m_width),
        "m_Height": float(m_height),
        "m_HorizontalBearingX": float(m_bx),
        "m_HorizontalBearingY": float(m_by),
        "m_HorizontalAdvance": float(m_adv),
    }
    return alpha_bu, rect_w, rect_h, metrics


def try_pack_in_rects(free_rects, items, pad):
    """
    Try shelf-packing items [(ch, alpha_bu, rw, rh, metrics), ...] into free_rects
    (list of dicts with m_X, m_Y, m_Width, m_Height) without overlapping.
    Each item needs (rw + 2*pad + 1, rh + 2*pad + 1) total space.
    Returns (placements, remaining_free_rects) or (None, None) if doesn't fit.
    """
    # Sort rects bottom-to-top, left-to-right so shelf packing fills rows cleanly
    rects = [dict(r) for r in free_rects if r["m_Width"] > 2 * pad + 4 and r["m_Height"] > 2 * pad + 4]

    # Sort items tallest first for tight, clean shelves
    sorted_items = sorted(items, key=lambda it: -(it[3] + 2 * pad))
    placements = []

    for item in sorted_items:
        ch, alpha_bu, rw, rh, metrics = item
        need_w = rw + 2 * pad + 2
        need_h = rh + 2 * pad + 2
        rects.sort(key=lambda r: (r["m_Y"], r["m_X"]))
        placed = False
        for i, r in enumerate(rects):
            if r["m_Width"] >= need_w and r["m_Height"] >= need_h:
                px = r["m_X"] + pad + 1
                py = r["m_Y"] + pad + 1
                placements.append((ch, alpha_bu, px, py, rw, rh, metrics))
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


def patch_unity_env(env, label, debug_save_names=()):
    """Patch all matching Font and TMP_FontAsset objects in a loaded UnityPy env."""
    objs = {o.path_id: o for o in env.objects}
    patched_fonts = 0
    patched_tmps = 0
    resized_textures = {}  # tex_path_id -> (new_w, new_h)

    # 1. Update embedded Font binaries (m_FontData)
    for o in env.objects:
        if o.type.name == "Font":
            data = o.read()
            if data.m_Name in EMBEDDED_FONT_MAP:
                fpath = EMBEDDED_FONT_MAP[data.m_Name]
                with open(fpath, "rb") as f:
                    new_bytes = f.read()
                t = o.read_typetree()
                t["m_FontData"] = list(new_bytes) if isinstance(t.get("m_FontData"), list) else new_bytes
                o.save_typetree(t)
                patched_fonts += 1
                print(f"  [{label}] Updated embedded Font: {data.m_Name} ({len(new_bytes)} B)")

    # 2. Update TMP_FontAsset MonoBehaviours + their Alpha8 Atlas Texture2Ds
    for o in env.objects:
        if o.type.name != "MonoBehaviour":
            continue
        try:
            t = o.read_typetree()
        except Exception:
            continue
        if "m_AtlasPopulationMode" not in t:
            continue
        name = t.get("m_Name", "")
        if name not in TMP_FONT_MAP:
            continue

        font_path, force_chars = TMP_FONT_MAP[name]
        chars = t.get("m_CharacterTable", [])
        glyphs = t.get("m_GlyphTable", [])
        existing_cps = {c["m_Unicode"] for c in chars}
        force_set = {ord(ch) for ch in force_chars}

        needed = [ch for ch in (CZECH_CHARS + EXTRA_CHARS) if (ord(ch) not in existing_cps or ord(ch) in force_set)]
        if not needed:
            print(f"  [{label}] {name}: already has all 30 CZ chars, skipping")
            continue

        pt = int(t["m_FaceInfo"]["m_PointSize"])
        pad = int(t["m_AtlasPadding"])
        atlas_w = int(t["m_AtlasWidth"])
        atlas_h = int(t["m_AtlasHeight"])
        tex_pid = t["m_AtlasTextures"][0]["m_PathID"]
        tex_obj = objs[tex_pid]

        # Read existing Alpha8 atlas (bottom-up uint8 array)
        tex_img = tex_obj.read().image
        old_arr_bu = np.array(tex_img.getchannel("A"), dtype=np.uint8)[::-1, :]
        assert old_arr_bu.shape == (atlas_h, atlas_w), f"Atlas shape mismatch {old_arr_bu.shape} vs {(atlas_h, atlas_w)}"

        # Render all needed Czech glyphs at 4x supersampling
        tt = TTFont(font_path)
        ss = 4
        pil_hr = ImageFont.truetype(font_path, pt * ss)
        rendered = []
        for ch in needed:
            res = render_glyph_sdf(tt, pil_hr, ch, pt, pad, ss=ss)
            if res:
                rendered.append((ch, *res))
            else:
                print(f"    WARN: failed to render {ch!r} in {name}")
        tt.close()

        # Always expand height (old_H -> old_H * 2) so y=0..old_H-1 stays 100% bit-for-bit untouched
        # and new Czech glyphs pack in a guaranteed non-overlapping empty band (Unity's m_FreeGlyphRects
        # uses overlapping MaxRects!).
        new_w = atlas_w
        new_h = atlas_h * 2
        extra_rect = [{"m_X": 0, "m_Y": atlas_h, "m_Width": atlas_w, "m_Height": atlas_h}]
        placements, new_free_top = try_pack_in_rects(extra_rect, rendered, pad)
        if placements is None:
            new_h = atlas_h * 4
            extra_rect = [{"m_X": 0, "m_Y": atlas_h, "m_Width": atlas_w, "m_Height": atlas_h * 3}]
            placements, new_free_top = try_pack_in_rects(extra_rect, rendered, pad)
        assert placements is not None, f"Failed to pack {name} even at {new_w}x{new_h}"
        new_arr_bu = np.zeros((new_h, new_w), dtype=np.uint8)
        new_arr_bu[:atlas_h, :atlas_w] = old_arr_bu
        # Keep only guaranteed non-overlapping free rects in the new upper band
        new_free = new_free_top
        resized_textures[tex_pid] = (new_w, new_h)
        resized_str = f"expanded {atlas_w}x{atlas_h} -> {new_w}x{new_h}"

        # Blit each new Czech SDF glyph into new_arr_bu & update tables
        max_idx = max((g["m_Index"] for g in glyphs), default=0)
        char_by_cp = {c["m_Unicode"]: c for c in chars}
        used_rects = t.get("m_UsedGlyphRects", [])

        for ch, alpha_bu, px, py, rw, rh, metrics in placements:
            # Blit (rh + 2*pad, rw + 2*pad) at [py - pad : py + rh + pad, px - pad : px + rw + pad]
            y0, y1 = py - pad, py + rh + pad
            x0, x1 = px - pad, px + rw + pad
            new_arr_bu[y0:y1, x0:x1] = np.maximum(new_arr_bu[y0:y1, x0:x1], alpha_bu)

            max_idx += 1
            new_glyph = {
                "m_Index": max_idx,
                "m_Metrics": metrics,
                "m_GlyphRect": {"m_X": int(px), "m_Y": int(py), "m_Width": int(rw), "m_Height": int(rh)},
                "m_Scale": 1.0,
                "m_AtlasIndex": 0,
            }
            glyphs.append(new_glyph)
            used_rects.append({"m_X": int(px), "m_Y": int(py), "m_Width": int(rw), "m_Height": int(rh)})

            cp = ord(ch)
            if cp in char_by_cp:
                char_by_cp[cp]["m_GlyphIndex"] = max_idx
            else:
                chars.append({
                    "m_ElementType": 1,
                    "m_Unicode": cp,
                    "m_GlyphIndex": max_idx,
                    "m_Scale": 1.0,
                })

        # Save Texture2D inline as Alpha8
        tex_tree = tex_obj.read_typetree()
        raw_bytes = new_arr_bu.tobytes()
        tex_tree["m_Width"] = new_w
        tex_tree["m_Height"] = new_h
        tex_tree["m_CompleteImageSize"] = len(raw_bytes)
        tex_tree["m_TextureFormat"] = 1  # Alpha8
        tex_tree["m_MipCount"] = 1
        tex_tree["m_IsReadable"] = 1
        tex_tree["image data"] = raw_bytes
        tex_tree["m_StreamData"] = {"offset": 0, "size": 0, "path": ""}
        tex_obj.save_typetree(tex_tree)

        # Save TMP_FontAsset MonoBehaviour
        t["m_AtlasWidth"] = new_w
        t["m_AtlasHeight"] = new_h
        t["m_GlyphTable"] = glyphs
        t["m_CharacterTable"] = chars
        t["m_UsedGlyphRects"] = used_rects
        t["m_FreeGlyphRects"] = new_free
        o.save_typetree(t)
        patched_tmps += 1
        print(f"  [{label}] Patched TMP {name:30s}: +{len(placements):2d} CZ glyphs ({resized_str})")

        if name in debug_save_names:
            dbg_png = os.path.join(PREVIEW_DIR, f"atlas_{name.replace(' ', '_')}.png")
            Image.fromarray(new_arr_bu[::-1, :], mode="L").save(dbg_png)
            print(f"    Saved debug atlas PNG: {dbg_png}")

    # 3. Update _TextureWidth / _TextureHeight on ALL Materials referencing resized Texture2Ds
    if resized_textures:
        mat_updates = 0
        for o in env.objects:
            if o.type.name != "Material":
                continue
            mt = o.read_typetree()
            texs = dict(mt["m_SavedProperties"]["m_TexEnvs"])
            main_tex = texs.get("_MainTex", {}).get("m_Texture", {})
            if main_tex.get("m_FileID") == 0 and main_tex.get("m_PathID") in resized_textures:
                nw, nh = resized_textures[main_tex["m_PathID"]]
                floats = mt["m_SavedProperties"]["m_Floats"]
                new_floats = []
                for k, v in floats:
                    if k == "_TextureWidth":
                        new_floats.append((k, float(nw)))
                    elif k == "_TextureHeight":
                        new_floats.append((k, float(nh)))
                    else:
                        new_floats.append((k, v))
                mt["m_SavedProperties"]["m_Floats"] = new_floats
                o.save_typetree(mt)
                mat_updates += 1
                print(f"  [{label}] Updated Material {mt['m_Name']} -> {nw}x{nh}")

    return patched_fonts, patched_tmps, resized_textures


def patch_cy_language_label(cy_path, old_str, new_str, gen):
    """Replace exact string in persistent array inside a .cy language bundle."""
    with open(cy_path, "rb") as f:
        raw = bytes(b ^ 0x28 for b in f.read())
    env = UnityPy.load(raw)
    env.typetree_generator = gen
    changed = False
    for o in env.objects:
        if o.type.name == "MonoBehaviour":
            try:
                t = o.read_typetree()
            except Exception:
                continue
            # Traverse dict/list for exact old_str
            def walk(node):
                nonlocal changed
                if isinstance(node, list):
                    for i, v in enumerate(node):
                        if v == old_str:
                            node[i] = new_str
                            changed = True
                        else:
                            walk(v)
                elif isinstance(node, dict):
                    for k, v in node.items():
                        if v == old_str:
                            node[k] = new_str
                            changed = True
                        else:
                            walk(v)
            walk(t)
            if changed:
                o.save_typetree(t)
    if changed:
        out_raw = env.file.save()
        enc = bytes(b ^ 0x28 for b in out_raw)
        with open(cy_path, "wb") as f:
            f.write(enc)
        print(f"  [LANG] Renamed {old_str!r} -> {new_str!r} in {os.path.basename(cy_path)}")
    else:
        print(f"  [LANG] {old_str!r} not found (maybe already renamed) in {os.path.basename(cy_path)}")


def main():
    gen = TypeTreeGenerator("2019.4.20f1")
    gen.load_local_dll_folder(os.path.join(GAME_DATA, "Managed"))

    # 1. Patch resources.assets (s1 SDF)
    print("\n=== 1. Patching resources.assets ===")
    res_path = os.path.join(GAME_DATA, "resources.assets")
    res_bak = backup_once(res_path)
    env_res = UnityPy.load(res_bak)
    env_res.typetree_generator = gen
    patch_unity_env(env_res, "resources", debug_save_names=("s1 SDF",))
    with open(res_path, "wb") as f:
        f.write(env_res.file.save())
    print("  Saved resources.assets!")

    # 2. Patch sharedassets1.assets
    print("\n=== 2. Patching sharedassets1.assets ===")
    sa1_path = os.path.join(GAME_DATA, "sharedassets1.assets")
    sa1_bak = backup_once(sa1_path)
    env_sa1 = UnityPy.load(sa1_bak)
    env_sa1.typetree_generator = gen
    _, _, sa1_resized = patch_unity_env(env_sa1, "sharedassets1", debug_save_names=("n1 SDF", "RifficFree-Bold SDF", "m1 SDF"))
    with open(sa1_path, "wb") as f:
        f.write(env_sa1.file.save())
    print("  Saved sharedassets1.assets!")

    # 2b. Update Materials in sharedassets2.assets that reference resized sharedassets1 atlases (FileID=6)
    print("\n=== 2b. Updating cross-file Materials in sharedassets2.assets ===")
    sa2_path = os.path.join(GAME_DATA, "sharedassets2.assets")
    sa2_bak = backup_once(sa2_path)
    env_sa2 = UnityPy.load(sa2_bak)
    env_sa2.typetree_generator = gen
    sa2_updates = 0
    for o in env_sa2.objects:
        if o.type.name != "Material":
            continue
        mt = o.read_typetree()
        texs = dict(mt["m_SavedProperties"]["m_TexEnvs"])
        main_tex = texs.get("_MainTex", {}).get("m_Texture", {})
        if main_tex.get("m_FileID") == 6 and main_tex.get("m_PathID") in sa1_resized:
            nw, nh = sa1_resized[main_tex["m_PathID"]]
            floats = mt["m_SavedProperties"]["m_Floats"]
            new_floats = []
            for k, v in floats:
                if k == "_TextureWidth":
                    new_floats.append((k, float(nw)))
                elif k == "_TextureHeight":
                    new_floats.append((k, float(nh)))
                else:
                    new_floats.append((k, v))
            mt["m_SavedProperties"]["m_Floats"] = new_floats
            o.save_typetree(mt)
            sa2_updates += 1
            print(f"  [sharedassets2] Updated Material {mt['m_Name']} -> {nw}x{nh}")
    if sa2_updates:
        with open(sa2_path, "wb") as f:
            f.write(env_sa2.file.save())
        print("  Saved sharedassets2.assets!")

    # 3. Patch gui.cy (XOR 0x28 AssetBundle)
    print("\n=== 3. Patching gui.cy ===")
    gui_path = os.path.join(GAME_DATA, r"StreamingAssets\AssetBundles\Windows\gui.cy")
    gui_bak = backup_once(gui_path)
    with open(gui_bak, "rb") as f:
        gui_raw = bytes(b ^ 0x28 for b in f.read())
    env_gui = UnityPy.load(gui_raw)
    env_gui.typetree_generator = gen
    patch_unity_env(env_gui, "gui.cy")
    # Save with LZ4 compression (standard UnityFS) and XOR 0x28
    gui_out = env_gui.file.save(packer="lz4")
    with open(gui_path, "wb") as f:
        f.write(bytes(b ^ 0x28 for b in gui_out))
    print(f"  Saved gui.cy! ({len(gui_out)} bytes)")

    # 4. Install Czech langde-de.cy and rename German/Deutsch -> Čeština
    print("\n=== 4. Installing Czech translation & language label ===")
    de_dst = os.path.join(GAME_DATA, r"StreamingAssets\AssetBundles\Windows\langde-de.cy")
    en_dst = os.path.join(GAME_DATA, r"StreamingAssets\AssetBundles\Windows\langen-us.cy")
    backup_once(de_dst)
    en_bak = backup_once(en_dst)
    shutil.copy2(os.path.join(REPO_DIR, "langde-de.cy"), de_dst)
    print("  Copied repo langde-de.cy -> game StreamingAssets")
    # Copy clean en_bak to en_dst first, then rename German -> Čeština
    shutil.copy2(en_bak, en_dst)
    patch_cy_language_label(en_dst, "German", "Čeština", gen)
    patch_cy_language_label(de_dst, "Deutsch", "Čeština", gen)
    patch_cy_language_label(de_dst, "Němčina", "Čeština", gen)

    print("\nALL DONE! Ready to launch DDLC+ and select Settings -> Language -> Čeština!")


if __name__ == "__main__":
    main()
