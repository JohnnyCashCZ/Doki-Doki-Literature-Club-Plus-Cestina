import os
import shutil
import numpy as np
from PIL import Image, ImageFont
from fontTools.ttLib import TTFont
import UnityPy
from UnityPy.helpers.TypeTreeGenerator import TypeTreeGenerator

from inject_czech_fonts import (
    GAME_DATA,
    CZ_DIR,
    PREVIEW_DIR,
    CZECH_CHARS,
    backup_once,
    render_glyph_sdf,
    try_pack_in_rects,
)


def patch_ddlc_dll_language():
    print("\n=== 1. Patching Managed\\DDLC.dll ('Deutsch' -> 'Čeština') ===")
    dll_path = os.path.join(GAME_DATA, r"Managed\DDLC.dll")
    dll_bak = backup_once(dll_path)

    with open(dll_bak, "rb") as f:
        data = bytearray(f.read())

    old_seq = b"\x0f" + "Deutsch".encode("utf-16-le") + b"\x00"
    new_seq = b"\x0f" + "Čeština".encode("utf-16-le") + b"\x01"
    assert len(old_seq) == len(new_seq) == 16

    count = data.count(old_seq)
    assert count == 1, f"Expected 1 occurrence of Deutsch in DDLC.dll, found {count}"
    idx = data.index(old_seq)
    data[idx:idx + len(old_seq)] = new_seq

    with open(dll_path, "wb") as f:
        f.write(data)
    print(f"  Patched DDLC.dll @ {idx}: 'Deutsch' -> 'Čeština' (exact 16-byte in-place replacement)")

    # Restore langen-us.cy to pure original English so English remains untouched
    en_path = os.path.join(GAME_DATA, r"StreamingAssets\AssetBundles\Windows\langen-us.cy")
    en_bak = en_path + ".orig.bak"
    if os.path.exists(en_bak):
        shutil.copy2(en_bak, en_path)
        print("  Restored langen-us.cy to pure original English")


def patch_ammy_latin_in_sharedassets2():
    print("\n=== 2. Rebuilding Ammy_Latin (Natsuki) in sharedassets2.assets with Czech n1.ttf ===")
    gen = TypeTreeGenerator("2019.4.20f1")
    gen.load_local_dll_folder(os.path.join(GAME_DATA, "Managed"))

    # Read n1 SDF's authentic m_FaceInfo from sharedassets1.assets.orig.bak
    env1 = UnityPy.load(os.path.join(GAME_DATA, "sharedassets1.assets.orig.bak"))
    env1.typetree_generator = gen
    n1_face = next(o.read_typetree()["m_FaceInfo"] for o in env1.objects if o.path_id == 1605)

    # Load sharedassets2.assets (preserving our earlier DropShadow / PoemHighlight material updates!)
    # Better: load from .orig.bak and apply BOTH Ammy_Latin rebuild AND the 2 cross-file material updates!
    sa2_path = os.path.join(GAME_DATA, "sharedassets2.assets")
    sa2_bak = backup_once(sa2_path)
    env2 = UnityPy.load(sa2_bak)
    env2.typetree_generator = gen
    objs2 = {o.path_id: o for o in env2.objects}

    ammy_obj = objs2[1811]
    t = ammy_obj.read_typetree()
    tex_pid = t["m_AtlasTextures"][0]["m_PathID"]
    mat_pid = t["material"]["m_PathID"]
    tex_obj = objs2[tex_pid]
    mat_obj = objs2[mat_pid]

    n1_path = os.path.join(CZ_DIR, "n1.ttf")
    tt = TTFont(n1_path)
    cmap = tt.getBestCmap()
    upm = tt["head"].unitsPerEm
    pt = int(n1_face["m_PointSize"])  # 73
    pad = int(t["m_AtlasPadding"])    # 9 (matches Material._GradientScale = 10.0)
    scale = pt / float(upm)
    ss = 4
    pil_hr = ImageFont.truetype(n1_path, pt * ss)

    # Build complete character set: ASCII + original Ammy_Latin unicode set + all 30 Czech + common punct
    orig_cps = {c["m_Unicode"] for c in t["m_CharacterTable"]}
    target_cps = set(range(0x20, 0x7F))
    target_cps.update(orig_cps)
    target_cps.update(ord(c) for c in CZECH_CHARS)
    target_cps.update(ord(c) for c in "\u00A0\u2013\u2014\u2018\u2019\u201C\u201D\u201E\u2026\u25A1")

    rendered = []
    whitespace_entries = []  # (cp, adv)

    for cp in sorted(target_cps):
        gn = cmap.get(cp)
        if not gn:
            continue
        g = tt["glyf"][gn]
        adv = tt["hmtx"][gn][0] * scale
        if g.numberOfContours == 0:
            if cp in (0x20, 0xA0):
                whitespace_entries.append((cp, adv))
            continue
        res = render_glyph_sdf(tt, pil_hr, chr(cp), pt, pad, ss=ss)
        if res:
            rendered.append((chr(cp), *res))
    tt.close()

    # Pack cleanly into 1024x1024 (or 1024x2048 if needed)
    atlas_w, atlas_h = 1024, 1024
    placements, free_rects = try_pack_in_rects(
        [{"m_X": 0, "m_Y": 0, "m_Width": atlas_w, "m_Height": atlas_h}],
        rendered,
        pad,
    )
    if placements is None:
        atlas_h = 2048
        placements, free_rects = try_pack_in_rects(
            [{"m_X": 0, "m_Y": 0, "m_Width": atlas_w, "m_Height": atlas_h}],
            rendered,
            pad,
        )
    assert placements is not None, "Failed to pack Ammy_Latin"

    arr_bu = np.zeros((atlas_h, atlas_w), dtype=np.uint8)
    glyph_table = []
    char_table = []
    used_rects = []
    idx = 0

    # Add whitespace entries first
    for cp, adv in whitespace_entries:
        idx += 1
        glyph_table.append({
            "m_Index": idx,
            "m_Metrics": {
                "m_Width": 0.0,
                "m_Height": 0.0,
                "m_HorizontalBearingX": 0.0,
                "m_HorizontalBearingY": 0.0,
                "m_HorizontalAdvance": float(adv),
            },
            "m_GlyphRect": {"m_X": 0, "m_Y": 0, "m_Width": 0, "m_Height": 0},
            "m_Scale": 1.0,
            "m_AtlasIndex": 0,
        })
        char_table.append({
            "m_ElementType": 1,
            "m_Unicode": cp,
            "m_GlyphIndex": idx,
            "m_Scale": 1.0,
        })

    # Blit all visible glyphs
    for ch, alpha_bu, px, py, rw, rh, metrics in placements:
        arr_bu[py - pad:py + rh + pad, px - pad:px + rw + pad] = np.maximum(
            arr_bu[py - pad:py + rh + pad, px - pad:px + rw + pad],
            alpha_bu,
        )
        idx += 1
        glyph_table.append({
            "m_Index": idx,
            "m_Metrics": metrics,
            "m_GlyphRect": {"m_X": int(px), "m_Y": int(py), "m_Width": int(rw), "m_Height": int(rh)},
            "m_Scale": 1.0,
            "m_AtlasIndex": 0,
        })
        used_rects.append({"m_X": int(px), "m_Y": int(py), "m_Width": int(rw), "m_Height": int(rh)})
        char_table.append({
            "m_ElementType": 1,
            "m_Unicode": ord(ch),
            "m_GlyphIndex": idx,
            "m_Scale": 1.0,
        })

    # Update Texture2D
    tex_tree = tex_obj.read_typetree()
    raw_bytes = arr_bu.tobytes()
    tex_tree["m_Width"] = atlas_w
    tex_tree["m_Height"] = atlas_h
    tex_tree["m_CompleteImageSize"] = len(raw_bytes)
    tex_tree["m_TextureFormat"] = 1  # Alpha8
    tex_tree["m_MipCount"] = 1
    tex_tree["m_IsReadable"] = 1
    tex_tree["image data"] = raw_bytes
    tex_tree["m_StreamData"] = {"offset": 0, "size": 0, "path": ""}
    tex_obj.save_typetree(tex_tree)

    # Update Ammy_Latin TMP_FontAsset (keep name 'Ammy_Latin' and use authentic n1 FaceInfo!)
    t["m_FaceInfo"] = n1_face
    t["m_AtlasWidth"] = atlas_w
    t["m_AtlasHeight"] = atlas_h
    t["m_GlyphTable"] = glyph_table
    t["m_CharacterTable"] = char_table
    t["m_UsedGlyphRects"] = used_rects
    t["m_FreeGlyphRects"] = free_rects
    ammy_obj.save_typetree(t)

    # Update Ammy_Latin Material + the 2 sharedassets1 cross-file Materials in sharedassets2.assets!
    def update_mat(mobj, nw, nh):
        mt = mobj.read_typetree()
        mt["m_SavedProperties"]["m_Floats"] = [
            (k, float(nw) if k == "_TextureWidth" else (float(nh) if k == "_TextureHeight" else v))
            for k, v in mt["m_SavedProperties"]["m_Floats"]
        ]
        mobj.save_typetree(mt)
        print(f"  [sharedassets2] Updated Material {mt['m_Name']} -> {nw}x{nh}")

    update_mat(mat_obj, atlas_w, atlas_h)
    update_mat(objs2[6], 1024, 2048)   # RifficFree-Bold SDF DropShadow
    update_mat(objs2[16], 1024, 1024)  # PoemHighlight

    with open(sa2_path, "wb") as f:
        f.write(env2.file.save())

    dbg = os.path.join(PREVIEW_DIR, "atlas_Ammy_Latin.png")
    Image.fromarray(arr_bu[::-1, :], mode="L").save(dbg)
    print(f"  Rebuilt Ammy_Latin with {len(placements)} visible + {len(whitespace_entries)} space glyphs from n1.ttf ({atlas_w}x{atlas_h})")
    print(f"  Saved debug atlas: {dbg}")
    print("  Saved sharedassets2.assets!")


if __name__ == "__main__":
    patch_ddlc_dll_language()
    patch_ammy_latin_in_sharedassets2()
    print("\nDONE! Both Natsuki (Ammy_Latin -> Czech n1.ttf) and Language selector ('Čeština') are fixed!")
