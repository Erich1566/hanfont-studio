"""Draw print proofs directly from the compiled TTFs. System face for labels only."""
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

from hanfont.compose import RECIPES

PAPER, INK, RULE = "#fbf8f0", "#19292a", "#d6d2c5"
RED, MUTED, GREEN = "#ad3926", "#686c64", "#11665e"
FACES = dict(songti="宋体", heiti="黑体", yuanti="圆体", fangsong="仿宋",
             kaishu="楷意", diaoban="雕版")


def render_sheets(out, fonts, label_font, index):
    @lru_cache(maxsize=48)
    def face(path, size, face_index=0):
        return ImageFont.truetype(str(path), size, index=face_index, layout_engine=ImageFont.Layout.BASIC)

    def label(x, y, value, size=24, color=MUTED, anchor="lm"):
        draw.text((x, y), value, fill=color, font=face(label_font, size, index), anchor=anchor)

    def header(number, title, note):
        draw.rectangle((60, 44, 132, 116), fill=RED)
        label(96, 78, "校", 48, PAPER, "mm")
        label(160, 78, title, 43, INK)
        label(1618, 65, "HANFONT   /   PROOF   " + number, 23, GREEN, "rm")
        label(1618, 103, note, 21, MUTED, "rm")
        draw.line((60, 150, 1620, 150), INK, 2)

    def glyph(x, y, c, size, preset="songti", phase="after"):
        if c not in RECIPES:
            raise ValueError(c)
        f = face(fonts[phase, preset], size)
        draw.text((x - size // 2, y + round(.38 * size)), c, font=f, anchor="ls", fill=INK)

    def footer(y, left, right):
        draw.line((60, y, 1620, y), INK, 2)
        label(60, y + 43, left, 23, INK)
        label(1620, y + 43, right, 22, RED, "rm")

    im = Image.new("RGB", (1680, 922), PAPER)
    draw = ImageDraw.Draw(im)
    header("01", "汉造字   /   部件修形对照", "宋体     ·     TTF  /  FreeType     ·     160 px")
    for i, (c, note) in enumerate(zip("湖肝朋岩品晶森",
                                     ("右月收钩", "左月撇脚", "双月错落", "山石留隙", "三口间距", "日冠收窄", "木旁落点"))):
        x = 340 + i * 196
        label(x, 205, note, 25, GREEN, "mm")
        for phase, y in (("before", 338), ("after", 548)):
            glyph(x, y, c, 160, phase=phase)
    draw.line((60, 442, 1620, 442), RULE, 2)
    for y, name, sub, color in [(338, "原版", "4bb8db6", MUTED), (548, "修形", "LOCAL", RED)]:
        label(68, y - 24, name, 39, color)
        label(68, y + 26, sub, 21, color)
    draw.line((60, 664, 1620, 664), RULE, 2)
    for x, size in ((68, 24), (510, 48), (1040, 96)):
        label(x, 741, f"{size} px", 23, MUTED)
        for i, c in enumerate("朋肝肚肤湖"):
            glyph(x + 126 + i * (size + 4), 741, c, size)
    footer(826, "下排为修形后的小字号实渲。请按原图比例查看钩锋与内白。", "试拼 100 字    /    待人工校对")
    im.save(out / "compare.png")

    for phase, caption in (("after", "修形"), ("before", "原版")):
        im = Image.new("RGB", (1680, 1980), PAPER)
        draw = ImageDraw.Draw(im)
        header("02", "汉造字   /   百字通览", f"宋体     ·     {caption}     ·     128 px")
        for i, c in enumerate(RECIPES):
            x, y = 138 + 156 * (i % 10), 248 + 170 * (i // 10)
            glyph(x, y, c, 128, phase=phase)
            label(x, y + 74, f"U+{ord(c):04X}", 17, MUTED, "mm")
            if i % 10 == 9 and i < 90:
                draw.line((60, y + 94, 1620, y + 94), RULE)
        footer(1888, "按配方顺序排印    /    左右 60     上下 25     左中右 4     上中下 4     全包围 7", "试拼字集    /    " + caption)
        im.save(out / f"trial-{phase}.png")

    im = Image.new("RGB", (1680, 1340), PAPER)
    draw = ImageDraw.Draw(im)
    header("03", "汉造字   /   六体同字", "修形     ·     TTF  /  FreeType     ·     144 px")
    for row, (preset, name) in enumerate(FACES.items()):
        y = 248 + row * 180
        label(68, y - 20, name, 36, GREEN)
        label(68, y + 25, preset.upper(), 20)
        for col, c in enumerate("湖朋森品岩意回宋"):
            glyph(313 + col * 164, y, c, 144, preset)
        if row < 5:
            draw.line((60, y + 90, 1620, y + 90), RULE)
    footer(1244, "同一套骨架切换六种预设。留意黑体封口、雕版转角与三层结构的内白。", "跨字风复核    /    8 × 6")
    im.save(out / "six.png")
