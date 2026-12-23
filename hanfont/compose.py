"""Hand-authored IDS subset. All geometry is local to this project, Y down."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass

from hanfont.library import STARTER_GLYPHS, _d, _h, _hz, _hzg, _n, _p, _s, _sg, _t
from hanfont.project import GlyphRecord

# Each token starts with the target character, followed by a prefix expression.
_SAMPLE = """
休⿰亻木 体⿰亻本 仁⿰亻二 什⿰亻十 伙⿰亻火 住⿰亻主 们⿰亻门 估⿰亻古 位⿰亻立 付⿰亻寸
江⿰氵工 汪⿰氵王 沐⿰氵木 泊⿰氵白 油⿰氵由 没⿰氵殳 注⿰氵主 泪⿰氵目 汀⿰氵丁 汗⿰氵干
打⿰扌丁 拍⿰扌白 扛⿰扌工 扣⿰扌口 抽⿰扌由 技⿰扌支 扶⿰扌夫 抖⿰扌斗 挂⿰扌⿱土土 拼⿰扌并
订⿰讠丁 认⿰讠人 讨⿰讠寸 讲⿰讠井 让⿰讠上 证⿰讠正 话⿰讠舌 评⿰讠平 诗⿰讠⿱土寸 访⿰讠方
叶⿰口十 吐⿰口土 唱⿰口⿱日日 吓⿰口下 咕⿰口古 哇⿰口⿱土土 时⿰日寸 暗⿰日⿱立日 旺⿰日王 映⿰日央
村⿰木寸 杜⿰木土 相⿰木目 枝⿰木支 枯⿰木古 杯⿰木不 朋⿰月月 肝⿰月干 肚⿰月土 肤⿰月夫
昌⿱日日 炎⿱火火 思⿱田心 早⿱日十 音⿱立日 旦⿱日一 杏⿱木口 呆⿱口木 尖⿱小大 尘⿱小土
宋⿱宀木 宁⿱宀丁 守⿱宀寸 宝⿱宀玉 宗⿱宀示 苗⿱艹田 苦⿱艹古 苹⿱艹平 英⿱艹央 芳⿱艹方
森⿱木⿰木木 品⿱口⿰口口 晶⿱日⿰日日 众⿱人⿰人人 岩⿱山石
湖⿲氵古月 淋⿲氵木木 湘⿲氵木目 树⿲木又寸
章⿳立日十 意⿳立日心 草⿳艹日十 莫⿳艹日大
回⿴囗口 因⿴囗大 困⿴囗木 囚⿴囗人 围⿴囗韦 团⿴囗才 固⿴囗古
"""
RECIPES = {item[0]: item[1:] for item in _SAMPLE.split()}
ARITY = {"⿰": 2, "⿱": 2, "⿲": 3, "⿳": 3, "⿴": 2}
POINTS = ("p0", "p1", "p2", "c0", "c1", "c2", "hook", "foot")


@dataclass
class Component:
    strokes: list[dict]
    role: str = "body"
    width: float = 1.0  # relative demand when sharing a row
    height: float = 1.0  # relative demand when sharing a column
    # Fractional placement along the free axis in a row / column.
    vertical: tuple = (0, 1)
    horizontal: tuple = (0, 1)
    left_variant: str | None = None


def _fit(strokes, box, weight=1):
    """Fit skeleton bounds independently on each axis, centering flat strokes."""
    anchors = [s[k] for s in strokes for k in ("p0", "p1", "p2", "hook", "foot") if k in s]
    xs, ys = zip(*anchors)
    x, y, right, bottom = box

    def axis(values, start, end):
        lo, hi = min(values), max(values)
        if hi == lo:
            return lambda v: (start + end) / 2
        return lambda v: round(start + (v - lo) * (end - start) / (hi - lo), 2)

    tx, ty = axis(xs, x, right), axis(ys, y, bottom)
    result = deepcopy(strokes)
    for s in result:
        for key in POINTS:
            if key in s:
                a, b = s[key]
                s[key] = [tx(a), ty(b)]
        s["weight"] = round(s.get("weight", 1) * weight, 4)
    return result


def _seed(char):
    return deepcopy(STARTER_GLYPHS[char]["strokes"])


def _components():
    parts = {c: Component(_seed(c)) for c in "一二十土下上大工王月日人山木心火"}
    parts["氵"] = Component(_seed("汉")[:3], "left", .34, vertical=(.04, .94))
    parts["讠"] = Component(_seed("设")[:3], "left", .48, vertical=(.04, .91))
    parts["宀"] = Component(_seed("字")[:3], "top", height=.39)
    parts["艹"] = Component(_seed("艺")[:3], "top", height=.32)
    parts["立"] = Component(_seed("韵")[:5], height=.92)
    parts["殳"] = Component(_seed("设")[3:])
    parts["又"] = Component(_seed("汉")[3:], vertical=(.18, .92))
    parts["玉"] = Component(_seed("国")[2:-1])
    frame = _seed("国")[:2] + _seed("国")[-1:]
    parts["囗"] = Component(frame, "frame")
    parts["口"] = Component(frame, width=.66, height=.67, vertical=(.22, .73), horizontal=(.16, .84))
    parts["日"] = Component(_seed("日"), width=.76, vertical=(.11, .83), horizontal=(.12, .88))
    parts["木"].left_variant = "木旁"
    parts["木旁"] = Component(_seed("林")[:4], "left", .74)
    parts["亻"] = Component([_p(300, 80, 220, 310, 70, 480), _s(181, 303, 181, 910)], "left", .42)
    parts["扌"] = Component([_h(90, 300, 420), _sg(255, 90, 255, 900, 145, 850),
                            _t(80, 650, 425, 480)], "left", .55)

    def add(char, *strokes, **layout):
        parts[char] = Component(list(strokes), **layout)

    def inset(char, *box):
        return _fit(parts[char].strokes, box)

    add("田", *frame[:2], _h(170, 500, 830, serif=False), _s(500, 155, 500, 855), frame[-1])
    add("由", *frame[:2], _h(170, 500, 830, serif=False), _s(500, -40, 500, 855), frame[-1])
    add("目", *frame[:2], _h(170, 385, 830, serif=False), _h(170, 620, 830, serif=False), frame[-1],
        width=.84, vertical=(.06, .95))
    add("白", _p(455, -25, 410, 65, 350, 155), *frame[:2], _h(170, 500, 830, serif=False), frame[-1])
    add("本", *_seed("木"), _h(305, 705, 695))
    add("主", _d(420, 10, 555, 145), *_seed("王"))
    add("门", _d(190, 65, 335, 200), _s(155, 270, 155, 910),
        _hzg(400, 165, 840, 165, 840, 900, 675, 840))
    add("古", _h(80, 300, 920), _s(500, 75, 500, 510), *inset("口", 225, 510, 775, 900))
    add("丁", _h(100, 150, 900), _sg(545, 150, 545, 890, 325, 795))
    add("寸", _h(80, 325, 920), _sg(680, 75, 680, 900, 505, 825), _d(235, 455, 405, 655))
    add("干", _h(170, 140, 830), _h(70, 450, 930), _s(500, 140, 500, 910))
    add("支", _h(120, 245, 880), _s(500, 60, 500, 435), *inset("又", 80, 435, 920, 895))
    add("夫", _h(175, 260, 825), _h(70, 490, 930), _p(500, 75, 530, 675, 80, 920),
        _n(510, 490, 670, 780, 880, 895))
    add("斗", _d(240, 100, 425, 225), _d(150, 330, 350, 450), _h(60, 660, 930, 520),
        _s(650, 50, 650, 930))
    legs = [_p(350, 260, 365, 740, 135, 900), _s(665, 260, 665, 920)]
    add("并", _d(260, 60, 375, 220), _p(745, 45, 710, 145, 620, 250),
        _h(130, 260, 870), _h(65, 565, 935), *legs)
    add("井", _h(130, 280, 870), _h(65, 570, 935), _p(350, 70, 365, 740, 135, 900),
        _s(665, 70, 665, 920))
    add("正", _h(135, 130, 865), _s(500, 130, 500, 865), _h(500, 460, 825),
        _s(225, 365, 225, 865), _h(65, 865, 935))
    add("舌", _p(805, 70, 500, 165, 155, 185), _h(65, 345, 935), _s(500, 145, 500, 540),
        *inset("口", 220, 540, 780, 905))
    add("平", _h(120, 115, 880), _d(185, 215, 320, 415), _p(845, 200, 795, 310, 670, 440),
        _h(65, 530, 935), _s(500, 115, 500, 925))
    add("方", _d(430, 55, 555, 200), _h(75, 265, 925),
        _hzg(390, 470, 785, 470, 715, 880, 565, 820), _p(405, 265, 380, 715, 95, 910))
    add("央", _s(245, 230, 245, 530), _hz(245, 230, 755, 230, 755, 530),
        _h(65, 530, 935), _p(500, 60, 535, 740, 90, 915), _n(510, 530, 665, 790, 875, 895))
    add("不", _h(110, 120, 890), _p(620, 120, 435, 490, 65, 655),
        _s(500, 330, 500, 920), _d(600, 385, 915, 650))
    add("小", _s(500, 75, 500, 540), _p(285, 205, 240, 350, 80, 480),
        _d(680, 200, 915, 460), role="top", height=.74, horizontal=(.06, .94))
    add("示", _h(200, 105, 800), _h(80, 350, 920), _sg(500, 350, 500, 910, 365, 850),
        _p(285, 510, 220, 675, 65, 800), _d(685, 510, 915, 780))
    add("石", _h(90, 115, 910), _p(420, 115, 320, 495, 55, 665),
        *inset("口", 300, 435, 820, 905))
    add("韦", _h(105, 205, 895), _h(160, 390, 840),
        _hzg(70, 575, 905, 575, 880, 805, 735, 755), _s(500, 50, 500, 950))
    add("才", _h(70, 315, 930), _sg(665, 55, 665, 915, 490, 850),
        _p(645, 330, 420, 630, 70, 810))
    # Meet the curved left sweep at the fork, especially in flattened stacks.
    parts["火"].strokes[-1]["p0"] = [415, 470]
    parts["人"].strokes[-1]["p0"] = [425, 360]
    parts["一"].height = .04
    parts["心"].height = .73
    parts["山"].height = .62
    parts["二"].vertical = (.22, .8)
    parts["工"].vertical = (.13, .88)
    return parts


def _slice(box, axis, start, end):
    result = list(box)
    span = box[axis + 2] - box[axis]
    result[axis] = box[axis] + start * span
    result[axis + 2] = box[axis] + end * span
    return result


class Composer:
    """An independent registry. Expressions use single-codepoint component keys."""

    def __init__(self):
        self.parts = _components()

    def register(self, key: str, component: Component):
        if len(key) != 1 or "⿰" <= key <= "⿿":
            raise ValueError("Expected one component character")
        if not component.strokes or component.width <= 0 or component.height <= 0:
            raise ValueError("Expected strokes and positive layout weights")
        if component.left_variant and component.left_variant not in self.parts:
            raise ValueError("Unknown left variant")
        for start, end in (component.vertical, component.horizontal):
            if not 0 <= start < end <= 1:
                raise ValueError("Expected increasing fractional placement in [0, 1]")
        if any("p0" not in s or "p1" not in s for s in component.strokes):
            raise ValueError("Expected parametric strokes with p0 and p1")
        self.parts[key] = deepcopy(component)

    def compose(self, char: str, ids: str | None = None) -> GlyphRecord:
        if len(char) != 1:
            raise ValueError("Expected one target character")
        if ids is None:
            if char not in RECIPES:
                raise ValueError(f"No recipe for {char}")
            ids = RECIPES[char]
        tokens = iter(ids)

        def parse():
            token = next(tokens, None)
            if token is None:
                raise ValueError("Missing IDS operand")
            if token in ARITY:
                return token, [parse() for _ in range(ARITY[token])]
            if "⿰" <= token <= "⿿":
                raise ValueError(f"Unsupported structure {token}")
            if token not in self.parts:
                raise ValueError(f"Unknown component {token}")
            return token, []

        tree = parse()
        if next(tokens, None) is not None:
            raise ValueError("Extra IDS operand")
        strokes = self._layout(tree, (100, 105, 900, 895))
        return GlyphRecord(char, ord(char), strokes=strokes, tags=["cjk", "composed", ids])

    def _layout(self, node, box):
        key, children = node
        if not children:
            # Narrow slots need lighter terminals even in low stroke-count glyphs.
            span = min(box[2] - box[0], box[3] - box[1])
            return _fit(self.parts[key].strokes, box, min(1, .76 + span / 2100))
        if key == "⿴":
            outer, inner = children
            if outer[1] or self.parts[outer[0]].role != "frame":
                raise ValueError("Expected enclosing frame")
            border = self._layout(outer, _slice(box, 0, .06, .94))
            inset = .24 if inner[0] == "口" else .17
            content = self._layout(inner, _slice(_slice(box, 0, .22, .78), 1, inset, .96 - inset))
            return border[:-1] + content + border[-1:]

        axis = 0 if key in "⿰⿲" else 1
        n = len(children)
        if axis == 0:
            children = list(children)
            for i, (name, sub) in enumerate(children[:-1]):
                if not sub and self.parts[name].left_variant:
                    children[i] = (self.parts[name].left_variant, [])
        parts = [self.parts.get(c) for c, _ in children]
        weights = [(p.width if axis == 0 else p.height) if p else 1.32 for p in parts]
        if n == 2 and axis == 0 and children[0] != children[1]:
            weights[0] *= .88
        # Preserve a physical gap in nested boxes, capped for very small slots.
        gap = min(.16, (105 if axis == 0 else 86) / (box[axis + 2] - box[axis]))
        if axis == 0 and parts[0] and parts[0].role == "left":
            gap *= .94
        if key == "⿰" and children[0] == children[1]:
            gap = .14
        if axis == 0 and n == 3:
            gap = .102
        if axis == 0 and children[0][0] in ("亻", "讠"):
            gap = .072
        if axis == 1 and children[0] == children[1]:
            weights[0] *= .89
        scale = (1 - gap * (n - 1)) / sum(weights)
        pos = 0
        strokes = []
        for child, part, demand in zip(children, parts, weights):
            end = pos + demand * scale
            slot = _slice(box, axis, pos, end)
            if part:
                limits = part.vertical if axis == 0 else part.horizontal
                if axis == 0 and child[0] == "口" and pos > 0:
                    limits = (.16, .81)
                if axis == 0 and box[3] - box[1] < 500:
                    limits = (.04, .98)
                if axis == 1 and child[0] == "十":
                    limits = (.035, .965)
                slot = _slice(slot, 1 - axis, *limits)
            if axis == 1 and pos == 0 and children[0] == children[1]:
                slot = _slice(slot, 0, .07, .93)
            strokes.extend(self._layout(child, slot))
            pos = end + gap
        return strokes


_DEFAULT = Composer()


def compose(char: str, ids: str | None = None) -> GlyphRecord:
    """Compose one editable glyph using a trial recipe or explicit prefix IDS."""
    return _DEFAULT.compose(char, ids)
