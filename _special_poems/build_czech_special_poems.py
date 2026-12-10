# -*- coding: utf-8 -*-
"""
Generátor českých verzí speciálních básní, BSOD a závěrečných dopisů pro DDLC+ (poem_special.cy).
Zachovává 100 % původní grafiky (kresba Sayori, krvavá skvrna, šipka s tečkou, BSOD smajlík)
a renderuje české texty v původních DDLC+ českých fontech.
"""
import os
import math
import random
import numpy as np
from scipy.ndimage import label, binary_dilation
from PIL import Image, ImageDraw, ImageFont, ImageFilter

BASE_DIR = r"E:\AI agenti\DDLC preklad\_special_poems"
EN_DIR = os.path.join(BASE_DIR, "en_orig")
OUT_DIR = os.path.join(BASE_DIR, "cs_out")
FONT_DIR = r"E:\AI agenti\DDLC preklad\_fonty_prace\czech_fonts"
WIN_FONT_DIR = r"C:\Windows\Fonts"

os.makedirs(OUT_DIR, exist_ok=True)

# Font paths
F_ATWRITER = os.path.join(FONT_DIR, "atwriter.ttf")
F_SAYORI = os.path.join(FONT_DIR, "s1.ttf")
F_MONIKA = os.path.join(FONT_DIR, "m1.ttf")
F_YURI = os.path.join(FONT_DIR, "y1.ttf")
F_GEORGIA = os.path.join(WIN_FONT_DIR, "georgia.ttf")
F_TIMES = os.path.join(WIN_FONT_DIR, "times.ttf")
F_SEGOE_SEMILIGHT = os.path.join(WIN_FONT_DIR, "segoeuisl.ttf")
F_SEGOE_SCRIPT = os.path.join(WIN_FONT_DIR, "segoesc.ttf")

INK = (12, 12, 12)
PAPER_X0, PAPER_X1 = 360, 1560  # 1200x1080 active paper inside 1920x1080


def load_en(name: str) -> Image.Image:
    return Image.open(os.path.join(EN_DIR, f"{name}_en-us.png")).convert("RGB")


def make_blank_paper() -> Image.Image:
    """Vytvoří 100% autentický prázdný DDLC papír z poem_special2_en-us.png."""
    im = load_en("poem_special2")
    arr = np.array(im)
    # Text "CAN YOU HEAR ME?" je v x=907..1139, y=403..421 -> přepíšeme čistým pásem nad ním
    patch = arr[320:380, 880:1170].copy()
    arr[390:450, 880:1170] = patch
    return Image.fromarray(arr)


BLANK_PAPER = make_blank_paper()
BLANK_ARR = np.array(BLANK_PAPER)


def draw_text_wrapped(draw: ImageDraw.ImageDraw, text: str, x: int, y: int,
                      font: ImageFont.FreeTypeFont, max_w: int, line_h: int,
                      fill=INK, para_gap: int = 0) -> int:
    """Vykreslí text se zalamováním po slovech. Vrací koncovou Y souřadnici."""
    cur_y = y
    for para in text.split("\n"):
        if para == "":
            cur_y += para_gap if para_gap else int(line_h * 0.85)
            continue
        words = para.split(" ")
        line = ""
        for w in words:
            test = f"{line} {w}".strip() if line else w
            if draw.textlength(test, font=font) <= max_w or not line:
                line = test
            else:
                draw.text((x, cur_y), line, font=font, fill=fill)
                cur_y += line_h
                line = w
        if line:
            draw.text((x, cur_y), line, font=font, fill=fill)
            cur_y += line_h
    return cur_y


def gen_poem_special1():
    """Sayori - oběšená kresba + 3x ručně naškrábané 'šťastné myšlenky'."""
    im = load_en("poem_special1")
    arr = np.array(im)

    # Chirurgicky odstraníme POUZE anglické nápisy vlevo pomocí 2D connected components
    # Kresba Sayori má všechny tahy s těžištěm x > 820 (nebo připojené ke kresbě)
    paper_dark = (arr[:, :, 0] < 215) | (arr[:, :, 1] < 215) | (arr[:, :, 2] < 215)
    paper_dark[:, :PAPER_X0 + 2] = False
    paper_dark[:, PAPER_X1 - 2:] = False

    # Dilatace o 2 px spojí těsné čárky písmen, ale ne text se Sayori
    labeled, ncomp = label(binary_dilation(paper_dark, iterations=2))
    erase_mask = np.zeros_like(paper_dark)
    for cid in range(1, ncomp + 1):
        comp = (labeled == cid)
        ys, xs = np.where(comp)
        if xs.max() < 835 and ys.max() < 660:
            erase_mask |= comp

    # Lehce rozšíříme masku pro čisté odstranění antialiasovaných okrajů písmen
    erase_mask = binary_dilation(erase_mask, iterations=4)
    # Bezpečnostní hranice: nikdy se nedotknout Sayoriiny hlavy/vlasů vpravo od x=812 v y=220..460
    erase_mask[220:460, 805:] = False
    arr[erase_mask] = BLANK_ARR[erase_mask]

    out = Image.fromarray(arr)
    # Nakreslíme 3x kostrbaté ručně psané "šťastné myšlenky" (Sayori s1.ttf s jitterem + zrnem tužky)
    rng = random.Random(42)
    rows = [
        (372, 118, 66, -2.0),
        (368, 282, 62,  3.2),
        (374, 476, 70, -1.4),
    ]
    phrase = "šťastné myšlenky"
    for base_x, base_y, fsize, base_angle in rows:
        # Vyrenderujeme na průhlednou vrstvu znak po znaku s drobným ručním rozházením
        layer = Image.new("RGBA", (760, 200), (0, 0, 0, 0))
        ldraw = ImageDraw.Draw(layer)
        cx = 16
        for ch in phrase:
            if ch == " ":
                cx += fsize * 0.42
                continue
            sz = fsize + rng.randint(-4, 5)
            fnt = ImageFont.truetype(F_SAYORI, sz)
            # Kreslíme každý znak na malou vrstvu pro lehkou rotaci + surový "tužkový" vzhled
            c_img = Image.new("RGBA", (110, 140), (0, 0, 0, 0))
            cd = ImageDraw.Draw(c_img)
            # Trojitý lehce posunutý tah pro výraznější hrubou tužku jako v originálu
            cd.text((18, 22), ch, font=fnt, fill=(14, 14, 14, 245))
            cd.text((19, 23), ch, font=fnt, fill=(18, 18, 18, 210))
            cd.text((17, 23), ch, font=fnt, fill=(28, 28, 28, 130))
            rot = rng.uniform(-6.5, 6.5)
            c_img = c_img.rotate(rot, resample=Image.BICUBIC, expand=False)
            # Přidáme drobnou zrnitost grafitu (tužky)
            ca = np.array(c_img)
            alpha = ca[:, :, 3].astype(np.float32)
            noise = np.random.default_rng(rng.randint(0, 99999)).uniform(0.70, 1.0, size=alpha.shape)
            ca[:, :, 3] = np.clip(alpha * noise, 0, 255).astype(np.uint8)
            c_img = Image.fromarray(ca)

            cy = 32 + rng.randint(-7, 7)
            layer.alpha_composite(c_img, (int(cx) - 14, cy))
            adv = ldraw.textlength(ch, font=fnt)
            cx += adv + rng.uniform(-1.5, 2.0)

        # Celkový lehký náklon řádku
        layer = layer.rotate(base_angle, resample=Image.BICUBIC, expand=True)
        # Škálujeme jemně jen na šířku pokud by řádek zasahoval do Sayori (max šířka 422 px), výšku necháme výraznou!
        bbox = layer.getbbox()
        if bbox:
            cropped = layer.crop(bbox)
            max_row_w = 422
            if cropped.width > max_row_w:
                scale_x = max_row_w / cropped.width
                scale_y = min(1.0, scale_x * 1.18)  # zachováme vyšší ručně psané tahy jako v originálu
                cropped = cropped.resize(
                    (int(cropped.width * scale_x), int(cropped.height * scale_y)),
                    Image.LANCZOS,
                )
            out.paste(cropped, (base_x, base_y), cropped)

    out.save(os.path.join(OUT_DIR, "poem_special1_de-de.png"))


def gen_poem_special2():
    """CAN YOU HEAR ME? -> SLYŠÍŠ MĚ?"""
    im = BLANK_PAPER.copy()
    draw = ImageDraw.Draw(im)
    font = ImageFont.truetype(F_ATWRITER, 26)
    text = "SLYŠÍŠ MĚ?"
    # Originál x=907..1139 (střed ~1023), y=403..421
    w = draw.textlength(text, font=font)
    draw.text((int(1023 - w / 2), 399), text, font=font, fill=INK)
    im.save(os.path.join(OUT_DIR, "poem_special2_de-de.png"))


def gen_poem_special3():
    """Začerněný text se skrytou zprávou 'nic není skutečné?'"""
    im = BLANK_PAPER.copy()
    draw = ImageDraw.Draw(im)
    font = ImageFont.truetype(F_ATWRITER, 22)

    # Struktura řádků odpovídající originálu: (y, celková délka pruhu v px, [(x_rel, odkrytý_text), ...])
    x0 = 430
    bar_h = 19
    # Skrytá zpráva: "n i c   n e n í   s k u t e č n é ?"
    lines = [
        # Odstavec 1 (8 řádků)
        (178, 1045, []),
        (205,  735, []),
        (232,  785, [(490, "n"), (698, "i"), (775, "c")]),
        (259,  958, []),
        (286,  755, [(248, "ne"), (735, "ní")]),
        (313,  958, []),
        (340,  972, [(960, "s")]),
        (367,  822, []),
        # Odstavec 2 (3 řádky)
        (417, 1045, []),
        (444,  788, []),
        (471,  848, []),
        # Odstavec 3 (2 řádky)
        (521, 1038, [(902, "ku")]),
        (548,  738, []),
        # Odstavec 4 (2 řádky)
        (598, 1045, []),
        (625,  660, [(0, "te")]),
        # Odstavec 5 (2 řádky)
        (675, 1045, []),
        (702,  638, [(138, "č")]),
        # Odstavec 6 (3 řádky)
        (752, 1045, []),
        (779,  678, [(188, "né")]),
        (806,  495, [(482, "?")]),
    ]

    for y, total_w, reveals in lines:
        cur_x = x0
        for rel_x, txt in reveals:
            rx = x0 + rel_x
            tw = int(math.ceil(draw.textlength(txt, font=font))) + 4
            if rx > cur_x + 4:
                draw.rectangle([cur_x, y, rx - 3, y + bar_h], fill=(8, 8, 8))
            # Malé písmenko přesně zarovnané na střed řádku
            draw.text((rx + 1, y - 3), txt, font=font, fill=(15, 15, 15))
            cur_x = rx + tw + 2
        if cur_x < x0 + total_w:
            draw.rectangle([cur_x, y, x0 + total_w, y + bar_h], fill=(8, 8, 8))

    im.save(os.path.join(OUT_DIR, "poem_special3_de-de.png"))


def gen_poem_special4():
    """Dopis o pořezání s černým cenzurním pruhem a originální krvavou skvrnou dole."""
    im = load_en("poem_special4")
    arr = np.array(im)
    # Vymažeme POUZE horní text (y=150..420), krvavá skvrna je od y=705 níže -> 100% nedotčená!
    arr[150:420, PAPER_X0:PAPER_X1] = BLANK_ARR[150:420, PAPER_X0:PAPER_X1]
    out = Image.fromarray(arr)
    draw = ImageDraw.Draw(out)
    font = ImageFont.truetype(F_ATWRITER, 27)

    x0 = 432
    y = 175
    lh = 44

    # Řádek 1
    draw.text((x0, y), "Dneska jsem si poprvé rozřízla kůži. Bylo to opojné. Myslím, že už", font=font, fill=INK)
    y += lh
    # Řádek 2 s černým cenzurním obdélníkem přes jméno
    part_a = "chápu, jak se "
    part_b = " cítí. Já ale mám být ta zodpovědná."
    draw.text((x0, y), part_a, font=font, fill=INK)
    ax = x0 + int(draw.textlength(part_a, font=font))
    bar_w = 100
    draw.rectangle([ax + 2, y + 4, ax + bar_w, y + 30], fill=(5, 5, 5))
    draw.text((ax + bar_w + 4, y), part_b, font=font, fill=INK)
    y += lh
    # Řádek 3 & 4
    draw.text((x0, y), "Takže si nemyslím, že bych to udělala znovu, leda že bych se", font=font, fill=INK)
    y += lh
    draw.text((x0, y), "rozhodla zabít.", font=font, fill=INK)
    y += int(lh * 1.7)
    draw.text((x0, y), "Dole jsem na památku té příležitosti něco zanechala.", font=font, fill=INK)

    out.save(os.path.join(OUT_DIR, "poem_special4_de-de.png"))


def gen_poem_special5():
    """5a (tečka) a 5b ('miluju tě') - šipka i tečka zůstávají 100% originální."""
    font = ImageFont.truetype(F_ATWRITER, 26)
    header = "ZÍREJ NA TEČKU A ODHALÍŠ SPECIÁLNÍ ZPRÁVU"

    # 5a
    im_a = load_en("poem_special5a")
    arr_a = np.array(im_a)
    arr_a[330:390, PAPER_X0:PAPER_X1] = BLANK_ARR[330:390, PAPER_X0:PAPER_X1]
    out_a = Image.fromarray(arr_a)
    da = ImageDraw.Draw(out_a)
    hw = da.textlength(header, font=font)
    # Vycentrujeme nad šipkou (originální text x=475..1159, střed ~817)
    hx = int(817 - hw / 2)
    hy = 346
    da.text((hx, hy), header, font=font, fill=INK)
    out_a.save(os.path.join(OUT_DIR, "poem_special5a_de-de.png"))

    # 5b
    im_b = load_en("poem_special5b")
    arr_b = np.array(im_b)
    arr_b[330:390, PAPER_X0:PAPER_X1] = BLANK_ARR[330:390, PAPER_X0:PAPER_X1]
    arr_b[540:595, 740:980] = BLANK_ARR[540:595, 740:980]
    out_b = Image.fromarray(arr_b)
    db = ImageDraw.Draw(out_b)
    db.text((hx, hy), header, font=font, fill=INK)
    msg = "miluju tě"
    mw = db.textlength(msg, font=font)
    # Zarovnané přesně na střed původního 'i love you' (x=785..928 -> střed 856)
    db.text((int(856 - mw / 2), 550), msg, font=font, fill=INK)
    out_b.save(os.path.join(OUT_DIR, "poem_special5b_de-de.png"))


def gen_poem_special6():
    """A Joke -> Vtip"""
    im = BLANK_PAPER.copy()
    draw = ImageDraw.Draw(im)
    font = ImageFont.truetype(F_ATWRITER, 26)
    x0 = 432
    draw.text((x0, 56), "Vtip", font=font, fill=INK)

    body = (
        "Vešel jednou muž do klubu.\n"
        "V tom klubu byla dívka, která ho měla moc ráda.\n"
        "Strávili spolu nějaký čas a pak ho měla ráda ještě víc.\n"
        "\n"
        "Jednoho dne si ta dívka uvědomila, že je do něj zamilovaná.\n"
        "Než mohlo dojít ke katastrofě, zasáhla do jejího programu třetí strana.\n"
        "\n"
        "Dívka se najednou začala za svou lásku nenávidět.\n"
        "Tenhle rozpor způsobil, že se scénář vykolejil.\n"
        "\n"
        "Vesmír se začal hroutit, ale ona se zabila právě včas."
    )
    draw_text_wrapped(draw, body, x0, 174, font, max_w=1070, line_h=40, para_gap=38)
    im.save(os.path.join(OUT_DIR, "poem_special6_de-de.png"))


def gen_poem_special8():
    """A Dream (přespání u kamaráda, hřebíky ze zdí)"""
    im = BLANK_PAPER.copy()
    draw = ImageDraw.Draw(im)
    font = ImageFont.truetype(F_ATWRITER, 26)
    x0 = 432
    draw.text((x0, 56), "Sen", font=font, fill=INK)

    body = (
        "Přespával jsem u kamaráda. Byli jsme tam čtyři.\n"
        "Usnul jsem, zatímco si ostatní povídali a koukali na televizi.\n"
        "\n"
        "Ve snu jsem byl pořád u kamaráda doma.\n"
        "Jediný rozdíl byl v tom, že ze zdí všude trčely hřebíky.\n"
        "A byl tam i někdo, koho jsem nepoznával.\n"
        "Ten neznámý člověk řekl vtip a všichni se rozesmáli.\n"
        "\n"
        "Probudil mě smích všech ostatních nad něčím, co zrovna běželo v televizi.\n"
        "Takže ten smích nebyl součástí snu. Byl to hluk, který mě probudil.\n"
        "\n"
        "Zajímalo by mě, kdo ten člověk byl a jak věděl, že má přesně v tu chvíli\n"
        "říct vtip."
    )
    draw_text_wrapped(draw, body, x0, 174, font, max_w=1070, line_h=40, para_gap=38)
    im.save(os.path.join(OUT_DIR, "poem_special8_de-de.png"))


def gen_poem_special9():
    """Things I Like About Papa -> Co mám na tátovi ráda"""
    im = BLANK_PAPER.copy()
    draw = ImageDraw.Draw(im)
    font = ImageFont.truetype(F_ATWRITER, 25)
    x0 = 432
    draw.text((x0, 54), "Co mám na tátovi ráda", font=font, fill=INK)

    lines = [
        "Mám ráda, když táta přijde domů brzy.",
        "Mám ráda, když mi táta uvaří večeři.",
        "Mám ráda, když mi táta dá kapesné.",
        "Mám ráda, když se mnou táta tráví čas.",
        "Mám ráda, když se mě táta ptá na kamarády.–––––––––––––––––––––––",
        "Mám ráda, když se mě táta na něco ptá.",
        "Mám ráda, když mi táta dá peníze na oběd.",
        "Mám ráda, když táta přijde domů před setměním.",
        "Mám ráda, když táta vaří.––––––––––––––––",
        "Mám ráda, když mi táta dopřeje soukromí.",
        "Mám ráda, když mi táta nemluví do toho, jak se oblékám.",
        "Mám ráda, když táta nekomentuje moje kamarády.",
        "Mám ráda, když táta nekomentuje moje koníčky.",
        "Mám ráda, když táta přijde domů",
        "a neprobudí mě.–––––––––––––––––––––––––––",
        "Mám ráda, když táta nechává doma jídlo.",
        "Mám ráda, když táta mluví potichu.",
        "Mám ráda, když táta nechává moje věci na pokoji.",
        "Mám ráda, když tátovi omylem vypadnou",
        "mince do gauče.",
        "Mám ráda, když je táta moc unavený, než aby si mě všímal.",
        "Mám ráda, když je táta moc unavený na cokoliv.––––––––––––––––––",
    ]
    y = 152
    lh = 33
    for ln in lines:
        draw.text((x0, y), ln, font=font, fill=INK)
        y += lh

    # Rozházený mrazivý závěr jako v originálu
    draw.text((x0,      y + 4),  "Mám",      font=font, fill=INK)
    draw.text((x0 + 135, y + 4), "ráda,",    font=font, fill=INK)
    draw.text((x0 + 275, y + 4), "když",     font=font, fill=INK)

    draw.text((x0 + 75,  y + 38), "je táta", font=font, fill=INK)
    draw.text((x0 + 245, y + 38), "moc",     font=font, fill=INK)
    draw.text((x0 + 385, y + 38), "unavený", font=font, fill=INK)

    draw.text((x0 + 50,  y + 72), "na",       font=font, fill=INK)
    draw.text((x0 + 255, y + 72), "cokoliv.", font=font, fill=INK)

    im.save(os.path.join(OUT_DIR, "poem_special9_de-de.png"))


def gen_poem_special10():
    """Terapie - druhý řádek záměrně přetéká přes pravý okraj papíru (uříznutý černým pruhem)."""
    im = BLANK_PAPER.copy()
    # Kreslíme jen na oblast papíru, aby pravý černý pruh (x >= 1560) text přesně usekl!
    paper = im.crop((PAPER_X0, 0, PAPER_X1, 1080))
    draw = ImageDraw.Draw(paper)
    font = ImageFont.truetype(F_ATWRITER, 26)

    x_local = 85  # x=445 v celém obrazu
    line1 = "Nedokážu se přesvědčit jít na terapii, když jsem nejšťastnější v životě."
    line2 = "Radši v tom budu pokračovat, dokud se neprozradím a někdo mě neodveze na pohotovost."
    draw.text((x_local, 456), line1, font=font, fill=INK)
    draw.text((x_local, 544), line2, font=font, fill=INK)

    im.paste(paper, (PAPER_X0, 0))
    im.save(os.path.join(OUT_DIR, "poem_special10_de-de.png"))


def gen_poem_special11():
    """A Dream (opuštěné skladiště, pád do vody v kovové nádrži)."""
    im = BLANK_PAPER.copy()
    draw = ImageDraw.Draw(im)
    font = ImageFont.truetype(F_ATWRITER, 26)
    x0 = 444
    draw.text((x0, 62), "Sen", font=font, fill=INK)

    body = (
        "Bloudil jsem v noci opuštěným skladištěm.\n"
        "Ztratil jsem se a hledal východ. Chtěl jsem se jen dostat domů.\n"
        "\n"
        "Dorazil jsem do obrovské prázdné místnosti, jejíž strop a stěny mizely\n"
        "v hluboké tmě.\n"
        "Zrychlil jsem krok, abych se rychle dostal na druhou stranu. Nebo ke zdi.\n"
        "K čemukoliv.\n"
        "\n"
        "Najednou jsem pod nohama neměl žádnou zem. Šlápl jsem do díry neurčité\n"
        "šířky.\n"
        "Padal jsem dobrých pět sekund, než jsem narazil do teplé vody.\n"
        "\n"
        "Zorientoval jsem se, kde je nahoře, a vyplaval na hladinu. Vzduch byl\n"
        "vlhký a zvuk mého šplouchání se nekonečně rozléhal.\n"
        "\n"
        "Můj zrak naprosto pohltila tma. Jednou rukou jsem nahmatal vlhkou\n"
        "kovovou stěnu nádrže.\n"
        "\n"
        "Plíce už se mi začínaly unavovat."
    )
    draw_text_wrapped(draw, body, x0, 186, font, max_w=1040, line_h=39, para_gap=32)
    im.save(os.path.join(OUT_DIR, "poem_special11_de-de.png"))


def gen_bsod():
    """Modrá obrazovka smrti DDLC_ESCAPE_PLAN_FAILED - autentický Windows 10 BSOD font (Segoe UI Semilight)."""
    im = load_en("bsod")
    arr = np.array(im)
    # Zjistíme přesnou barvu pozadí a přemažeme oblast pod ':(' (y=490..850)
    bg_color = tuple(int(c) for c in arr[50, 1800])  # [31, 105, 178]
    draw = ImageDraw.Draw(im)
    draw.rectangle([300, 490, 1750, 860], fill=bg_color)

    font_big = ImageFont.truetype(F_SEGOE_SEMILIGHT, 42)
    font_small = ImageFont.truetype(F_SEGOE_SEMILIGHT, 21)

    main_lines = [
        "V počítači došlo k problému a je třeba jej restartovat.",
        "Právě shromažďujeme určité informace o chybě a poté",
        "za vás počítač restartujeme.",
    ]
    y = 515
    for ln in main_lines:
        draw.text((366, y), ln, font=font_big, fill=(255, 255, 255))
        y += 58

    draw.text((366, y + 18), "Dokončeno 0 %", font=font_big, fill=(255, 255, 255))

    sub = "Pokud chcete vědět více, můžete tuto chybu později vyhledat online: DDLC_ESCAPE_PLAN_FAILED"
    draw.text((367, 792), sub, font=font_small, fill=(255, 255, 255))

    im.save(os.path.join(OUT_DIR, "bsod_de-de.png"))


def gen_poem_end():
    """Závěrečný dopis od Moniky v originálním českém Moničině písmu (m1.ttf)."""
    im = BLANK_PAPER.copy()
    draw = ImageDraw.Draw(im)
    font = ImageFont.truetype(F_MONIKA, 46)
    x0 = 428
    max_w = 1040
    lh = 54

    body = (
        "Toto je mé poslední sbohem Literárnímu klubu.\n"
        "\n"
        "Konečně to chápu. Literární klub je skutečně místem, kde nelze\n"
        "najít žádné štěstí. Až do samého konce dál vystavoval nevinné mysli\n"
        "děsivé realitě - realitě, kterou náš svět není stvořený pochopit.\n"
        "Nemohu dopustit, aby kdokoli z mých přátel prošel stejným pekelným\n"
        "procitnutím.\n"
        "\n"
        "Za ten čas, co to trvalo, ti chci poděkovat. Za to, že jsi splnil\n"
        "všechny mé sny. Za to, že jsi byl přítelem všem členkám klubu.\n"
        "\n"
        "A především ti děkuji za to, že jsi byl součástí mého Literárního klubu!"
    )
    end_y = draw_text_wrapped(draw, body, x0, 62, font, max_w=max_w, line_h=lh, para_gap=44)

    # Podpis vpravo dole
    sig1 = "S nekonečnou láskou,"
    sig2 = "Monika"
    r_edge = 1425
    sig_y = max(end_y + 55, 815)
    draw.text((int(r_edge - draw.textlength(sig1, font=font)), sig_y), sig1, font=font, fill=INK)
    draw.text((int(r_edge - draw.textlength(sig2, font=font)), sig_y + 54), sig2, font=font, fill=INK)

    im.save(os.path.join(OUT_DIR, "poem_end_de-de.png"))


def gen_poem_end_clearall():
    """Závěrečný dopis od Dana Salvata za 100 % dokončení (Segoe Script - nejbližší originálnímu kurzivnímu rukopisu)."""
    im = BLANK_PAPER.copy()
    draw = ImageDraw.Draw(im)
    font = ImageFont.truetype(F_SEGOE_SCRIPT, 26)
    x0 = 426
    max_w = 1045
    lh = 33

    body = (
        "Výjimečnému hráči, který získal tento speciální konec.\n"
        "\n"
        "Už roky mě fascinuje schopnost vizuálních novel – a her obecně – vyprávět "
        "příběhy způsoby, které tradiční média nedokážou. Doki Doki Literature Club "
        "je můj milostný dopis právě tomuhle.\n"
        "Hry jsou interaktivní umění. Některé ti dovolí prozkoumávat nové světy. Jiné "
        "prověří tvou mysl úplně novými způsoby. Některé ti dají pocit, že jsi hrdina "
        "nebo přítel, i když to v životě nemáš lehké. Některé hry jsou prostě jen čistá "
        "zábava – a i to je v pořádku. Každý má rád jiné druhy her. Lidé, kteří mají "
        "rádi seznamovací simulátory, mohou mít silnější empatii k fiktivním postavám, "
        "nebo v nich mohou prožívat pocity, které jim život nebyl dost laskavý nabídnout. "
        "Pokud se u toho baví, pak je to jediné, na čem záleží. A totéž platí pro "
        "střílečky, oddechovky, sandboxové hry – zkrátka cokoliv. Vkus je zkrátka vkus "
        "a právě naše rozdíly jsou důvodem, proč máme tak prosperující herní průmysl.\n"
        "Mými vlastními nejoblíbenějšími hrami byly vždycky ty, které bourají zajeté "
        "pořádky. I když to není mistrovské dílo, každá hra, která zkusí něco divoce "
        "odlišného, si může získat zvláštní místo v mém srdci. Cokoliv, co dál posouvá "
        "nekonečné hranice interaktivních médií.\n"
        "Vyjadřuji vděčnost všem, kteří si dali tu práci a dosáhli úplného dokončení. "
        "Doufám, že tě hraní bavilo stejně, jako mě bavilo hru tvořit.\n"
        "\n"
        "Děkuji ti, že jsi byl součástí mého Literárního klubu!"
    )
    end_y = draw_text_wrapped(draw, body, x0, 48, font, max_w=max_w, line_h=lh, para_gap=26)

    sig1 = "S láskou,"
    sig2 = "Dan Salvato"
    r_edge = 1420
    sig_y = min(max(end_y + 24, 920), 965)
    draw.text((int(r_edge - draw.textlength(sig1, font=font)), sig_y), sig1, font=font, fill=INK)
    draw.text((int(r_edge - draw.textlength(sig2, font=font)), sig_y + 36), sig2, font=font, fill=INK)

    im.save(os.path.join(OUT_DIR, "poem_end_clearall_de-de.png"))


def main():
    gens = [
        ("poem_special1", gen_poem_special1),
        ("poem_special2", gen_poem_special2),
        ("poem_special3", gen_poem_special3),
        ("poem_special4", gen_poem_special4),
        ("poem_special5a/5b", gen_poem_special5),
        ("poem_special6", gen_poem_special6),
        ("poem_special8", gen_poem_special8),
        ("poem_special9", gen_poem_special9),
        ("poem_special10", gen_poem_special10),
        ("poem_special11", gen_poem_special11),
        ("bsod", gen_bsod),
        ("poem_end", gen_poem_end),
        ("poem_end_clearall", gen_poem_end_clearall),
    ]
    for name, fn in gens:
        fn()
        print(f"OK: {name}")
    print(f"\nVygenerováno celkem {len(os.listdir(OUT_DIR))} obrázků v {OUT_DIR}")


if __name__ == "__main__":
    main()
