"""Parametric style tokens and publication-grade presets for Chinese typography."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict

TERMINAL_FAMILIES = (
    "songti_tri",
    "diaoban_knife",
    "heiti_flat",
    "heiti_flare",
    "yuanti_cap",
    "kaishu_brush",
    "fangsong_bevel",
)

CORNER_FAMILIES = (
    "songti_shoulder",
    "diaoban_cut",
    "heiti_sharp",
    "yuanti_round",
    "kaishu_turn",
)

HOOK_STYLES = (
    "classic_sharp",
    "heiti_stub",
    "yuanti_soft",
    "diaoban_blade",
)

_STR_FIELDS = {"preset", "terminal_family", "corner_family", "hook_style"}
_BOOL_FIELDS = {"xuanzhen_enabled"}


@dataclass
class FontStyle:
    """Orthogonal design tokens controlling Chinese stroke rendering and proportions."""

    preset: str = "songti"
    # Core stroke weights (UPM=1000)
    h_weight: float = 38.0          # 横画粗细
    v_weight: float = 98.0          # 竖画粗细
    serif_size: float = 62.0        # 宋体三角衬线/顿笔大小 (0=无衬线)
    corner_radius: float = 0.03     # 端点圆角比例 (0.0=方正, 0.5=全圆体)
    tilt_deg: float = 0.8           # 横画自然上扬角度 (度)
    slant_deg: float = 0.0          # 整体斜体角度 (度)
    face_ratio: float = 0.88        # 字面率 (0.70~0.98)
    center_of_gravity: float = 0.015  # 重心偏移 (-0.08~+0.08, 正值偏上)
    contrast_taper: float = 0.72    # 撇/捺/提收尖衰减系数 (0.1~0.9)
    stroke_press: float = 0.35      # 起笔顿笔幅度 (0.0~0.8)
    tracking: float = 0.0           # 字距微调 (UPM单位)

    # v1.0 Orthogonal typography tokens
    terminal_family: str = "songti_tri"
    corner_family: str = "songti_shoulder"
    hook_style: str = "classic_sharp"
    h_arch: float = 0.14            # 横画中段自然拱势 (0.0=平直, 0.4=楷书拱弧)
    v_bow: float = 0.06             # 竖画自然弓背幅度 (0.0=笔直, 0.3=楷书弓背)
    waist_thinning: float = 0.08    # 笔画中段收腰系数 (0.0=等粗, 0.25=手写提按)
    xuanzhen_enabled: bool = True   # 是否启用悬针竖出锋 (黑体/圆体关闭)
    center_tightness: float = 0.05  # 中宫收紧度 (-0.20舒展 ~ +0.25紧凑)
    aspect_ratio: float = 1.02      # 字形高宽比 (0.85扁方 ~ 1.15修长)
    density_compensation: float = 0.18  # 复杂字笔画自动减细补偿 (0.0~0.35)
    diag_weight_ratio: float = 0.86 # 撇/捺/点相对竖画粗细比
    na_peak_ratio: float = 0.96     # 捺脚峰值宽度相对竖画比
    shoulder_outset: float = 0.38   # 折肩外扩比例 (相对竖画宽度)
    inner_corner_radius: float = 0.08  # 折笔内转角柔化系数 (0.0~0.5)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "FontStyle":
        if not isinstance(data, dict):
            return cls()
        # Start from preset defaults if a known preset is named and v1.0 tokens are absent
        preset_key = str(data.get("preset", "")).strip().lower()
        base: Dict[str, Any]
        if preset_key in STYLE_PRESETS:
            base = dict(STYLE_PRESETS[preset_key]["params"])
        else:
            base = asdict(cls())

        for k, v in data.items():
            if k not in cls.__dataclass_fields__:
                continue
            if k in _STR_FIELDS:
                base[k] = str(v)
            elif k in _BOOL_FIELDS:
                if isinstance(v, str):
                    base[k] = v.strip().lower() not in ("0", "false", "no", "off", "")
                else:
                    base[k] = bool(v)
            else:
                base[k] = float(v)
        return cls(**base)

    def updated(self, **kwargs: Any) -> "FontStyle":
        d = self.to_dict()
        for k, v in kwargs.items():
            if k not in self.__dataclass_fields__:
                raise ValueError(f"Unknown style parameter: {k}")
            if k in _STR_FIELDS:
                sval = str(v)
                if k == "terminal_family" and sval not in TERMINAL_FAMILIES:
                    raise ValueError(f"Unknown terminal_family '{sval}'. Valid: {', '.join(TERMINAL_FAMILIES)}")
                if k == "corner_family" and sval not in CORNER_FAMILIES:
                    raise ValueError(f"Unknown corner_family '{sval}'. Valid: {', '.join(CORNER_FAMILIES)}")
                if k == "hook_style" and sval not in HOOK_STYLES:
                    raise ValueError(f"Unknown hook_style '{sval}'. Valid: {', '.join(HOOK_STYLES)}")
                d[k] = sval
            elif k in _BOOL_FIELDS:
                if isinstance(v, str):
                    d[k] = v.strip().lower() not in ("0", "false", "no", "off", "")
                else:
                    d[k] = bool(v)
            else:
                d[k] = float(v)
        return FontStyle(**d)


STYLE_PRESETS: Dict[str, Dict[str, Any]] = {
    "songti": {
        "label_zh": "经典宋体",
        "tagline": "横细竖粗 · 三角顿角 · 端庄典雅",
        "description": "典型现代印刷明朝/宋体：横细竖粗对比鲜明，横画末端带锐利三角衬线，折肩外扩有度，竖笔垂露/悬针分明，适合长文正文与文化出版。",
        "params": FontStyle(
            preset="songti",
            h_weight=38.0,
            v_weight=98.0,
            serif_size=62.0,
            corner_radius=0.03,
            tilt_deg=0.8,
            slant_deg=0.0,
            face_ratio=0.88,
            center_of_gravity=0.015,
            contrast_taper=0.72,
            stroke_press=0.35,
            tracking=0.0,
            terminal_family="songti_tri",
            corner_family="songti_shoulder",
            hook_style="classic_sharp",
            h_arch=0.14,
            v_bow=0.06,
            waist_thinning=0.08,
            xuanzhen_enabled=True,
            center_tightness=0.05,
            aspect_ratio=1.02,
            density_compensation=0.18,
            diag_weight_ratio=0.86,
            na_peak_ratio=0.96,
            shoulder_outset=0.38,
            inner_corner_radius=0.06,
        ).to_dict(),
    },
    "heiti": {
        "label_zh": "现代黑体",
        "tagline": "横竖匀称 · 几何平切 · 现代利落",
        "description": "纯粹现代无衬线黑体：横平竖直无多余拱弯，平切口与利落直角转折，关闭悬针尖刺，中宫开阔舒朗，适合 UI 界面、海报标题与品牌导视。",
        "params": FontStyle(
            preset="heiti",
            h_weight=84.0,
            v_weight=92.0,
            serif_size=0.0,
            corner_radius=0.0,
            tilt_deg=0.0,
            slant_deg=0.0,
            face_ratio=0.91,
            center_of_gravity=0.0,
            contrast_taper=0.22,
            stroke_press=0.0,
            tracking=0.0,
            terminal_family="heiti_flat",
            corner_family="heiti_sharp",
            hook_style="heiti_stub",
            h_arch=0.0,
            v_bow=0.0,
            waist_thinning=0.0,
            xuanzhen_enabled=False,
            center_tightness=-0.04,
            aspect_ratio=1.00,
            density_compensation=0.16,
            diag_weight_ratio=0.92,
            na_peak_ratio=0.88,
            shoulder_outset=0.0,
            inner_corner_radius=0.0,
        ).to_dict(),
    },
    "yuanti": {
        "label_zh": "温润圆体",
        "tagline": "全半圆帽 · 圆弧转折 · 亲和柔和",
        "description": "真半圆端帽与平滑圆弧转折的现代圆体：笔画等粗温润、点画饱满圆润、勾挑柔和无棱角，适合消费品牌、儿童教育与轻松导视。",
        "params": FontStyle(
            preset="yuanti",
            h_weight=76.0,
            v_weight=82.0,
            serif_size=0.0,
            corner_radius=0.48,
            tilt_deg=0.0,
            slant_deg=0.0,
            face_ratio=0.88,
            center_of_gravity=0.0,
            contrast_taper=0.18,
            stroke_press=0.0,
            tracking=14.0,
            terminal_family="yuanti_cap",
            corner_family="yuanti_round",
            hook_style="yuanti_soft",
            h_arch=0.0,
            v_bow=0.0,
            waist_thinning=0.0,
            xuanzhen_enabled=False,
            center_tightness=-0.02,
            aspect_ratio=0.98,
            density_compensation=0.16,
            diag_weight_ratio=0.92,
            na_peak_ratio=0.86,
            shoulder_outset=0.0,
            inner_corner_radius=0.38,
        ).to_dict(),
    },
    "fangsong": {
        "label_zh": "清雅仿宋",
        "tagline": "瘦劲挺拔 · 横画微扬 · 书卷风骨",
        "description": "瘦长清雅的仿宋体：笔画纤秀而横竖对比温和，横画明显右上倾，起收带斜切小顿，中宫略紧、字身修长，兼具宋版书卷气与现代公文规范感。",
        "params": FontStyle(
            preset="fangsong",
            h_weight=48.0,
            v_weight=64.0,
            serif_size=34.0,
            corner_radius=0.06,
            tilt_deg=3.4,
            slant_deg=0.0,
            face_ratio=0.84,
            center_of_gravity=0.028,
            contrast_taper=0.70,
            stroke_press=0.34,
            tracking=10.0,
            terminal_family="fangsong_bevel",
            corner_family="songti_shoulder",
            hook_style="classic_sharp",
            h_arch=0.20,
            v_bow=0.12,
            waist_thinning=0.10,
            xuanzhen_enabled=True,
            center_tightness=0.10,
            aspect_ratio=1.07,
            density_compensation=0.15,
            diag_weight_ratio=0.84,
            na_peak_ratio=0.94,
            shoulder_outset=0.26,
            inner_corner_radius=0.10,
        ).to_dict(),
    },
    "kaishu": {
        "label_zh": "手写楷意",
        "tagline": "藏锋顿按 · 提按收腰 · 温润手写",
        "description": "富有毛笔提按节奏的楷书风格：明显起笔顿按与中段收腰，横画左低右高带自然拱弧，折角圆转饱满，撇捺出锋舒展流畅。",
        "params": FontStyle(
            preset="kaishu",
            h_weight=54.0,
            v_weight=84.0,
            serif_size=34.0,
            corner_radius=0.16,
            tilt_deg=4.2,
            slant_deg=0.0,
            face_ratio=0.84,
            center_of_gravity=0.025,
            contrast_taper=0.78,
            stroke_press=0.58,
            tracking=14.0,
            terminal_family="kaishu_brush",
            corner_family="kaishu_turn",
            hook_style="classic_sharp",
            h_arch=0.36,
            v_bow=0.26,
            waist_thinning=0.22,
            xuanzhen_enabled=True,
            center_tightness=0.14,
            aspect_ratio=1.03,
            density_compensation=0.16,
            diag_weight_ratio=0.88,
            na_peak_ratio=1.02,
            shoulder_outset=0.32,
            inner_corner_radius=0.22,
        ).to_dict(),
    },
    "diaoban": {
        "label_zh": "古籍雕版",
        "tagline": "刀刻锐角 · 高对比度 · 宋明刻本",
        "description": "复刻宋明木刻雕版风貌：极高横竖对比、宽厚挺拔的竖画与凌厉刀刻三角顿角，折肩突出有力、中宫收紧、字身略长，充满金石木刻张力。",
        "params": FontStyle(
            preset="diaoban",
            h_weight=34.0,
            v_weight=108.0,
            serif_size=74.0,
            corner_radius=0.02,
            tilt_deg=2.4,
            slant_deg=0.0,
            face_ratio=0.86,
            center_of_gravity=0.032,
            contrast_taper=0.74,
            stroke_press=0.52,
            tracking=18.0,
            terminal_family="diaoban_knife",
            corner_family="diaoban_cut",
            hook_style="diaoban_blade",
            h_arch=0.24,
            v_bow=0.14,
            waist_thinning=0.12,
            xuanzhen_enabled=True,
            center_tightness=0.16,
            aspect_ratio=1.06,
            density_compensation=0.20,
            diag_weight_ratio=0.84,
            na_peak_ratio=0.92,
            shoulder_outset=0.46,
            inner_corner_radius=0.04,
        ).to_dict(),
    },
}


def get_preset(name: str) -> FontStyle:
    key = name.strip().lower()
    if key not in STYLE_PRESETS:
        raise ValueError(
            f"Unknown preset '{name}'. Available presets: {', '.join(STYLE_PRESETS.keys())}"
        )
    return FontStyle.from_dict(STYLE_PRESETS[key]["params"])
