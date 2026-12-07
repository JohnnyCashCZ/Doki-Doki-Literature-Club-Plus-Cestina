import os
import math
from fontTools.ttLib import TTFont
from fontTools.pens.recordingPen import RecordingPen, DecomposingRecordingPen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.reverseContourPen import ReverseContourPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from PIL import Image, ImageDraw, ImageFont

ORIG_GUI = r"E:\AI agenti\DDLC preklad\_fonty_prace\original_gui"
ORIG_GAME = r"E:\AI agenti\DDLC preklad\_fonty_prace\original"
OUT_DIR = r"E:\AI agenti\DDLC preklad\_fonty_prace\czech_fonts"
PREVIEW_DIR = r"E:\AI agenti\DDLC preklad\_fonty_prace\previews"
os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(PREVIEW_DIR, exist_ok=True)

# Full 30 Czech accented characters:
# (codepoint, glyph_name, base_char, accent_type, is_upper)
CZECH_SPECS = [
    (0x00C1, "Aacute", "A", "acute", True),
    (0x00E1, "aacute", "a", "acute", False),
    (0x010C, "Ccaron", "C", "caron", True),
    (0x010D, "ccaron", "c", "caron", False),
    (0x010E, "Dcaron", "D", "caron", True),
    (0x010F, "dcaron", "d", "caron_apos", False),
    (0x00C9, "Eacute", "E", "acute", True),
    (0x00E9, "eacute", "e", "acute", False),
    (0x011A, "Ecaron", "E", "caron", True),
    (0x011B, "ecaron", "e", "caron", False),
    (0x00CD, "Iacute", "I", "acute", True),
    (0x00ED, "iacute", "i", "acute_i", False),
    (0x0147, "Ncaron", "N", "caron", True),
    (0x0148, "ncaron", "n", "caron", False),
    (0x00D3, "Oacute", "O", "acute", True),
    (0x00F3, "oacute", "o", "acute", False),
    (0x0158, "Rcaron", "R", "caron", True),
    (0x0159, "rcaron", "r", "caron", False),
    (0x0160, "Scaron", "S", "caron", True),
    (0x0161, "scaron", "s", "caron", False),
    (0x0164, "Tcaron", "T", "caron", True),
    (0x0165, "tcaron", "t", "caron_apos", False),
    (0x00DA, "Uacute", "U", "acute", True),
    (0x00FA, "uacute", "u", "acute", False),
    (0x016E, "Uring",  "U", "ring",  True),
    (0x016F, "uring",  "u", "ring",  False),
    (0x00DD, "Yacute", "Y", "acute", True),
    (0x00FD, "yacute", "y", "acute", False),
    (0x017D, "Zcaron", "Z", "caron", True),
    (0x017E, "zcaron", "z", "caron", False),
]


def split_contours(rec_value):
    """Split RecordingPen.value into list of individual contour command lists."""
    contours = []
    cur = []
    for cmd, args in rec_value:
        if cmd == "moveTo":
            if cur:
                contours.append(cur)
            cur = [(cmd, args)]
        else:
            cur.append((cmd, args))
            if cmd in ("closePath", "endPath"):
                contours.append(cur)
                cur = []
    if cur:
        contours.append(cur)
    return contours


def replay(commands, pen):
    for cmd, args in commands:
        getattr(pen, cmd)(*args)


def get_bounds(commands):
    bp = BoundsPen(None)
    replay(commands, bp)
    return bp.bounds  # (xMin, yMin, xMax, yMax) or None


def transform_commands(commands, xx=1, xy=0, yx=0, yy=1, dx=0, dy=0):
    """Apply affine transform (xx, xy, yx, yy, dx, dy), fixing winding if det < 0."""
    rec = RecordingPen()
    det = xx * yy - xy * yx
    target = ReverseContourPen(rec) if det < 0 else rec
    tp = TransformPen(target, (xx, xy, yx, yy, dx, dy))
    replay(commands, tp)
    return rec.value


def record_glyph(glyph_set, gname):
    if gname not in glyph_set:
        return None
    rec = DecomposingRecordingPen(glyph_set)
    glyph_set[gname].draw(rec)
    return rec.value if rec.value else None


def is_real_glyph(tt, gname):
    if not gname or gname not in tt["glyf"]:
        return False
    g = tt["glyf"][gname]
    return g.numberOfContours != 0


def normalize_to_origin(cmds):
    b = get_bounds(cmds)
    if not b:
        return None, None
    x0, y0, x1, y1 = b
    cx = (x0 + x1) / 2.0
    shifted = transform_commands(cmds, 1, 0, 0, 1, -cx, -y0)
    return shifted, (x1 - x0, y1 - y0)


def scale_to_height(cmds, target_h, aspect_scale_x=1.0):
    b = get_bounds(cmds)
    if not b:
        return None
    w = max(1.0, b[2] - b[0])
    h = max(1.0, b[3] - b[1])
    s = target_h / h
    cx = (b[0] + b[2]) / 2.0
    # Center at x=0, bottom at y=0
    c0 = transform_commands(cmds, 1, 0, 0, 1, -cx, -b[1])
    return transform_commands(c0, s * aspect_scale_x, 0, 0, s, 0, 0)


def extract_top_contours(glyph_set, gname, y_thresh):
    cmds = record_glyph(glyph_set, gname)
    if not cmds:
        return None
    parts = []
    for c in split_contours(cmds):
        b = get_bounds(c)
        if b and b[1] >= y_thresh:
            parts.extend(c)
    return parts if parts else None


def make_dotless_i(tt, glyph_set, cmap):
    dli_name = cmap.get(0x0131)
    if dli_name and is_real_glyph(tt, dli_name):
        cmds = record_glyph(glyph_set, dli_name)
        if cmds:
            return cmds, tt["hmtx"][dli_name][0]
    i_name = cmap.get(ord("i"))
    cmds = record_glyph(glyph_set, i_name)
    if not cmds:
        return None, 0
    contours = split_contours(cmds)
    if len(contours) <= 1:
        return cmds, tt["hmtx"][i_name][0]
    # Keep all contours except the topmost small dot contour
    c_bounds = [(c, get_bounds(c)) for c in contours]
    c_bounds = [(c, b) for c, b in c_bounds if b is not None]
    # Find tallest contour (the stem)
    stem_top = max(b[3] for _, b in c_bounds)
    # The dot is typically the contour with highest yMin (above mid-stem)
    max_ymin = max(b[1] for _, b in c_bounds)
    min_ymin = min(b[1] for _, b in c_bounds)
    # Drop contours whose yMin is significantly above baseline (dot)
    stem_cmds = []
    for c, b in c_bounds:
        # Keep if it's not clearly the dot (dot sits high and is short)
        if b[1] > min_ymin + (stem_top - min_ymin) * 0.55 and (b[3] - b[1]) < (stem_top - min_ymin) * 0.45:
            continue
        stem_cmds.extend(c)
    if not stem_cmds:
        stem_cmds = cmds
    return stem_cmds, tt["hmtx"][i_name][0]


def measure_font_metrics(tt, glyph_set, cmap):
    def gbounds(ch):
        gn = cmap.get(ord(ch))
        if not gn or not is_real_glyph(tt, gn):
            return None
        return get_bounds(record_glyph(glyph_set, gn))

    ba = gbounds("a") or gbounds("x") or gbounds("o")
    bA = gbounds("A") or gbounds("H") or gbounds("E")
    x_h = (ba[3] - ba[1]) if ba else tt["head"].unitsPerEm * 0.5
    cap_h = (bA[3] - bA[1]) if bA else tt["head"].unitsPerEm * 0.7
    a_top = ba[3] if ba else x_h
    A_top = bA[3] if bA else cap_h

    # Measure native accent gap & slant from existing aacute if available
    gap_lo = x_h * 0.14
    gap_up = x_h * 0.10
    slant_dx_per_y = 0.0

    # Check native aacute
    gn_aa = cmap.get(0x00E1)
    if gn_aa and is_real_glyph(tt, gn_aa) and ba:
        acc = extract_top_contours(glyph_set, gn_aa, ba[3] - x_h * 0.05)
        if acc:
            ab = get_bounds(acc)
            if ab:
                measured_gap = ab[1] - ba[3]
                if -x_h * 0.05 < measured_gap < x_h * 0.5:
                    gap_lo = max(x_h * 0.06, measured_gap)
                # Slant estimate
                a_cx = (ba[0] + ba[2]) / 2.0
                acc_cx = (ab[0] + ab[2]) / 2.0
                dy = max(1.0, ((ab[1] + ab[3]) / 2.0) - ((ba[1] + ba[3]) / 2.0))
                raw_slant = (acc_cx - a_cx) / dy
                if -0.35 < raw_slant < 0.45:
                    slant_dx_per_y = raw_slant

    gn_AA = cmap.get(0x00C1)
    if gn_AA and is_real_glyph(tt, gn_AA) and bA:
        acc = extract_top_contours(glyph_set, gn_AA, bA[3] - x_h * 0.05)
        if acc:
            ab = get_bounds(acc)
            if ab:
                measured_gap = ab[1] - bA[3]
                if -x_h * 0.05 < measured_gap < x_h * 0.4:
                    gap_up = max(x_h * 0.05, measured_gap)

    return {
        "x_h": x_h,
        "cap_h": cap_h,
        "a_top": a_top,
        "A_top": A_top,
        "gap_lo": gap_lo,
        "gap_up": gap_up,
        "slant": slant_dx_per_y,
    }


def build_accents(tt, glyph_set, cmap, m, cfg):
    """Return dict of normalized (centered x=0, bottom y=0) accent command lists."""
    x_h = m["x_h"]
    cap_h = m["cap_h"]
    accents = {}

    def get_clean(cp):
        gn = cmap.get(cp)
        if gn and is_real_glyph(tt, gn):
            cmds = record_glyph(glyph_set, gn)
            if cmds:
                return cmds
        return None

    # --- 1. ACUTE ---
    acute_src = cfg.get("acute_src", "auto")
    acute = None
    if acute_src == "auto":
        acute = get_clean(0x00B4)  # native acute
        if not acute:
            # try extracting from aacute or eacute
            for cp_acc, base_ch in [(0x00E1, "a"), (0x00E9, "e")]:
                gn = cmap.get(cp_acc)
                bn = cmap.get(ord(base_ch))
                if gn and bn and is_real_glyph(tt, gn) and is_real_glyph(tt, bn):
                    bb = get_bounds(record_glyph(glyph_set, bn))
                    if bb:
                        top = extract_top_contours(glyph_set, gn, bb[3] - x_h * 0.05)
                        if top:
                            acute = top
                            break
        if not acute:
            # mirror grave!
            gr = get_clean(0x0060)
            if gr:
                acute = transform_commands(gr, -1, 0, 0, 1, 0, 0)
        if not acute:
            # derive from quotesingle or slash
            qs = get_clean(0x0027) or get_clean(ord("/"))
            if qs:
                b = get_bounds(qs)
                cx = (b[0] + b[2]) / 2.0
                cy = (b[1] + b[3]) / 2.0
                c0 = transform_commands(qs, 1, 0, 0, 1, -cx, -cy)
                # tilt right by ~22 deg (unless already slash)
                if get_clean(0x0027):
                    c0 = transform_commands(c0, 1.0, 0.0, 0.42, 1.0, 0, 0)
                acute = scale_to_height(c0, x_h * 0.32)
    elif acute_src == "grave_as_is":
        gr = get_clean(0x0060)
        b = get_bounds(gr)
        c0 = transform_commands(gr, 1, 0, 0, 1, -(b[0]+b[2])/2, -(b[1]+b[3])/2)
        if cfg.get("acute_skew"):
            c0 = transform_commands(c0, 1, 0, cfg["acute_skew"], 1, 0, 0)
        acute = scale_to_height(c0, x_h * cfg.get("acute_h", 0.34))
    elif acute_src == "mirror_grave":
        gr = get_clean(0x0060)
        acute = transform_commands(gr, -1, 0, 0, 1, 0, 0)
        acute = scale_to_height(acute, x_h * cfg.get("acute_h", 0.34))
    elif acute_src == "slash":
        sl = get_clean(ord("/"))
        acute = scale_to_height(sl, x_h * cfg.get("acute_h", 0.34), aspect_scale_x=cfg.get("acute_wx", 1.0))
    elif acute_src == "quotesingle":
        qs = get_clean(0x0027)
        b = get_bounds(qs)
        c0 = transform_commands(qs, 1, 0, 0, 1, -(b[0]+b[2])/2, -(b[1]+b[3])/2)
        c0 = transform_commands(c0, 1.0, 0.0, cfg.get("acute_skew", 0.42), 1.0, 0, 0)
        acute = scale_to_height(c0, x_h * cfg.get("acute_h", 0.34))

    if acute:
        acute, _ = normalize_to_origin(acute)
        if cfg.get("acute_scale"):
            s = cfg["acute_scale"]
            acute = transform_commands(acute, s, 0, 0, s, 0, 0)
            acute, _ = normalize_to_origin(acute)
    accents["acute"] = acute

    # --- 2. CARON ---
    caron_src = cfg.get("caron_src", "auto")
    caron = None
    if caron_src == "auto":
        c_nat = get_clean(0x02C7)
        # Validate native caron isn't broken (like m1's 37-contour garbage!)
        if c_nat and len(split_contours(c_nat)) <= 4:
            cb = get_bounds(c_nat)
            if cb and (cb[3] - cb[1]) < x_h * 0.75:
                caron = c_nat
        if not caron:
            # Extract from scaron or zcaron
            for cp_acc, base_ch in [(0x0161, "s"), (0x017E, "z")]:
                gn = cmap.get(cp_acc)
                bn = cmap.get(ord(base_ch))
                if gn and bn and is_real_glyph(tt, gn) and is_real_glyph(tt, bn):
                    bb = get_bounds(record_glyph(glyph_set, bn))
                    if bb:
                        top = extract_top_contours(glyph_set, gn, bb[3] - x_h * 0.05)
                        if top:
                            caron = top
                            break
        if not caron:
            # Flip asciicircum or scale 'v'
            ac = get_clean(0x005E)
            if ac:
                caron = transform_commands(ac, 1, 0, 0, -1, 0, 0)
                caron = scale_to_height(caron, x_h * 0.32, aspect_scale_x=0.95)
            else:
                vg = get_clean(ord("v"))
                caron = scale_to_height(vg, x_h * 0.34, aspect_scale_x=1.25)
    elif caron_src == "v":
        vg = get_clean(ord("v"))
        caron = scale_to_height(vg, x_h * cfg.get("caron_h", 0.34), aspect_scale_x=cfg.get("caron_wx", 1.2))
    elif caron_src == "flip_circ":
        ac = get_clean(0x005E)
        caron = transform_commands(ac, 1, 0, 0, -1, 0, 0)
        caron = scale_to_height(caron, x_h * cfg.get("caron_h", 0.32), aspect_scale_x=cfg.get("caron_wx", 1.0))
    elif caron_src == "double_acute":
        # Build crisp V-caron from acute (right leg) + mirrored acute (left leg) meeting at bottom center
        ac = accents["acute"]
        ab = get_bounds(ac)
        aw = ab[2] - ab[0]
        right_leg = transform_commands(ac, 1, 0, 0, 1, aw * 0.42, 0)
        left_leg = transform_commands(ac, -1, 0, 0, 1, -aw * 0.42, 0)
        caron = left_leg + right_leg
        caron = scale_to_height(caron, x_h * cfg.get("caron_h", 0.30), aspect_scale_x=cfg.get("caron_wx", 1.0))

    if caron:
        caron, _ = normalize_to_origin(caron)
        if cfg.get("caron_scale"):
            s = cfg["caron_scale"]
            caron = transform_commands(caron, s, 0, 0, s, 0, 0)
            caron, _ = normalize_to_origin(caron)
    accents["caron"] = caron

    # --- 3. RING ---
    ring_src = cfg.get("ring_src", "auto")
    ring = None
    if ring_src == "auto":
        r_nat = get_clean(0x02DA)
        if r_nat:
            rb = get_bounds(r_nat)
            if rb and (rb[3] - rb[1]) < x_h * 0.70:
                ring = r_nat
        if not ring:
            deg = get_clean(0x00B0)
            if deg:
                rb = get_bounds(deg)
                target = min(rb[3] - rb[1], x_h * 0.36)
                ring = scale_to_height(deg, target)
        if not ring:
            og = get_clean(ord("o"))
            if og:
                ring = scale_to_height(og, x_h * 0.34)
    elif ring_src == "degree":
        deg = get_clean(0x00B0)
        ring = scale_to_height(deg, x_h * cfg.get("ring_h", 0.34))
    elif ring_src == "o":
        og = get_clean(ord("o"))
        ring = scale_to_height(og, x_h * cfg.get("ring_h", 0.34))

    if ring:
        ring, _ = normalize_to_origin(ring)
        if cfg.get("ring_scale"):
            s = cfg["ring_scale"]
            ring = transform_commands(ring, s, 0, 0, s, 0, 0)
            ring, _ = normalize_to_origin(ring)
    accents["ring"] = ring

    # --- 4. CARON_APOS (for Czech ď and ť) ---
    apos_src = cfg.get("apos_src", "auto")
    apos = None
    if apos_src == "auto":
        apos = get_clean(0x2019) or get_clean(0x0027) or get_clean(ord(","))
    elif apos_src == "comma":
        apos = get_clean(ord(",")) or accents.get("acute")
    if not apos:
        apos = accents.get("acute")
    elif apos_src == "quotesingle":
        apos = get_clean(0x0027)
    elif apos_src == "quoteright":
        apos = get_clean(0x2019)
    elif apos_src == "mirror_quotesingle":
        qs = get_clean(0x0027)
        apos = transform_commands(qs, -1, 0, 0, 1, 0, 0) if qs else None
    elif apos_src == "mirror_quoteright":
        qr = get_clean(0x2019)
        apos = transform_commands(qr, -1, 0, 0, 1, 0, 0) if qr else None
    if apos:
        ab = get_bounds(apos)
        ah = ab[3] - ab[1]
        target_h = cfg.get("apos_h", 0.42) * x_h
        # Keep natural size if already reasonable, else scale
        if ah > x_h * 0.65 or ah < x_h * 0.25 or "apos_h" in cfg:
            apos = scale_to_height(apos, target_h)
        apos, _ = normalize_to_origin(apos)
    accents["caron_apos"] = apos

    return accents


def add_czech_to_font(src_path, dst_path, cfg=None):
    cfg = cfg or {}
    tt = TTFont(src_path)
    cmap = tt.getBestCmap()
    glyph_set = tt.getGlyphSet()
    m = measure_font_metrics(tt, glyph_set, cmap)
    accents = build_accents(tt, glyph_set, cmap, m, cfg)

    gap_lo = m["gap_lo"] * cfg.get("gap_lo_mul", 1.0)
    gap_up = m["gap_up"] * cfg.get("gap_up_mul", 1.0)
    slant = cfg.get("slant", m["slant"])
    overwrite_existing = cfg.get("overwrite_existing", False)
    overwrite_cps = set(cfg.get("overwrite_cps", []))

    dotless_i_cmds, dotless_i_adv = make_dotless_i(tt, glyph_set, cmap)

    added = []
    for cp, gname_def, base_ch, acc_type, is_upper in CZECH_SPECS:
        existing_gn = cmap.get(cp)
        if existing_gn and is_real_glyph(tt, existing_gn) and not overwrite_existing and cp not in overwrite_cps:
            continue

        # Base glyph
        if acc_type == "acute_i":
            base_cmds = dotless_i_cmds
            base_adv = dotless_i_adv
        else:
            base_gn = cmap.get(ord(base_ch))
            if not base_gn or not is_real_glyph(tt, base_gn):
                print(f"  WARN: missing base {base_ch} in {os.path.basename(src_path)}")
                continue
            base_cmds = record_glyph(glyph_set, base_gn)
            base_adv = tt["hmtx"][base_gn][0]

        bb = get_bounds(base_cmds)
        if not bb:
            continue
        bx0, by0, bx1, by1 = bb
        bcx = (bx0 + bx1) / 2.0

        # Pick accent
        acc_key = "acute" if acc_type == "acute_i" else acc_type
        acc_cmds = accents.get(acc_key)
        if not acc_cmds:
            print(f"  WARN: missing accent {acc_key} in {os.path.basename(src_path)}")
            continue

        # Target glyph name (register only after confirming base & accent exist!)
        if existing_gn and existing_gn in tt["glyf"]:
            target_gn = existing_gn
        else:
            target_gn = gname_def
            if target_gn not in tt.getGlyphOrder():
                tt.setGlyphOrder(tt.getGlyphOrder() + [target_gn])
        ab = get_bounds(acc_cmds)
        aw = ab[2] - ab[0]
        ah = ab[3] - ab[1]

        new_adv = base_adv

        if acc_type == "caron_apos":
            # Czech ď and ť: apostrophe-style caron to upper-right of stem
            if base_ch == "d":
                dx = bx1 + aw * 0.50 + m["x_h"] * cfg.get("dcaron_gap", 0.04)
                dy = by1 - ah * cfg.get("dcaron_drop", 0.72)
                needed_adv = int(round(dx + aw * 0.55 + m["x_h"] * cfg.get("dcaron_rsb", 0.05)))
                new_adv = max(base_adv, needed_adv)
            else:  # 't'
                dx = bx1 + aw * 0.18 + m["x_h"] * cfg.get("tcaron_gap", 0.02)
                dy = by1 - ah * cfg.get("tcaron_drop", 0.68)
                needed_adv = int(round(dx + aw * 0.50 + m["x_h"] * cfg.get("tcaron_rsb", 0.04)))
                new_adv = max(base_adv, needed_adv)
            placed_acc = transform_commands(acc_cmds, 1, 0, 0, 1, dx, dy)
        else:
            gap = gap_up if is_upper else gap_lo
            if acc_type == "ring" and is_upper:
                gap *= cfg.get("upper_ring_gap_mul", 1.25)
            # Slight per-letter optical tweaks
            opt_x = 0.0
            if base_ch in ("c", "C"):
                opt_x = (bx1 - bx0) * 0.04
            elif base_ch == "r":
                opt_x = (bx1 - bx0) * 0.06
            elif base_ch == "D":
                opt_x = -(bx1 - bx0) * 0.03
            elif base_ch == "T":
                opt_x = 0.0
            # Scale accent slightly tighter on tall capitals if needed
            acc_use = acc_cmds
            if is_upper and cfg.get("upper_acc_scale", 1.0) != 1.0:
                us = cfg["upper_acc_scale"]
                acc_use = transform_commands(acc_cmds, us, 0, 0, us, 0, 0)
            dy = by1 + gap
            # Slant compensation
            ref_y = (by0 + by1) / 2.0
            slant_shift = slant * ((dy + ah * 0.5) - ref_y)
            dx = bcx + opt_x + slant_shift
            placed_acc = transform_commands(acc_use, 1, 0, 0, 1, dx, dy)

        # Combine into a single clean TTGlyph
        pen = TTGlyphPen(None)
        replay(base_cmds, pen)
        replay(placed_acc, pen)
        new_glyph = pen.glyph()
        tt["glyf"][target_gn] = new_glyph
        new_glyph.recalcBounds(tt["glyf"])
        lsb = new_glyph.xMin if new_glyph.numberOfContours != 0 else 0
        tt["hmtx"][target_gn] = (new_adv, lsb)

        # Register in all Unicode cmap subtables
        for sub in tt["cmap"].tables:
            if sub.isUnicode():
                sub.cmap[cp] = target_gn

        added.append(chr(cp))

    # Update maxp / post safely
    if "post" in tt and tt["post"].formatType == 2.0:
        # ensure glyph names valid
        pass

    tt.save(dst_path)
    tt.close()
    print(f"OK {os.path.basename(src_path):28s} -> added {len(added):2d}: {''.join(added)}")
    return dst_path


FONT_CONFIGS = [
    (os.path.join(ORIG_GUI, "RifficFree-Bold.ttf"), "RifficFree-Bold.ttf", {
        "ring_src": "degree", "ring_h": 0.36, "apos_h": 0.42,
        "dcaron_gap": 0.02, "dcaron_drop": 0.65, "tcaron_gap": 0.0, "tcaron_drop": 0.65,
        "gap_lo_mul": 0.9, "gap_up_mul": 0.9, "upper_ring_gap_mul": 1.3,
    }),
    (os.path.join(ORIG_GUI, "RifficFree-Bold-Unity.ttf"), "RifficFree-Bold-Unity.ttf", {
        "ring_src": "degree", "ring_h": 0.36, "apos_h": 0.42,
        "dcaron_gap": 0.02, "dcaron_drop": 0.65, "tcaron_gap": 0.0, "tcaron_drop": 0.65,
        "gap_lo_mul": 0.9, "gap_up_mul": 0.9, "upper_ring_gap_mul": 1.3,
    }),
    (os.path.join(ORIG_GUI, "Halogen.ttf"), "Halogen.ttf", {
        "apos_h": 0.42, "dcaron_drop": 0.65, "tcaron_drop": 0.65,
    }),
    (os.path.join(ORIG_GUI, "Halogen_PoemScreen.ttf"), "Halogen_PoemScreen.ttf", {
        "apos_h": 0.42, "dcaron_drop": 0.65, "tcaron_drop": 0.65,
    }),
    (os.path.join(ORIG_GUI, "s1.ttf"), "s1.ttf", {
        "apos_h": 0.42, "dcaron_gap": 0.08, "dcaron_drop": 0.68, "tcaron_drop": 0.68,
    }),
    (os.path.join(ORIG_GUI, "n1.ttf"), "n1.ttf", {
        # n1's grave already leans RIGHT (/) -> use as-is with slight extra slant!
        "acute_src": "grave_as_is", "acute_h": 0.34, "acute_skew": 0.18,
        # n1's asciicircum (^) is a clean hand-drawn chevron -> flip vertically for caron!
        "caron_src": "flip_circ", "caron_h": 0.28, "caron_wx": 1.05,
        "ring_src": "o", "ring_h": 0.32,
        "apos_src": "quoteright", "apos_h": 0.42,
        "dcaron_gap": 0.05, "tcaron_gap": 0.02,
        "gap_lo_mul": 0.95, "gap_up_mul": 0.85,
    }),
    (os.path.join(ORIG_GUI, "m1.ttf"), "m1.ttf", {
        # Build Monika's caron from two joined native acute strokes (no cursive loop!)
        "caron_src": "double_acute", "caron_h": 0.30, "caron_wx": 1.05,
        "ring_src": "degree", "ring_h": 0.36,
        "apos_src": "mirror_quoteright", "apos_h": 0.40,
        "dcaron_gap": -0.02, "dcaron_drop": 0.65, "dcaron_rsb": 0.02,
        "tcaron_gap": -0.04, "tcaron_drop": 0.65, "tcaron_rsb": 0.02,
        "gap_lo_mul": 0.9, "gap_up_mul": 0.85,
    }),
    (os.path.join(ORIG_GUI, "y1.ttf"), "y1.ttf", {
        "apos_src": "quoteright", "apos_h": 0.42,
        "dcaron_gap": 0.02, "dcaron_drop": 0.72, "dcaron_rsb": 0.02,
        "tcaron_gap": 0.0, "tcaron_drop": 0.72, "tcaron_rsb": 0.02,
        "gap_lo_mul": 1.0, "gap_up_mul": 1.45,
    }),
    (os.path.join(ORIG_GUI, "y2.ttf"), "y2.ttf", {
        "acute_src": "quotesingle", "acute_h": 0.34, "acute_skew": 0.32,
        "caron_src": "v", "caron_h": 0.32, "caron_wx": 1.15,
        "ring_src": "o", "ring_h": 0.32,
        "apos_src": "quotesingle", "apos_h": 0.34,
        "dcaron_gap": 0.02, "dcaron_drop": 0.60, "dcaron_rsb": 0.02,
        "tcaron_gap": 0.0, "tcaron_drop": 0.60, "tcaron_rsb": 0.02,
        "gap_lo_mul": 1.85, "gap_up_mul": 1.85, "slant": 0.35,
    }),
    (os.path.join(ORIG_GUI, "y3.ttf"), "y3.ttf", {
        "acute_src": "slash", "acute_h": 0.36, "acute_wx": 0.85,
        "caron_src": "v", "caron_h": 0.36, "caron_wx": 1.15,
        "ring_src": "o", "ring_h": 0.36,
        "apos_src": "comma", "apos_h": 0.42,
        "dcaron_gap": -0.04, "dcaron_drop": 0.65,
        "gap_lo_mul": 1.25, "gap_up_mul": 1.35,
    }),
    (os.path.join(ORIG_GUI, "VerilySerifMonoUnity.ttf"), "VerilySerifMonoUnity.ttf", {
        "apos_src": "quoteright", "apos_h": 0.40,
        "dcaron_gap": 0.0, "dcaron_drop": 0.65, "tcaron_gap": 0.0, "tcaron_drop": 0.65,
    }),
    (os.path.join(ORIG_GUI, "F25_Bank_Printer.ttf"), "F25_Bank_Printer.ttf", {
        # Fix original font's broken yacute (which accidentally had a grave!)
        "overwrite_cps": [0x00FD],
        "ring_src": "o", "ring_h": 0.34,
        "apos_src": "quoteright", "apos_h": 0.40,
        "dcaron_gap": 0.0, "dcaron_drop": 0.65, "tcaron_gap": 0.0, "tcaron_drop": 0.65,
    }),
    (os.path.join(ORIG_GUI, "atwriter.ttf"), "atwriter.ttf", {
        # atwriter's grave already leans RIGHT (/) -> use as-is for acute & double_acute for caron!
        "acute_src": "grave_as_is", "acute_h": 0.34, "acute_skew": 0.15,
        "caron_src": "double_acute", "caron_h": 0.30, "caron_wx": 1.05,
        "ring_src": "o", "ring_h": 0.34,
        "apos_src": "mirror_quotesingle", "apos_h": 0.40,
        "dcaron_gap": 0.02, "dcaron_drop": 0.65, "tcaron_gap": 0.0, "tcaron_drop": 0.65,
    }),
    (os.path.join(ORIG_GUI, "Vera.ttf"), "Vera.ttf", {
        "apos_src": "quoteright", "apos_h": 0.40,
        "dcaron_gap": 0.0, "dcaron_drop": 0.65,
    }),
    (os.path.join(ORIG_GAME, "Perfect DOS VGA 437 Win.ttf"), "Perfect DOS VGA 437 Win.ttf", {
        "caron_src": "flip_circ", "caron_h": 0.34, "caron_wx": 1.0,
        "ring_src": "degree", "ring_h": 0.34,
        "apos_src": "quotesingle", "apos_h": 0.38,
        "dcaron_gap": 0.0, "dcaron_drop": 0.65, "tcaron_gap": -0.02, "tcaron_drop": 0.65,
        "gap_lo_mul": 0.85, "gap_up_mul": 0.75,
    }),
]

built = []
for src, out_name, cfg in FONT_CONFIGS:
    dst = os.path.join(OUT_DIR, out_name)
    add_czech_to_font(src, dst, cfg)
    built.append((out_name, dst))


# Render visual preview contact sheets (split into 2 sheets so each font is big & crystal clear!)
def render_sheet(items, out_png):
    W = 1600
    row_h = 155
    H = 50 + len(items) * row_h
    img = Image.new("RGB", (W, H), (248, 246, 242))
    draw = ImageDraw.Draw(img)
    lbl_font = ImageFont.truetype("arial.ttf", 18)

    y = 20
    for name, path in items:
        draw.line([(20, y), (W - 20, y)], fill=(210, 205, 200), width=1)
        draw.text((24, y + 6), name, fill=(140, 40, 80), font=lbl_font)
        # Adjust display size for fonts with tiny/huge UPM scaling
        pt = 36
        if name.startswith("s1"): pt = 52
        elif name.startswith("y1"): pt = 54
        elif name.startswith("m1"): pt = 56
        elif name.startswith("y2"): pt = 44
        elif name.startswith("y3"): pt = 42
        elif name.startswith("n1"): pt = 44
        try:
            f = ImageFont.truetype(path, pt)
            draw.text((24, y + 32), "Áá Čč Ďď Éé Ěě Íí Ňň Óó Řř Šš Ťť Úú Ůů Ýý Žž", fill=(20, 20, 25), font=f)
            draw.text((24, y + 86), "Příliš žluťoučký kůň úpěl ďábelské ódy! (Ahoj, Sayori & Natsuki)", fill=(30, 30, 35), font=f)
        except Exception as e:
            draw.text((24, y + 40), f"RENDER ERROR: {e}", fill=(200, 0, 0), font=lbl_font)
        y += row_h
    img.save(out_png)
    print("Saved preview:", out_png)


# Sheet 1: Main DDLC + 6 girl handwriting fonts
sheet1_names = {"RifficFree-Bold.ttf", "Halogen.ttf", "s1.ttf", "n1.ttf", "m1.ttf", "y1.ttf", "y2.ttf", "y3.ttf"}
sheet1 = [x for x in built if x[0] in sheet1_names]
sheet2 = [x for x in built if x[0] not in sheet1_names and x[0] not in ("RifficFree-Bold-Unity.ttf", "Halogen_PoemScreen.ttf")]

render_sheet(sheet1, os.path.join(PREVIEW_DIR, "preview_main_and_girls.png"))
render_sheet(sheet2, os.path.join(PREVIEW_DIR, "preview_special_and_ui.png"))
