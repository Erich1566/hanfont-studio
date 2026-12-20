"""Built-in starter Chinese character library in clean minimal stroke-skeleton format.

All coordinates live on a 1000x1000 top-down Chinese typography grid (米字格).
Skeletons are intentionally style-neutral (minimal 2–3 nodes per stroke) so each
preset (宋体 / 黑体 / 圆体 / 仿宋 / 楷意 / 雕版) expresses its authentic geometry
through orthogonal style tokens without hardcoded arch/shoulder artifacts.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, List

from hanfont.project import GlyphRecord


def _h(x0: float, y0: float, x1: float, y1: float | None = None, weight: float = 1.0, serif: bool = True) -> Dict[str, Any]:
    return {
        "type": "heng",
        "p0": [x0, y0],
        "p1": [x1, y0 if y1 is None else y1],
        "weight": weight,
        "serif": serif,
    }


def _s(x0: float, y0: float, x1: float | None = None, y1: float = 880, weight: float = 1.0, end: str = "chuilu") -> Dict[str, Any]:
    return {
        "type": "shu",
        "p0": [x0, y0],
        "p1": [x0 if x1 is None else x1, y1],
        "weight": weight,
        "end": end,
    }


def _p(x0: float, y0: float, cx: float, cy: float, x1: float, y1: float, weight: float = 1.0) -> Dict[str, Any]:
    return {
        "type": "pie",
        "p0": [x0, y0],
        "c1": [cx, cy],
        "p1": [x1, y1],
        "weight": weight,
    }


def _n(x0: float, y0: float, cx: float, cy: float, x1: float, y1: float, weight: float = 1.0) -> Dict[str, Any]:
    footx = x1 + max(28.0, (x1 - cx) * 0.20)
    footy = y1 - 6.0
    return {
        "type": "na",
        "p0": [x0, y0],
        "c1": [cx, cy],
        "p1": [x1, y1],
        "foot": [round(footx, 1), round(footy, 1)],
        "weight": weight,
    }


def _d(x0: float, y0: float, x1: float, y1: float, weight: float = 1.0) -> Dict[str, Any]:
    return {"type": "dian", "p0": [x0, y0], "p1": [x1, y1], "weight": weight}


def _t(x0: float, y0: float, x1: float, y1: float, weight: float = 1.0) -> Dict[str, Any]:
    return {"type": "ti", "p0": [x0, y0], "p1": [x1, y1], "weight": weight}


def _hz(x0: float, y0: float, x1: float, y1: float, x2: float, y2: float, weight: float = 1.0) -> Dict[str, Any]:
    return {
        "type": "hengzhe",
        "p0": [x0, y0],
        "p1": [x1, y1],
        "p2": [x2, y2],
        "weight": weight,
    }


def _sz(x0: float, y0: float, x1: float, y1: float, x2: float, y2: float, weight: float = 1.0) -> Dict[str, Any]:
    return {
        "type": "shuzhe",
        "p0": [x0, y0],
        "p1": [x1, y1],
        "p2": [x2, y2],
        "weight": weight,
    }


def _sg(x0: float, y0: float, x1: float, y1: float, hx: float, hy: float, weight: float = 1.0) -> Dict[str, Any]:
    return {
        "type": "shugou",
        "p0": [x0, y0],
        "p1": [x1, y1],
        "hook": [hx, hy],
        "weight": weight,
    }


def _hg(x0: float, y0: float, x1: float, y1: float, hx: float, hy: float, weight: float = 1.0) -> Dict[str, Any]:
    return {
        "type": "henggou",
        "p0": [x0, y0],
        "p1": [x1, y1],
        "hook": [hx, hy],
        "weight": weight,
    }


def _hzg(x0: float, y0: float, x1: float, y1: float, x2: float, y2: float, hx: float, hy: float, weight: float = 1.0) -> Dict[str, Any]:
    return {
        "type": "hengzhegou",
        "p0": [x0, y0],
        "p1": [x1, y1],
        "p2": [x2, y2],
        "hook": [hx, hy],
        "weight": weight,
    }


def _swg(x0: float, y0: float, x1: float, y1: float, x2: float, y2: float, hx: float, hy: float, weight: float = 1.0) -> Dict[str, Any]:
    return {
        "type": "shuwangou",
        "p0": [x0, y0],
        "p1": [x1, y1],
        "p2": [x2, y2],
        "hook": [hx, hy],
        "weight": weight,
    }


def _xg(x0: float, y0: float, cx: float, cy: float, x1: float, y1: float, hx: float, hy: float, weight: float = 1.0) -> Dict[str, Any]:
    return {
        "type": "xiegou",
        "p0": [x0, y0],
        "c1": [cx, cy],
        "p1": [x1, y1],
        "hook": [hx, hy],
        "weight": weight,
    }


STARTER_GLYPHS: Dict[str, Dict[str, Any]] = {
    " ": {"advance_width": 500, "strokes": [], "tags": ["space"]},
    "一": {"strokes": [_h(110, 500, 890)], "tags": ["basic", "cjk"]},
    "二": {"strokes": [_h(220, 290, 780), _h(110, 740, 890)], "tags": ["basic", "cjk"]},
    "三": {"strokes": [_h(200, 210, 800), _h(245, 495, 755), _h(110, 795, 890)], "tags": ["basic", "cjk"]},
    "十": {"strokes": [_h(120, 445, 880), _s(500, 110, 500, 900, end="xuanzhen")], "tags": ["basic", "cjk"]},
    "土": {"strokes": [_h(220, 470, 780), _s(500, 120, 500, 820), _h(120, 820, 880)], "tags": ["basic", "cjk"]},
    "王": {"strokes": [_h(190, 200, 810), _h(240, 500, 760), _s(500, 200, 500, 825), _h(120, 825, 880)], "tags": ["basic", "cjk"]},
    "工": {"strokes": [_h(180, 220, 820), _s(500, 220, 500, 810), _h(120, 810, 880)], "tags": ["basic", "cjk"]},
    "上": {"strokes": [_s(485, 130, 485, 820), _h(485, 460, 800), _h(120, 820, 880)], "tags": ["basic", "cjk"]},
    "下": {"strokes": [_h(120, 195, 880), _s(490, 195, 490, 890, end="chuilu"), _d(545, 395, 765, 545)], "tags": ["basic", "cjk"]},
    "中": {
        "strokes": [
            _s(210, 315, 210, 650, weight=0.92),
            _hz(210, 315, 790, 315, 790, 645, weight=0.92),
            _h(215, 620, 785, weight=0.90, serif=False),
            _s(500, 100, 500, 910, end="xuanzhen"),
        ],
        "tags": ["basic", "cjk"],
    },
    "人": {
        "strokes": [
            _p(505, 130, 430, 520, 125, 875),
            _n(485, 365, 615, 640, 870, 865),
        ],
        "tags": ["basic", "cjk"],
    },
    "大": {
        "strokes": [
            _h(140, 410, 860),
            _p(500, 120, 460, 560, 130, 880),
            _n(500, 420, 640, 680, 870, 870),
        ],
        "tags": ["basic", "cjk"],
    },
    "天": {
        "strokes": [
            _h(210, 225, 790),
            _h(140, 470, 860),
            _p(500, 225, 465, 600, 135, 885),
            _n(500, 475, 650, 700, 870, 870),
        ],
        "tags": ["basic", "cjk"],
    },
    "木": {
        "strokes": [
            _h(145, 365, 855),
            _s(500, 110, 500, 900),
            _p(490, 375, 365, 595, 135, 815),
            _n(510, 375, 650, 605, 865, 805),
        ],
        "tags": ["nature", "cjk"],
    },
    "林": {
        "strokes": [
            _h(115, 365, 445, weight=0.84),
            _s(295, 130, 295, 885, weight=0.86),
            _p(290, 375, 220, 560, 108, 775, weight=0.84),
            _d(325, 455, 440, 590, weight=0.82),
            _h(525, 355, 890, weight=0.86),
            _s(685, 115, 685, 895, weight=0.88),
            _p(680, 365, 595, 580, 445, 815, weight=0.84),
            _n(695, 375, 775, 610, 895, 820, weight=0.86),
        ],
        "tags": ["nature", "cjk"],
    },
    "日": {
        "strokes": [
            _s(255, 180, 255, 845, weight=0.94),
            _hz(255, 180, 745, 180, 745, 845, weight=0.94),
            _h(265, 495, 735, weight=0.86, serif=False),
            _h(265, 818, 735, weight=0.90, serif=False),
        ],
        "tags": ["nature", "cjk"],
    },
    "月": {
        "strokes": [
            _p(310, 165, 305, 560, 185, 885, weight=0.94),
            _hzg(310, 165, 735, 165, 735, 855, 635, 805, weight=0.94),
            _h(315, 410, 725, weight=0.84, serif=False),
            _h(300, 615, 725, weight=0.84, serif=False),
        ],
        "tags": ["nature", "cjk"],
    },
    "明": {
        "strokes": [
            # 日 (left)
            _s(155, 225, 155, 760, weight=0.84),
            _hz(155, 225, 415, 225, 415, 760, weight=0.84),
            _h(168, 480, 402, weight=0.78, serif=False),
            _h(168, 735, 402, weight=0.80, serif=False),
            # 月 (right)
            _p(550, 160, 545, 560, 435, 880, weight=0.88),
            _hzg(550, 160, 850, 160, 850, 865, 760, 815, weight=0.88),
            _h(558, 405, 838, weight=0.78, serif=False),
            _h(545, 610, 838, weight=0.78, serif=False),
        ],
        "tags": ["nature", "cjk"],
    },
    "山": {
        "strokes": [
            _s(500, 130, 500, 820),
            _sz(200, 390, 200, 825, 810, 825, weight=0.95),
            _s(810, 370, 810, 875, weight=0.95),
        ],
        "tags": ["nature", "cjk"],
    },
    "水": {
        "strokes": [
            _sg(500, 115, 500, 875, 390, 815),
            _h(145, 435, 395, weight=0.88, serif=False),
            _p(395, 435, 310, 645, 125, 825, weight=0.90),
            _p(815, 285, 705, 405, 565, 515, weight=0.86),
            _n(520, 445, 665, 675, 870, 840, weight=0.94),
        ],
        "tags": ["nature", "cjk"],
    },
    "火": {
        "strokes": [
            _d(210, 330, 285, 515, weight=0.90),
            _p(810, 285, 730, 410, 625, 515, weight=0.88),
            _p(500, 120, 485, 580, 145, 885),
            _n(500, 480, 635, 710, 870, 870),
        ],
        "tags": ["nature", "cjk"],
    },
    "文": {
        "strokes": [
            _d(460, 120, 545, 245, weight=0.95),
            _h(135, 310, 865),
            _p(665, 320, 565, 625, 155, 880),
            _n(295, 345, 505, 665, 870, 870),
        ],
        "tags": ["culture", "cjk"],
    },
    "心": {
        "strokes": [
            _d(185, 455, 125, 695, weight=0.92),
            _xg(310, 415, 395, 805, 745, 785, 765, 650, weight=0.95),
            _d(465, 225, 585, 385, weight=0.95),
            _d(765, 395, 885, 615, weight=0.95),
        ],
        "tags": ["culture", "cjk"],
    },
    "永": {
        # Authentic 5-stroke 永 (侧点 + 横折钩 + 横撇 + 啄撇 + 磔捺)
        "strokes": [
            _d(445, 110, 545, 220, weight=0.95),
            _hzg(300, 315, 515, 315, 515, 875, 405, 810, weight=0.96),
            _h(165, 515, 395, weight=0.88, serif=False),
            _p(395, 515, 315, 680, 130, 835, weight=0.88),
            _p(805, 360, 710, 450, 575, 545, weight=0.85),
            _n(525, 465, 660, 680, 875, 845, weight=0.95),
        ],
        "tags": ["calligraphy", "cjk"],
    },
    "汉": {
        "strokes": [
            _d(170, 175, 285, 280, weight=0.85),
            _d(135, 415, 255, 510, weight=0.85),
            _t(150, 815, 290, 615, weight=0.88),
            _h(395, 245, 810, weight=0.92),
            _p(800, 255, 685, 595, 335, 875, weight=0.94),
            _n(430, 315, 585, 630, 875, 865, weight=0.94),
        ],
        "tags": ["brand", "cjk"],
    },
    "字": {
        "strokes": [
            _d(465, 105, 540, 205, weight=0.90),
            _d(185, 225, 150, 375, weight=0.85),
            _hg(185, 245, 845, 245, 775, 355, weight=0.92),
            _h(280, 410, 720, weight=0.88),
            _p(710, 415, 625, 485, 520, 545, weight=0.85),
            _sg(510, 535, 510, 880, 405, 825, weight=0.94),
            _h(140, 635, 865, weight=0.92),
        ],
        "tags": ["brand", "cjk"],
    },
    "造": {
        "strokes": [
            # 告 (right-top, cleanly spaced above 辶)
            _p(495, 155, 460, 255, 405, 350, weight=0.80),
            _h(465, 255, 835, weight=0.82),
            _s(635, 110, 635, 420, weight=0.84),
            _h(385, 420, 880, weight=0.82),
            _s(465, 515, 465, 735, weight=0.80),
            _hz(465, 515, 805, 515, 805, 735, weight=0.80),
            _h(475, 718, 795, weight=0.78, serif=False),
            # 辶 (left-bottom)
            _d(165, 165, 275, 280, weight=0.86),
            _hz(125, 465, 260, 465, 235, 755, weight=0.84),
            _n(125, 785, 430, 855, 885, 865, weight=0.90),
        ],
        "tags": ["brand", "cjk"],
    },
    "设": {
        "strokes": [
            # 讠
            _d(195, 160, 295, 280, weight=0.84),
            _hz(125, 425, 265, 425, 265, 780, weight=0.84),
            _t(262, 772, 390, 660, weight=0.82),
            # 殳
            _p(510, 170, 505, 330, 425, 445, weight=0.84),
            _hz(510, 170, 735, 170, 735, 365, weight=0.84),
            _h(735, 365, 865, weight=0.84),
            _h(435, 515, 795, weight=0.86),
            _p(785, 520, 670, 710, 385, 880, weight=0.86),
            _n(475, 550, 625, 735, 880, 870, weight=0.86),
        ],
        "tags": ["brand", "cjk"],
    },
    "计": {
        "strokes": [
            _d(205, 165, 315, 290, weight=0.86),
            _hz(130, 435, 285, 435, 285, 790, weight=0.88),
            _t(282, 782, 415, 668, weight=0.84),
            _h(425, 455, 895, weight=0.92),
            _s(665, 120, 665, 895, weight=0.96, end="xuanzhen"),
        ],
        "tags": ["brand", "cjk"],
    },
    "书": {
        "strokes": [
            _hz(240, 235, 710, 235, 695, 425, weight=0.90),
            _hzg(145, 435, 830, 435, 805, 760, 700, 715, weight=0.92),
            _s(465, 110, 465, 905, weight=0.96, end="xuanzhen"),
            _d(575, 295, 675, 390, weight=0.86),
        ],
        "tags": ["culture", "cjk"],
    },
    "韵": {
        # 音 (left) + 匀 (right) — completes the default "永字书韵" specimen!
        "strokes": [
            # 音: 立
            _d(265, 130, 325, 225, weight=0.82),
            _h(135, 275, 465, weight=0.82),
            _d(195, 305, 235, 430, weight=0.76),
            _p(410, 295, 385, 370, 355, 445, weight=0.76),
            _h(110, 460, 485, weight=0.82),
            # 音: 日
            _s(170, 555, 170, 865, weight=0.80),
            _hz(170, 555, 430, 555, 430, 860, weight=0.80),
            _h(180, 695, 420, weight=0.76, serif=False),
            _h(180, 840, 420, weight=0.78, serif=False),
            # 匀: 勹 + 二/点提
            _p(645, 130, 595, 295, 515, 435, weight=0.84),
            _hzg(595, 270, 875, 270, 845, 855, 735, 805, weight=0.86),
            _d(585, 455, 685, 545, weight=0.80),
            _t(545, 725, 735, 610, weight=0.80),
        ],
        "tags": ["culture", "calligraphy", "cjk"],
    },
    "风": {
        "strokes": [
            _p(235, 185, 235, 575, 135, 880, weight=0.92),
            _hzg(235, 185, 785, 185, 795, 845, 895, 725, weight=0.92),
            _p(665, 315, 565, 560, 325, 795, weight=0.88),
            _d(375, 415, 695, 745, weight=0.90),
        ],
        "tags": ["nature", "cjk"],
    },
    "云": {
        "strokes": [
            _h(225, 225, 775),
            _h(120, 455, 880),
            _p(465, 460, 360, 650, 220, 810, weight=0.94),
            _h(220, 810, 795, weight=0.90, serif=False),
            _d(685, 650, 855, 875, weight=0.92),
        ],
        "tags": ["nature", "cjk"],
    },
    "艺": {
        "strokes": [
            _h(145, 275, 855, weight=0.88),
            _s(365, 130, 365, 395, weight=0.86),
            _s(645, 130, 645, 395, weight=0.86),
            _h(205, 505, 770, weight=0.92),
            _p(760, 515, 520, 670, 295, 825, weight=0.92),
            _swg(295, 825, 295, 855, 835, 855, 855, 725, weight=0.92),
        ],
        "tags": ["culture", "cjk"],
    },
    "国": {
        "strokes": [
            _s(170, 155, 170, 885, weight=0.92),
            _hz(170, 155, 830, 155, 830, 885, weight=0.92),
            _h(295, 330, 705, weight=0.82),
            _h(320, 515, 680, weight=0.80),
            _s(500, 330, 500, 725, weight=0.84),
            _h(265, 725, 735, weight=0.82),
            _d(615, 575, 700, 665, weight=0.78),
            _h(180, 855, 820, weight=0.90, serif=False),
        ],
        "tags": ["culture", "cjk"],
    },
    "，": {
        "advance_width": 1000,
        "strokes": [_d(210, 710, 285, 835, weight=0.95), _p(280, 810, 250, 880, 175, 925, weight=0.72)],
        "tags": ["punct"],
    },
    "。": {
        "advance_width": 1000,
        "strokes": [
            {"type": "polygon", "points": [[185, 745], [255, 745], [305, 795], [305, 865], [255, 915], [185, 915], [135, 865], [135, 795]]}
        ],
        "tags": ["punct"],
    },
    "0": {
        "advance_width": 600,
        "strokes": [
            _s(130, 200, 130, 800, weight=0.82),
            _hz(130, 200, 470, 200, 470, 800, weight=0.82),
            _h(140, 800, 460, weight=0.82, serif=False),
        ],
        "tags": ["digit"],
    },
    "1": {
        "advance_width": 600,
        "strokes": [
            _h(180, 255, 320, weight=0.75, serif=False),
            _s(320, 185, 320, 810, weight=0.86),
            _h(160, 810, 460, weight=0.78, serif=False),
        ],
        "tags": ["digit"],
    },
    "2": {
        "advance_width": 600,
        "strokes": [
            _hz(135, 210, 465, 210, 465, 495, weight=0.82),
            _h(135, 495, 465, weight=0.80, serif=False),
            _sz(135, 495, 135, 805, 475, 805, weight=0.82),
        ],
        "tags": ["digit"],
    },
}


def get_starter_glyphs(chars: str | None = None) -> List[GlyphRecord]:
    """Return starter GlyphRecords (all if chars is None, otherwise filtered)."""
    keys = list(STARTER_GLYPHS.keys()) if chars is None else [c for c in chars if c in STARTER_GLYPHS]
    records: List[GlyphRecord] = []
    for ch in keys:
        spec = STARTER_GLYPHS[ch]
        records.append(
            GlyphRecord(
                char=ch,
                codepoint=ord(ch),
                advance_width=int(spec.get("advance_width", 1000)),
                mode="strokes",
                strokes=deepcopy(spec["strokes"]),
                tags=list(spec.get("tags", [])),
            )
        )
    return records


def list_starter_chars() -> str:
    return "".join(k for k in STARTER_GLYPHS.keys() if k != " ")
