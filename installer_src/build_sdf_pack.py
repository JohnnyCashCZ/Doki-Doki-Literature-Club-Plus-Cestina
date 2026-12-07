import os
import sys
import json
import zipfile
import numpy as np
from PIL import ImageFont
from fontTools.ttLib import TTFont
import UnityPy
from UnityPy.helpers.TypeTreeGenerator import TypeTreeGenerator

sys.path.insert(0, r"E:\AI agenti\DDLC preklad\_fonty_prace")
from inject_czech_fonts import (
    GAME_DATA,
    CZ_DIR,
    ORIG_GUI,
    CZECH_CHARS,
    TMP_FONT_MAP,
    EMBEDDED_FONT_MAP,
    render_glyph_sdf,
    try_pack_in_rects,
)

OUT_DIR = r"E:\AI agenti\DDLC preklad\installer_src\data"
os.makedirs(OUT_DIR, exist_ok=True)
PACK_PATH = os.path.join(OUT_DIR, "czech_sdf_pack.zip")


def main():
    gen = TypeTreeGenerator("2019.4.20f1")
    gen.load_local_dll_folder(os.path.join(GAME_DATA, "Managed"))

    # Read exact pt & pad for each TMP font from the vanilla game backups
    tmp_meta = {}  # name -> (pt, pad)
    n1_face = None
    ammy_orig_cps = set()
    ammy_pad = 9

    for af in ["resources.assets.orig.bak", "sharedassets1.assets.orig.bak", "sharedassets2.assets.orig.bak"]:
        env = UnityPy.load(os.path.join(GAME_DATA, af))
        env.typetree_generator = gen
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
            if name in TMP_FONT_MAP:
                tmp_meta[name] = (int(t["m_FaceInfo"]["m_PointSize"]), int(t["m_AtlasPadding"]))
            if name == "n1 SDF":
                n1_face = t["m_FaceInfo"]
            if name == "Ammy_Latin":
                ammy_orig_cps = {c["m_Unicode"] for c in t["m_CharacterTable"]}
                ammy_pad = int(t["m_AtlasPadding"])

    manifest = {
        "tmp_append": {},
        "tmp_rebuild": {},
        "embedded_fonts": {},
    }

    with zipfile.ZipFile(PACK_PATH, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        # 1. Store all 15 Czech embedded .ttf files
        for fname, fpath in EMBEDDED_FONT_MAP.items():
            arc = f"fonts/{os.path.basename(fpath)}"
            if arc not in zf.namelist():
                zf.write(fpath, arc)
            manifest["embedded_fonts"][fname] = arc

        # 2. Pre-bake all 30 Czech glyphs for every append-mode TMP_FontAsset
        for name, (font_path, force_chars) in TMP_FONT_MAP.items():
            if name not in tmp_meta:
                print(f"  WARN: {name} not found in vanilla assets")
                continue
            pt, pad = tmp_meta[name]
            tt = TTFont(font_path)
            ss = 4
            pil_hr = ImageFont.truetype(font_path, pt * ss)
            glyph_entries = []
            safe_name = name.replace(" ", "_")
            for ch in CZECH_CHARS:
                res = render_glyph_sdf(tt, pil_hr, ch, pt, pad, ss=ss)
                if not res:
                    print(f"  WARN: failed to render {ch!r} for {name}")
                    continue
                alpha_bu, rw, rh, metrics = res
                arc = f"glyphs/{safe_name}/{ord(ch):04X}.raw"
                zf.writestr(arc, alpha_bu.tobytes())
                glyph_entries.append({
                    "cp": ord(ch),
                    "rw": int(rw),
                    "rh": int(rh),
                    "pad": int(pad),
                    "metrics": metrics,
                    "blob": arc,
                })
            tt.close()
            manifest["tmp_append"][name] = {
                "pt": pt,
                "pad": pad,
                "force_cps": [ord(c) for c in force_chars],
                "glyphs": glyph_entries,
            }
            print(f"  Baked append pack: {name:30s} ({len(glyph_entries)} glyphs, pt={pt}, pad={pad})")

        # 3. Pre-bake complete Ammy_Latin (Natsuki) rebuild from Czech n1.ttf
        n1_path = os.path.join(CZ_DIR, "n1.ttf")
        tt = TTFont(n1_path)
        cmap = tt.getBestCmap()
        upm = tt["head"].unitsPerEm
        pt = int(n1_face["m_PointSize"])
        pad = ammy_pad
        scale = pt / float(upm)
        ss = 4
        pil_hr = ImageFont.truetype(n1_path, pt * ss)

        target_cps = set(range(0x20, 0x7F))
        target_cps.update(ammy_orig_cps)
        target_cps.update(ord(c) for c in CZECH_CHARS)
        target_cps.update(ord(c) for c in "\u00A0\u2013\u2014\u2018\u2019\u201C\u201D\u201E\u2026\u25A1")

        rendered = []
        whitespace_entries = []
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

        atlas_w, atlas_h = 1024, 1024
        placements, free_rects = try_pack_in_rects(
            [{"m_X": 0, "m_Y": 0, "m_Width": atlas_w, "m_Height": atlas_h}],
            rendered,
            pad,
        )
        assert placements is not None, "Ammy_Latin pack failed"
        arr_bu = np.zeros((atlas_h, atlas_w), dtype=np.uint8)
        glyph_table = []
        char_table = []
        used_rects = []
        idx = 0

        for cp, adv in whitespace_entries:
            idx += 1
            glyph_table.append({
                "m_Index": idx,
                "m_Metrics": {
                    "m_Width": 0.0, "m_Height": 0.0,
                    "m_HorizontalBearingX": 0.0, "m_HorizontalBearingY": 0.0,
                    "m_HorizontalAdvance": float(adv),
                },
                "m_GlyphRect": {"m_X": 0, "m_Y": 0, "m_Width": 0, "m_Height": 0},
                "m_Scale": 1.0,
                "m_AtlasIndex": 0,
            })
            char_table.append({"m_ElementType": 1, "m_Unicode": cp, "m_GlyphIndex": idx, "m_Scale": 1.0})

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
            char_table.append({"m_ElementType": 1, "m_Unicode": ord(ch), "m_GlyphIndex": idx, "m_Scale": 1.0})

        zf.writestr("rebuild/Ammy_Latin.raw", arr_bu.tobytes())
        manifest["tmp_rebuild"]["Ammy_Latin"] = {
            "atlas_w": atlas_w,
            "atlas_h": atlas_h,
            "pad": pad,
            "face_info": n1_face,
            "glyph_table": glyph_table,
            "char_table": char_table,
            "used_rects": used_rects,
            "free_rects": free_rects,
            "blob": "rebuild/Ammy_Latin.raw",
        }
        print(f"  Baked rebuild pack: Ammy_Latin ({len(placements)} glyphs, {atlas_w}x{atlas_h})")

        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False))

    sz = os.path.getsize(PACK_PATH)
    print(f"\nCreated {PACK_PATH} ({sz / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
