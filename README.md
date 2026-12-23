<div align="center">

# 汉造字 · HanFont Studio

**本地智能中文字体设计系统 · 让普通人也能做出出版级中文字库，让 AI Agent 原生驱动造字流水线**

[![Version](https://img.shields.io/badge/release-v1.2.3-b83b2a?style=flat-square)](https://github.com/Erich1566/hanfont-studio/releases)
[![Build Windows EXE](https://img.shields.io/github/actions/workflow/status/Erich1566/hanfont-studio/build-exe.yml?label=Windows%20EXE&style=flat-square)](https://github.com/Erich1566/hanfont-studio/actions/workflows/build-exe.yml)
[![Python](https://img.shields.io/badge/python-3.10%2B-1f6f6d?style=flat-square)](https://www.python.org/)
[![Formats](https://img.shields.io/badge/output-TTF%20%7C%20OTF%20%7C%20WOFF2-2c2a27?style=flat-square)](#-字体编译与底字派生)
[![License: MIT](https://img.shields.io/badge/license-MIT-4b5563?style=flat-square)](LICENSE)

[v1.2.0 更新说明](#-v120-更新说明) · [快速开始](#-快速开始) · [六大预设](#-六大内置专业字风) · [工坊指南](#-web-造字工坊与快捷键) · [识图提风与矢量化](#-识图提风与高精度矢量化) · [AI Agent CLI](#-ai-agent-与命令行) · [参数与架构](#-完整技术参考)

<br />

<img src="docs/studio-ui-v1.0.png" alt="HanFont Studio v1.0.0 Web 造字工坊界面" width="100%" />

</div>

---

## 🆕 v1.2.3 更新说明

新增部件拼字引擎原型（`hanfont/compose.py`）：56 个部件（种子字拆解 + 手工定义，带偏旁变体），支持左右、上下、左中右、上中下、全包围 5 种 IDS 结构拼字，CLI `glyph compose` 一键生成新字骨架；100 字试拼通过质量审计闸门。这是扩规模路线的第一期验证，字形质量仍需人工修形，尚未覆盖半包围与穿插结构。

## v1.2.2 更新说明

新增字体质量审计层：`hanfont inspect --audit` 输出五项检查报告（空白字形、退化轮廓、字宽溢出、光学灰度分档、多字号渲染零空白），`--strict` 作为发版质量闸门，不达标非零退出，阈值可调。

## v1.2.0 更新说明

本次 `v1.2.0` 围绕 **「矢量化轮廓沉淀为基础笔画模板」** 与 **「添加笔画自定义节点数精雕」** 两大核心创作能力升级，并同步巩固了古籍 PDF 识别与切字体验：

- **🖋️ 矢量化识别轮廓一键存为基础笔画模板**
  - 选中任意矢量化转可编辑后的轮廓（如从古籍雕版 PDF 中提取的横、竖、撇、捺、折、钩），可在右侧面板直接**归类为 13 类基础笔画之一（或自由轮廓）**并点击**「存为基础笔画模板」**。
  - 系统自动基于 PCA 主轴计算规范起止锚点 `(p0, p1)` 并生成 SVG 缩略图预览；在「模板同步」面板中支持 **`+ 插入本字`** 直接拼字、**`替换选中笔`**、**`统一本字`** 及 **`同步整库`**（自动按目标笔画跨度与角度做 2D 相似变换缩放旋转，将古籍真实笔形复用到全字库）。
- **🎛️ 系统中添加的笔画支持自定义节点数量（4–120 点）**
  - 画布快捷栏新增 **「自定义节点 + 节点数」** 开关：勾选后，每次点击 `+ 加一笔` 添加的任意基础笔画（横、竖、撇、捺、折、钩等）都会直接展开为指定数量的可拖动轮廓节点（同时保留基础笔画类型标签以便后续同步）。
  - 在「当前选中笔画精调」面板新增 **「自定义节点数量」滑块 / 数值框 / 预设档位（12 / 20 / 32 / 48）**，支持随时将任意参数骨架笔画展开为精确 N 个可调节点，或对已有轮廓按保角 Visvalingam-Whyatt 算法精确重采样为 N 个节点（全程支持 `Ctrl+Z` 撤销）。
- **📜 古籍 PDF 识别与单列多字切分体验增强**
  - 局部 Otsu + 局部极性二值化彻底消除古籍泛黄纸面与黑边扫描件产生的黑底轮廓；PDF 框选默认所见即所得（不再自动偏移多截）；单列多字切分升级为**动态规划（DP）全局最优切字**与残缺界栏清除，避免左右/上下偏旁被拆分。

### v1.1.0 历史更新

本次 `v1.1.0` 围绕 **「PDF / 网页直览框选」「可编辑轮廓极简少点精修」「AI Agent 确定性按列流水线」** 三大核心痛点进行全面升级：

- **📄 多源取字与字风提取大屏工作台（Web Studio）**
  - 支持在 Web 工坊中直接上传并翻页预览 **PDF 文档**（内置 `pypdfium2` 高清渲染，支持 `200 / 250 / 300 DPI` 与快速缓存翻页）、直接输入 **网页 URL 抓取高清截图**（自动调用本机 Edge/Chrome/Chromium 或 Playwright，并内置 **屏幕/标签页取帧** 兜底登录态网页），以及图片拖放 / `Ctrl+V` 粘贴。
  - 支持在预览画布上自由**多框拖拽、移动与缩放**，默认采用**所见即所得（WYSIWYG）精确截取**（不再擅自改框或多截），单框既可取单字也可框选整列多字；内置**局部自适应二值化防底色黑框**（古籍泛黄纸面/扫描黑边均干净提取纯字形）、**「按列自动检测 / 按行检测」**与可选的拉框自动吸附，一键提取字风模板或同步批量矢量化导入字库。
- **✂️ 高精度古籍复刻节点与手动选点删减**
  - 矢量化转可编辑轮廓默认保持**高保真节点密度**（`tolerance=3.2`，完整保留古籍雕版与书法顿笔细节），同时在 Web 画布新增 **手动选点与批量删点**：支持 **单击选点、`Shift/Ctrl + 单击` 多选、开启「☐ 框选节点」或按住 `Shift` 拖框批量选点** 后按 `Delete` 一键删减选中节点。
  - 右侧精调面板与画布工具栏额外提供 **「✦ 精简节点」** 与容差滑块，按需一键精简当前轮廓或全字轮廓（全程支持 `Ctrl+Z` 撤销）。
- **🤖 AI Agent 确定性 PDF 按列流水线与升级版 `AGENT_SKILL.md`**
  - 新增 `hanfont/layout.py` 与 `hanfont/sources.py`，内置**古籍版框/界栏自动去除、优先按列（`vertical_rtl` / `vertical_ltr`）方块包络偏旁保护（防止左右/上下结构拆分）、触边自动扩框防截断**，并自动输出完整度诊断与核验拼图（`--overlay-out` / `--verify-out`）。
  - 新增确定性 `--json` CLI 命令组：`hanfont pdf info|render|detect|extract-chars|extract-style` 与 `hanfont web capture`，支持 `--columns 1,2` 按列多字同步批处理；全面重写 [`AGENT_SKILL.md`](AGENT_SKILL.md)，通过六条核心铁律、四套标准 SOP 与故障自愈对照表，彻底杜绝 Agent 自行手写临时裁图脚本导致的截断与随意性问题。

---

## ✨ 为什么选择汉造字？

传统造字工具（FontForge / Glyphs）学习曲线陡峭、纯手绘耗时极长；而纯图像生成的字体往往边缘锯齿、节点爆炸、无法直接作为标准矢量字库安装使用。**HanFont Studio** 用「正交排版参数 + 极简三次贝塞尔骨架 + 亚像素视觉反推 + 布尔去重叠编译」打通从灵感到可安装字库的完整闭环：

- 🎨 **6 套出版级内置字风**：经典宋体、现代黑体、温润圆体、清雅仿宋、手写楷意、古籍雕版，一键切换，26 项正交排版变量精细可控。
- 📐 **极简骨架 · 极致低节点**：每笔仅需 2–3 个骨架锚点，自动生成光滑三次贝塞尔轮廓（如黑体「永」字仅 **47 个节点**，其余五款仅 71–110 个节点），一体单轮廓折笔，彻底告别锯齿。
- 🖼️ **多源识图提风 & PDF/网页直览框选（v1.1 新特性）**：支持在 Web 工坊大屏工作台直接**翻页预览 PDF、抓取网页截图（或屏幕/标签页取帧）及粘贴图片**，在画布上自由拉框选取单字或整列多字，内置**按列优先检测、古籍界栏去除、偏旁防拆分、触边自动扩框防截断**，一键同步提风与批量矢量化并转为可拖动轮廓节点。
- 🧲 **笔画模板 2D 相似变换同步**：调好任意一笔（如长横或竖钩），按目标笔画首尾跨度自动缩放旋转，一键同步至全字库所有同类笔画，统一笔形而不破坏原字比例。
- 📦 **工业级编译与大字库派生**：内置布尔轮廓去重叠（`skia-pathops` / `shapely`），输出符合 OpenType 规范的 **`.ttf` / `.otf` / `.woff2`**（OS/2 v4 + 简中代码页 + 精确 `BoundsPen` 边距）；支持合并定制字到思源等开源 TTF/OTF 底字并兼容 `>U+FFFF` 扩展区汉字。
- 🤖 **AI Agent 原生友好**：全命令行支持 `--json` 结构化输出（解析报错亦返回合法 JSON），自带 `hanfont schema` 自描述接口与 [`AGENT_SKILL.md`](AGENT_SKILL.md)。

---

## 🖋️ 六大内置专业字风

下方样张由 HanFont Studio v1.0.0 **真实编译并去重叠后的 `.ttf` 二进制字库**经 FreeType 渲染生成：

<div align="center">
  <img src="docs/specimen-v1.0.png" alt="HanFont Studio v1.0.0 六大内置字体真实 TTF 渲染样张" width="100%" />
</div>

| 预设标识 | 风格名称 | 横 / 竖 (UPM) | 端头家族 (`terminal_family`) | 折角结构 (`corner_family`) | 钩锋形态 (`hook_style`) | 修长比 | 典型场景 |
| :--- | :--- | :---: | :--- | :--- | :--- | :---: | :--- |
| `songti` | **经典宋体** | 38 / 98 | `songti_tri`（三角顿笔） | `songti_shoulder`（宋肩） | `classic_sharp` | 1.02 | 书籍正文、印刷排版、标题 |
| `heiti` | **现代黑体** | 84 / 92 | `heiti_flat`（几何平切） | `heiti_sharp`（利落直折） | `heiti_stub` | 1.00 | 界面 UI、品牌视觉、海报 |
| `yuanti` | **温润圆体** | 76 / 82 | `yuanti_cap`（精准半圆帽） | `yuanti_round`（圆弧转折） | `yuanti_soft` | 0.98 | 亲和品牌、包装、绘本 |
| `fangsong` | **清雅仿宋** | 48 / 64 | `fangsong_bevel`（斜切入笔） | `songti_shoulder`（宋肩） | `classic_sharp` | 1.07 | 公文排版、典籍诗集、文创 |
| `kaishu` | **手写楷意** | 54 / 84 | `kaishu_brush`（藏锋顿挫） | `kaishu_turn`（顿折） | `classic_sharp` | 1.03 | 书法标题、题字、国风设计 |
| `diaoban` | **古籍雕版** | 34 / 108 | `diaoban_knife`（刀刻方棱） | `diaoban_cut`（刻刀切肩） | `diaoban_blade` | 1.06 | 古籍复刻、线装重排、展陈 |

---

## 🚀 快速开始

### 方式一：Windows 零配置单文件 EXE（推荐普通用户）

1. 前往 [**GitHub Releases**](https://github.com/Erich1566/hanfont-studio/releases) 下载最新 `hanfont.exe`（或克隆源码后双击 `build_exe.bat` 自动本地打包）。
2. 双击运行 `hanfont.exe`，程序会自动探测空闲端口（`8765–8799`）并在默认浏览器打开 **HanFont Web Studio**。

### 方式二：Python 源码运行（Windows / macOS / Linux）

环境要求：**Python >= 3.10**（推荐 3.11 / 3.12）。

```bash
# 1. 克隆并安装
git clone https://github.com/Erich1566/hanfont-studio.git
cd hanfont-studio
pip install -e .

# 2. 初始化一个自带 41 个代表汉字与标点骨架的项目
hanfont init ./my_font --name "HanSong" --zh-name "汉造宋体" --preset songti --seed

# 3. 启动本地交互式 Web 造字工坊（http://127.0.0.1:8765）
hanfont serve ./my_font
```

> 可选极速去重叠加速：`pip install skia-pathops`；未安装时自动使用内置 `shapely` 引擎，输出效果完全一致。

---

## 🧩 Web 造字工坊与快捷键

界面遵循「全局定调 → 单字精修 → 全库同步 → 一键导出」的渐进式工作流：

- **左侧全局定调**：6 张可视化字风预设卡片 + 4 个直观手感滑块（整体字重、横竖对比、衬线顿笔、字面饱满度），专业 26 项参数与底字派生面板默认折叠按需展开。
- **中间核心画布**：顶部提供**新建字 / 删当前字**与常驻**快捷加笔 / 删选中笔**条；下方内置 **60fps 实时矢量样张预览条**，拖动参数无需编译即可看整句排版效果。
- **右侧三合一面板**：**笔画编辑**（支持行内 `×` 一键删笔与单笔精调）、**模板同步**（单笔替换 / 统一本字 / 一键同步整库）、**识图提风**（支持拖拽与 `Ctrl+V` 剪贴板粘贴图片）。

| 交互手势 / 快捷键 | 效果 |
| :--- | :--- |
| 拖动 **彩色圆点** | 单独调整起笔、弧度、折点、钩锋或轮廓顶点 |
| 拖动 **笔画主干 / 轮廓内部** | 将整条笔画或整条轮廓一次性自由平移 |
| **双击轮廓边线** | 在矢量化轮廓的边线上精准插入新节点 |
| **单击 / `Shift + 单击` / 框选节点** | 单选或批量多选矢量化轮廓节点（金色高亮），按 `Delete` 批量删减 |
| **右键节点 / `Alt + 单击`** | 快速删除单个轮廓节点（自动保留至少 3 个顶点） |
| **点击「✦ 精简节点」** | 保角自动精简当前轮廓或整字轮廓节点数（支持 `Ctrl+Z` 撤销） |
| `↑` `↓` `←` `→`（按住 `Shift` 步长 ×5） | 以 4 / 20 单位精细微调选中笔画或轮廓位置 |
| `Delete` / `Backspace` | 快速删除当前选中的笔画或轮廓 |
| `Ctrl + Z` / `Ctrl + Y` / `Ctrl + S` | 撤销 / 重做 / 保存当前字形 |
| `Ctrl + V` | 在任意位置直接粘贴剪贴板中的字样截图进入识图向导 |

---

## 🖼️ 识图提风与高精度矢量化

### 1. 从字样图提取风格模板（驱动整套字库）

上传或粘贴喜欢的古籍、书法、海报字样截图，系统经 384px 连续灰度场、亚像素转角密度与 7 段距离变换脊线采样，自动生成 `style_template.json` 并更新字风参数：

```bash
hanfont master from-image ./my_font --image sample.png
```

### 2. 高精度亚像素描摹单字（支持自动转为可拖动轮廓节点）

采用 Taubin 无收缩平滑 + 2 次 Newton-Raphson 重参数化三次贝塞尔拟合，大字号边缘光滑无锯齿；在 Web 工坊中默认开启「导入后自动转为可拖动轮廓节点」，导入后即可直接拖拽节点或整体平移精修：

```bash
hanfont glyph from-image ./my_font --image chars.png --chars "龙凤" --simplify 1.5 --smooth 0.22
```

---

## 📦 字体编译与底字派生

### 编译导出标准字库（TTF / OTF / WOFF2）

```bash
hanfont build ./my_font --formats ttf,otf,woff2 --out ./my_font/dist
```

### 基于开源大字库派生完整中文字库

只手造几十个品牌核心字，也想拥有完整 6763+ 常用汉字？使用 `derive` 将你的定制字无缝合并进思源黑体 / 思源宋体等开源 TTF 或 OTF/CFF 底字，并同步施加全局比例、倾斜与字距调整（原生支持 `>U+FFFF` 扩展区码位）：

```bash
hanfont derive \
  --base ./SourceHanSerifSC-Regular.otf \
  --out ./dist/MyCustomSerif.otf \
  --project ./my_font \
  --scale-x 0.96 --scale-y 1.04 --tracking 20 \
  --family-name "MyCustomSerif"
```

---

## 🤖 AI Agent 与命令行

所有命令均支持在 `hanfont` 后紧跟全局 `--json` 标志，无论成功还是参数错误，始终向 `stdout` 输出严格结构化 JSON（`{"ok": true|false, ...}`），便于 Claude / Gemini / OpenAI 等 Agent 直接调用。完整工作流与集成规范见 [**`AGENT_SKILL.md`**](AGENT_SKILL.md)。

```bash
hanfont --json schema                                  # 获取完整机器可读 CLI 与笔画 Schema
hanfont --json init ./demo --preset diaoban --seed     # 初始化雕版字库并导入 41 个基础汉字
hanfont --json style set ./demo --h-weight 36 --v-weight 106 --aspect-ratio 1.06
hanfont --json build ./demo --formats ttf,otf,woff2    # 编译去重叠字库
hanfont --json inspect ./demo/dist/HanFont-Regular.ttf # 质检字表、轮廓数与 OS/2 元数据

# v1.1 确定性 PDF 按列检测与多字同步矢量化流水线（防切边、防拆偏旁）
hanfont --json pdf info ./book.pdf
hanfont --json pdf detect ./book.pdf --page 1 --layout vertical_rtl --overlay-out ./detect.png
hanfont --json pdf extract-chars ./demo --pdf ./book.pdf --page 1 --columns 1,2 --chars "天地玄黄宇宙洪荒" --verify-out ./verify.png
hanfont --json web capture "https://example.com" --out ./web.png
```

---

## 📚 完整技术参考

<details>
<summary><strong>点击展开：26 项正交 FontStyle 字风参数完整表</strong></summary>

<br />

| 参数名 | 类型 | 默认值 (`songti`) | 说明 |
| :--- | :--- | :---: | :--- |
| `preset` | `str` | `"songti"` | 预设：`songti` / `heiti` / `yuanti` / `fangsong` / `kaishu` / `diaoban` |
| `h_weight` | `float` | `38.0` | 横画主干粗细（1000 UPM） |
| `v_weight` | `float` | `98.0` | 竖画主干粗细（1000 UPM） |
| `terminal_family` | `str` | `"songti_tri"` | 端头：`songti_tri` / `heiti_flat` / `yuanti_cap` / `fangsong_bevel` / `kaishu_brush` / `diaoban_knife` |
| `corner_family` | `str` | `"songti_shoulder"` | 折角：`songti_shoulder` / `heiti_sharp` / `yuanti_round` / `kaishu_turn` / `diaoban_cut` |
| `hook_style` | `str` | `"classic_sharp"` | 钩锋：`classic_sharp` / `heiti_stub` / `yuanti_soft` / `diaoban_blade` |
| `serif_size` | `float` | `62.0` | 衬线与顿笔装饰尺寸 |
| `shoulder_outset` | `float` | `0.38` | 折笔外肩凸出比例 |
| `corner_radius` | `float` | `0.03` | 外角圆润半径系数 |
| `inner_corner_radius` | `float` | `0.08` | 内转角圆弧缓冲系数 |
| `h_arch` | `float` | `0.14` | 横画中段自然拱势 |
| `v_bow` | `float` | `0.06` | 竖画微弓背弧度 |
| `waist_thinning` | `float` | `0.08` | 笔画中段提按收腰比例 |
| `contrast_taper` | `float` | `0.72` | 撇捺/挑笔尖锋收细程度 |
| `stroke_press` | `float` | `0.35` | 起收笔顿挫按压力度 |
| `xuanzhen_enabled` | `bool` | `True` | 是否启用悬针竖收尖 |
| `diag_weight_ratio` | `float` | `0.86` | 斜画相对竖画粗细比 |
| `na_peak_ratio` | `float` | `0.96` | 捺脚峰值粗细比 |
| `tilt_deg` | `float` | `0.8` | 横画抗肩右上倾斜角（度） |
| `slant_deg` | `float` | `0.0` | 整字斜体倾角（度） |
| `face_ratio` | `float` | `0.88` | 字面率（字形占 1000×1000 字身框比例） |
| `aspect_ratio` | `float` | `1.02` | 字身修长比（`>1` 修长，`<1` 扁宽） |
| `center_tightness` | `float` | `0.05` | 中宫收紧度（正值内聚，负值外张） |
| `center_of_gravity` | `float` | `0.015` | 重心非线性上下偏移 |
| `density_compensation` | `float` | `0.18` | 多笔画复杂汉字自动减细补偿 |
| `tracking` | `float` | `0.0` | 字距调整（UPM） |

</details>

<details>
<summary><strong>点击展开：全部 13 组 CLI 命令速查表</strong></summary>

<br />

| 命令 | 说明 | 示例 |
| :--- | :--- | :--- |
| `hanfont schema` | 输出机器可读 CLI 与笔画 Schema | `hanfont --json schema` |
| `hanfont init` | 初始化项目（`--seed` 导入内置 41 字） | `hanfont init ./my_font --name "HanSong" --zh-name "汉造宋体" --preset songti --seed` |
| `hanfont info` | 查看项目元数据与字表摘要 | `hanfont --json info ./my_font` |
| `hanfont style get/preset/set` | 查询、切换预设或精细调整参数 | `hanfont style set ./my_font --h-weight 34 --v-weight 108 --terminal-family diaoban_knife` |
| `hanfont master from-image` | 从字样图提取风格模板与 `style_template.json` | `hanfont master from-image ./my_font --image sample.png` |
| `hanfont glyph list/get/add/add-svg/from-image/delete/seed` | 单字增删改查、SVG 导入与图片矢量化 | `hanfont glyph from-image ./my_font --image chars.png --chars "龙凤"` |
| `hanfont template list/show/save/delete/apply` | 管理笔画模板并相似变换同步至全字库 | `hanfont template apply ./my_font --key heng --all-type --apply-all-glyphs` |
| `hanfont preview` | 渲染 SVG 样张并可选输出 PNG | `hanfont preview ./my_font --text "永明汉字造设计韵国" --out spec.svg --png spec.png` |
| `hanfont build` | 编译去重叠 TTF / OTF / WOFF2 | `hanfont build ./my_font --formats ttf,otf,woff2` |
| `hanfont derive` | 底字子集化、全局变形并合并本项目定制字 | `hanfont derive --base SourceHanSansSC.otf --out ./out.otf --text "永明汉字" --project ./my_font` |
| `hanfont inspect` | 质检任意 TTF/OTF/WOFF2 字体文件 | `hanfont --json inspect ./my_font/dist/HanSong-Regular.ttf` |
| `hanfont serve` | 启动本地交互式 Web 工坊 | `hanfont serve ./my_font --host 127.0.0.1 --port 8765` |
| `hanfont pdf info/render/detect/extract-chars/extract-style` | 确定性 PDF 渲染、按列检测、字风提取与多字同步矢量化 | `hanfont --json pdf extract-chars ./my_font --pdf book.pdf --page 1 --columns 1,2 --chars "天地玄黄" --verify-out verify.png` |
| `hanfont web capture` | 抓取网页高清截图供提风或取字 | `hanfont --json web capture "https://example.com" --out page.png` |
| `hanfont skill print/install/manifest` | 查看或安装内置 AI Agent Skill 文档 | `hanfont skill print` |

</details>

<details>
<summary><strong>点击展开：项目目录结构与模块架构</strong></summary>

<br />

```text
hanfont-studio/
├── hanfont/
│   ├── __init__.py          # 版本号 (1.1.0) 与公共导出
│   ├── styles.py            # 26 项正交字风令牌 (FontStyle) 与 6 套专业预设
│   ├── strokes.py           # 极简骨架预处理、低节点三次贝塞尔带状拟合与单轮廓折笔引擎
│   ├── library.py           # 41 个风格中性基础汉字与标点骨架库
│   ├── stroke_templates.py  # 笔画模板 2D 相似变换映射与全字库同步
│   ├── svg_import.py        # SVG 路径解析与自适应闭合环简化
│   ├── vision.py            # 连续灰度场风格模板提取、亚像素轮廓追踪与牛顿迭代贝塞尔拟合
│   ├── compiler.py          # 轮廓布尔去重叠与 TTF / OTF / WOFF2 编译器
│   ├── derive.py            # TTF (glyf) & OTF (CFF) 底字子集化、变形与定制字覆写
│   ├── inspector.py         # 编译产物元数据与覆盖率质检
│   ├── project.py           # 线程安全原子持久化（project.json / style_template.json / glyphs）
│   ├── preview.py           # 矢量样张与二进制 TTF FreeType 渲染核验
│   ├── server.py            # 本地 Web Studio HTTP 服务与 SVG 路径缓存
│   ├── cli.py               # 支持全局 --json 的 Agent-First 命令行入口
│   ├── agent_skill.py       # 内置 Agent Skill 导出与安装模块
│   ├── web/index.html       # 零构建渐进式 Web 造字工坊
│   └── skills/              # 随包分发的 README 与 AGENT_SKILL 文档
├── docs/
│   ├── studio-ui-v1.0.png   # Web 造字工坊高清界面展示图
│   └── specimen-v1.0.png    # 六大内置字体真实 TTF 编译渲染样张
├── tests/test_hanfont.py    # 端到端自动化测试套件
├── .github/workflows/       # Windows 单文件 EXE 自动构建与 Release 发布工作流
├── hanfont_entry.py         # PyInstaller 独立 EXE 启动入口（含端口自动顺延）
├── hanfont.spec             # PyInstaller 打包配置（含 shapely 动态库与资源收集）
├── build_exe.bat            # Windows 单文件 EXE 一键构建脚本
├── run_studio.bat           # Windows 快速启动脚本
├── pyproject.toml           # 包元数据与依赖声明
├── AGENT_SKILL.md           # AI Agent 协作指南
└── LICENSE                  # MIT License
```

</details>

---

## 🧪 测试与本地打包

```bash
# 运行全部端到端自动化测试
python -m unittest tests/test_hanfont.py -v
```

- **Windows 本地打包**：双击 `build_exe.bat`（自动优先选用 Python 3.12 / 3.11 / 3.13 / 3.10 稳定版，规避 3.14 alpha 与 PyInstaller 兼容性问题），生成单文件 `dist\hanfont.exe`。
- **GitHub Actions 自动发布**：推送 `v*` 标签或手动触发 `Build Windows Single EXE` 工作流，将自动跑通测试、打包并挂载 `hanfont.exe` 至对应 Release。

---

## 📄 License

本项目基于 [MIT License](LICENSE) 开源。如果这个项目对你有帮助，欢迎点亮一颗 ⭐ **Star**！
