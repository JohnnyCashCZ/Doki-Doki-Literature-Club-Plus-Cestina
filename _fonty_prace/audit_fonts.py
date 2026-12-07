import os
import json
import UnityPy
from fontTools.ttLib import TTFont

GAME_DATA = r"E:\AI agenti\Doki.Doki.Literature.Club.Plus.Build.10766092\Doki Doki Literature Club Plus_Data"
OUT_DIR = r"E:\AI agenti\DDLC preklad\_fonty_prace\original"
os.makedirs(OUT_DIR, exist_ok=True)

CZECH_CHARS = "ÁáČčĎďÉéĚěÍíŇňÓóŘřŠšŤťÚúŮůÝýŽž"
EXTRA_CHARS = "„“–—…"
ACCENT_CODEPOINTS = {
    0x00B4: "acute",
    0x02CA: "mod_acute",
    0x0301: "comb_acute",
    0x02C7: "caron",
    0x030C: "comb_caron",
    0x02DA: "ring",
    0x030A: "comb_ring",
    0x00B0: "degree",
    0x005E: "asciicircum",
    0x02C6: "circumflex",
    0x0027: "quotesingle",
    0x2019: "quoteright",
    0x0060: "grave",
    0x00A8: "dieresis",
    0x002C: "comma",
}

ASSET_FILES = [
    "resources.assets",
    "sharedassets0.assets",
    "sharedassets1.assets",
    "sharedassets2.assets",
    "sharedassets3.assets",
]

extracted_fonts = {}
tmp_assets = []

for af in ASSET_FILES:
    path = os.path.join(GAME_DATA, af)
    if not os.path.exists(path):
        continue
    env = UnityPy.load(path)
    for obj in env.objects:
        tname = obj.type.name
        if tname == "Font":
            data = obj.read()
            name = data.m_Name
            raw = bytes(data.m_FontData) if getattr(data, "m_FontData", None) else b""
            ext = ".otf" if raw[:4] == b"OTTO" else ".ttf"
            out_path = os.path.join(OUT_DIR, f"{name}{ext}")
            if raw and not os.path.exists(out_path):
                with open(out_path, "wb") as f:
                    f.write(raw)
            extracted_fonts.setdefault(name, []).append({
                "asset_file": af,
                "path_id": obj.path_id,
                "size": len(raw),
                "ext": ext,
                "out_path": out_path if raw else None,
            })
        elif tname == "MonoBehaviour":
            try:
                tree = obj.read_typetree()
            except Exception:
                continue
            if not isinstance(tree, dict):
                continue
            if "m_AtlasPopulationMode" in tree or ("m_FaceInfo" in tree and "m_GlyphTable" in tree):
                m_name = tree.get("m_Name", "")
                pop_mode = tree.get("m_AtlasPopulationMode", None)
                src = tree.get("m_SourceFontFile", None)
                src_guid = tree.get("m_SourceFontFileGUID", None)
                glyphs = tree.get("m_GlyphTable", [])
                chars = tree.get("m_CharacterTable", [])
                char_cps = {c.get("m_Unicode") for c in chars if isinstance(c, dict)}
                cz_in_atlas = [ch for ch in CZECH_CHARS if ord(ch) in char_cps]
                fallbacks = tree.get("m_FallbackFontAssetTable", [])
                tmp_assets.append({
                    "asset_file": af,
                    "path_id": obj.path_id,
                    "name": m_name,
                    "pop_mode": pop_mode,
                    "atlas_w": tree.get("m_AtlasWidth"),
                    "atlas_h": tree.get("m_AtlasHeight"),
                    "sampling_pt": tree.get("m_FaceInfo", {}).get("m_PointSize"),
                    "padding": tree.get("m_AtlasPadding"),
                    "render_mode": tree.get("m_AtlasRenderMode"),
                    "source_font": src,
                    "source_guid": src_guid,
                    "num_chars": len(chars),
                    "cz_in_atlas_count": len(cz_in_atlas),
                    "cz_in_atlas": "".join(cz_in_atlas),
                    "fallbacks_count": len(fallbacks),
                })

print("=== EXTRACTED FONT ASSETS ===")
font_report = []
for name in sorted(extracted_fonts.keys()):
    entries = extracted_fonts[name]
    out_path = next((e["out_path"] for e in entries if e["out_path"]), None)
    locs = [(e["asset_file"], e["path_id"], e["size"]) for e in entries]
    if not out_path:
        print(f"  {name}: NO EMBEDDED BYTES | locs={locs}")
        continue
    try:
        tt = TTFont(out_path)
        cmap = tt.getBestCmap() or {}
        present = [c for c in CZECH_CHARS if ord(c) in cmap]
        missing = [c for c in CZECH_CHARS if ord(c) not in cmap]
        extra_missing = [c for c in EXTRA_CHARS if ord(c) not in cmap]
        accents = [aname for cp, aname in ACCENT_CODEPOINTS.items() if cp in cmap]
        fmt = "CFF" if "CFF " in tt else ("glyf" if "glyf" in tt else "other")
        upm = tt["head"].unitsPerEm
        has_lower = all(ord(c) in cmap for c in "acdeinorstuzy")
        has_upper = all(ord(c) in cmap for c in "ACDEINORSTUZY")
        tt.close()
        print(f"  {name:28s} [{fmt:4s} upm={upm:4d}] CZ={len(present):2d}/30 missing={''.join(missing):30s} extra_miss={''.join(extra_missing):5s} locs={[e['asset_file'] for e in entries]}")
        font_report.append({
            "name": name, "path": out_path, "fmt": fmt, "upm": upm,
            "cz_present": len(present), "cz_missing": "".join(missing),
            "extra_missing": "".join(extra_missing),
            "accents": accents, "has_lower": has_lower, "has_upper": has_upper,
            "locs": locs,
        })
    except Exception as ex:
        print(f"  {name}: ERROR reading font: {ex}")

print(f"\n=== TMP_FontAsset MONOBEHAVIOURS ({len(tmp_assets)}) ===")
for t in sorted(tmp_assets, key=lambda x: (x["asset_file"], x["name"])):
    print(f"  [{t['asset_file']:20s} pid={t['path_id']:6d}] {t['name']:42s} mode={t['pop_mode']} atlas={t['atlas_w']}x{t['atlas_h']} chars={t['num_chars']:4d} cz_atlas={t['cz_in_atlas_count']:2d}/30 src={t['source_font']} fb={t['fallbacks_count']}")

with open(os.path.join(os.path.dirname(OUT_DIR), "font_audit.json"), "w", encoding="utf-8") as f:
    json.dump({"fonts": font_report, "tmp_assets": tmp_assets}, f, ensure_ascii=False, indent=2)
print("\nSaved font_audit.json")
