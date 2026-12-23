# HanFont Studio (汉造字) v1.2.3 — AI Agent 标准化作业规范 (AGENT_SKILL)

`hanfont` 是一个本地优先、面向 AI Agent 设计的命令行中文字体设计系统。本规范定义 **确定性、反随意化** 的执行流程，确保 Agent 在处理 PDF、网页、图片取字、字风提取与字库编译时具备稳定、可复核的工业级质量。

---

## 一、六条核心铁律（严禁违反）

1. **禁止手写临时 PDF 裁图脚本**：严禁 Agent 自己编写 `PIL.crop` / `pdf2image` / `fitz` 脚本盲猜像素坐标截取 PDF 文字。**必须**使用内置 `hanfont --json pdf ...` 命令——内置引擎自带**版框/界栏自动去除、方块包络偏旁保护（防止 `明/汉/字/思` 左右或上下结构被误拆）、触边自动扩框（`auto-expand` 防切笔）**。
2. **优先按列截取 + 多字同步批处理**：处理 PDF、古籍、书法、竖排或分栏素材时，**优先使用按列模式**（`--layout vertical_rtl` 竖排从右到左，或 `vertical_ltr` 竖排从左到右），通过 `--columns 1` 或 `--columns 1,2` **单次命令同步矢量化整列/多列汉字**。严禁逐字反复裁图、逐字循环调用。
3. **三步闭环与强制完整度闸门**：从 PDF 取字必须严格执行 **`pdf info` → `pdf detect --overlay-out` → `pdf extract-chars --verify-out`**。每次提取后**必须检查**返回 JSON 中的 `data.completeness.all_ok` 与 `data.completeness.warnings`：
   - 若 `clipped_edges` 非空（笔画触边截断）或 `aspect_ratio` 异常（`<0.45` 或 `>2.15`，疑似偏旁拆分/粘连），**禁止直接编译**，必须按「故障自愈表」修正 `--layout` / `--crop` / `--boxes-json` / `--dpi` 后重跑并复核 `--verify-out` 拼图。
4. **全局 `--json` 强制开启**：所有命令必须在 `hanfont` 后紧跟 `--json`，严格解析 `stdout` 的标准结构：
   - 成功：`{"ok": true, "command": "...", "data": { ... }}`
   - 失败：`{"ok": false, "error": { "code": "...", "message": "..." }}`
5. **先查 `schema`，不臆造参数**：不确定子命令或参数名时，先执行 `hanfont --json schema`，禁止猜测未声明的 CLI 标志。
6. **交付前必须编译并质检**：完成造字或导入后，必须执行 `build` 与 `inspect`，确认字数、轮廓数与 OpenType 元数据均通过校验。

---

## 二、标准作业流程（SOP）

### SOP-1：从 PDF 优先按列提取字风并多字同步矢量化（核心推荐）

> 适用场景：古籍扫描 PDF、书法碑帖 PDF、字体样张 PDF、排版文档 PDF。

1. **第 1 步：探测 PDF 页数与尺寸**
   ```bash
   hanfont --json pdf info ./source.pdf
   ```
   - 读取 `data.page_count` 与推荐清晰度 `data.recommended_dpi`（默认 `250`，细笔画或小字号改用 `300`）。

2. **第 2 步：按列自动检测并输出带编号的检测图（强制执行，禁止跳过）**
   ```bash
   hanfont --json pdf detect ./source.pdf \
     --page 1 --dpi 250 --layout vertical_rtl \
     --overlay-out ./work/page1_detect.png
   ```
   - 若页面有天头/地脚页码或大片无关插图，先用 `--crop x,y,w,h` 圈定正文区再检测。
   - **必检字段**：
     - `data.columns`：查看每一列的 `col_index`（列号，1 起始）、`char_count`（该列字数）、`bbox` 与 `boxes`。
     - `data.warning_count`：若 > 0，检查 `data.diagnostics` 中异常框编号，并查看 `page1_detect.png` 核实列号与文字顺序。

3. **第 3 步：从指定列同步提取字体风格模板（可选，用于统一整库字风）**
   ```bash
   hanfont --json pdf extract-style ./my_font \
     --pdf ./source.pdf --page 1 --dpi 250 \
     --layout vertical_rtl --columns 1,2
   ```

4. **第 4 步：按列多字同步矢量化入库 + 生成完整度核验拼图**
   ```bash
   hanfont --json pdf extract-chars ./my_font \
     --pdf ./source.pdf --page 1 --dpi 250 \
     --layout vertical_rtl --columns 1,2 \
     --chars "天地玄黄宇宙洪荒" \
     --simplify 1.5 --smooth 0.22 \
     --verify-out ./work/page1_verify.png
   ```
   - **规则**：`--chars` 中的字符顺序必须与所选列（按 `columns` 顺序，列内从上到下）一一对应，且总字数与所选列字符数一致。
   - **必检字段**：确认 `data.completeness.all_ok == true` 且 `data.added_count == len(chars)`；若需要人工/视觉复核，查看 `data.verify_path`（每个字的独立切片 + `OK/WARN` 标记）。

5. **第 5 步：渲染样张、编译并质检**
   ```bash
   hanfont --json preview ./my_font --text "天地玄黄宇宙洪荒" --out ./my_font/specimen.svg --png ./my_font/specimen.png
   hanfont --json build ./my_font --formats ttf,otf,woff2
   hanfont --json inspect ./my_font/dist/HanSong-Regular.ttf
   ```

   **可选字形审计与交付闸门**

   ```bash
   hanfont --json inspect ./my_font/dist/HanSong-Regular.ttf --audit
   hanfont --json inspect ./my_font/dist/HanSong-Regular.ttf --strict --min-contour-area 0.000004 --max-gray-cv 0.65
   ```

   - 普通 `inspect` 保持元数据检查。上述任一新参数都会启用审计。读取 `data.audit.passed` 和 `data.audit.checks`。仅 `--strict` 在检查失败时返回退出码 1、`ok=false` 并保留完整报告。执行错误另见 `error`。
   - 按最佳 Unicode cmap 的码位计数，豁免空格、控制符、变体选择符等。检查空轮廓、少于 3 个不同点、零宽高、未闭合或面积低于 0.000004 em² 的轮廓。左右各允许超出字宽 0.02 em。各项 `count` 为问题码位总数，`issues` 默认最多 30 条，余项由 `truncated` 标记。
   - 灰度取非空且无退化轮廓的字形有向面积之和的绝对值除以 UPM²。按 15% 和 30% 分疏、中、密，查看各档与整体均值、总体标准差和变异系数 CV。整体 CV 超过 0.65 时失败，并列出相对均值偏差超过阈值的字。重叠笔画可能重复计量，混合文字需按项目调整阈值。
   - Pillow 在 24、48、96 px 等距抽查最多 64 个码位。渲染不可用时看 `skipped` 的原因。灰度样本不足 5 个或均值为零时标记 `insufficient`。这两种状态不触发严格失败，交付时需单独复核。


---

### SOP-2：从网页 URL 提取风格或批量取字

1. **抓取高分网页截图（自动调用本机 Edge/Chrome/Chromium 或 Playwright）**：
   ```bash
   hanfont --json web capture "https://example.com/specimen" \
     --out ./work/web_page.png --width 1440 --height 1080
   ```
   - 如需长页面可加 `--full-page`。
2. **指定正文区提取字风模板**：
   ```bash
   hanfont --json master from-image ./my_font \
     --image ./work/web_page.png --crop 120,180,960,420 --layout horizontal_ltr
   ```
3. **多字同步矢量化入库 + 核验拼图**：
   ```bash
   hanfont --json glyph from-image ./my_font \
     --image ./work/web_page.png --crop 120,180,960,420 \
     --layout horizontal_ltr --chars "永明汉字造设计韵" \
     --verify-out ./work/web_verify.png
   ```

---

### SOP-3：从单张清晰图片提取风格与多字同步矢量化

1. **提取字风模板（自动写入 `style_template.json` 并更新 26 项正交令牌）**：
   ```bash
   hanfont --json master from-image ./my_font --image ./sample.png --layout vertical_rtl
   ```
2. **多字同步矢量化**（支持 `--columns`、`--crop` 或精确 `--boxes-json`）：
   ```bash
   hanfont --json glyph from-image ./my_font \
     --image ./chars.png --chars "永明汉字" \
     --layout vertical_rtl --simplify 1.5 --smooth 0.22 \
     --verify-out ./work/verify.png
   ```
   - 若自动检测后仅需取其中几个特定框，可直接传入从 `detect` 得到的精确坐标：
     ```bash
     hanfont --json glyph from-image ./my_font \
       --image ./chars.png --chars "永明" \
       --boxes-json '[[120,80,110,115],[120,210,112,118]]' \
       --verify-out ./work/verify.png
     ```

---

### SOP-4：项目初始化、参数微调、笔画同步与底字派生

1. **初始化项目并导入内置 41 字骨架**：
   ```bash
   hanfont --json init ./my_font --name "HanSong" --zh-name "汉造宋体" --preset songti --seed
   ```
2. **精细调整正交字风参数**（6 套预设 `songti|heiti|yuanti|fangsong|kaishu|diaoban`）：
   ```bash
   hanfont --json style set ./my_font --h-weight 36 --v-weight 104 --terminal-family diaoban_knife --aspect-ratio 1.06
   ```
3. **笔画模板 2D 相似变换全库同步**：
   ```bash
   hanfont --json template apply ./my_font --key heng --all-type --apply-all-glyphs
   ```
4. **基于开源 TTF / OTF(CFF) 底字子集化、变形并合并本项目定制字**：
   ```bash
   hanfont --json derive --base SourceHanSansSC.otf --out ./derived.otf --text "永明汉字" --project ./my_font
   ```

---

## 三、常见故障自愈对照表（严禁盲目重试）

| 异常信号（来自 JSON 或核验图） | 根因定位 | 确定性修复动作 |
| :--- | :--- | :--- |
| `clipped_edges` 非空（笔画触边截断） | 手动 `--crop` 过紧或扫描分辨率过低 | 保持默认 `auto-expand` 开启（勿加 `--no-auto-expand`），将 `--crop` 四周外扩 15–30px，或将 `--dpi` 提高至 `300` 后重跑 |
| `aspect_ratio < 0.45` 或 `> 2.15`（偏旁拆分或双字粘连） | 排版方向选反（横排当竖排），或左右/上下结构间距过大 | 核对 `--layout`（古籍/竖排必用 `vertical_rtl`，现代横排用 `horizontal_ltr`）；若仍有粘连，用 `--boxes-json` 传入精调后的单字框 |
| 整页文字被合并成 1 个超大框 | 古籍版框/乌丝栏/表格线将多列连通 | 确保未关闭界栏去除（勿加 `--no-remove-rulers`），并用 `--crop` 排除最外层粗版框与天头地脚页码 |
| `Selected column(s) contain M char(s), expected N` | 列内含标点/印章/页码导致字数不一致 | 先看 `pdf detect --overlay-out` 中的编号，过滤掉印章/页码对应的框，将有效框列表通过 `--boxes-json` 传入 `pdf extract-chars` |
| `web capture` 报无浏览器或目标网页需登录 | 运行环境无 Chrome/Edge/Playwright 或页面有登录墙 | 引导用户在 Web Studio（`hanfont serve`）的大屏工作台使用「屏幕/标签页取帧」或 `Ctrl+V` 粘贴截图 |
| 单个字符笔画过细/断笔 | PDF 渲染 DPI 偏低 | 提高 `--dpi 300`，并将 `--simplify` 调小至 `1.2` |

---

## 四、Agent 交付前自检清单

在向用户汇报任务完成前，必须逐项确认以下 4 条全部满足：
- [ ] 全程未手写任何临时 PDF/图片裁切脚本，均通过 `hanfont --json` 流水线执行。
- [ ] 所有 PDF/多列取字任务均优先按列（`--columns`）多字同步提取，且 `completeness.all_ok == true`（或已对异常框通过 `--boxes-json` 修正并复核 `verify_path`）。
- [ ] 已执行 `hanfont --json build` 编译目标格式（TTF / OTF / WOFF2）且无报错。
- [ ] 已执行 `hanfont --json inspect` 核实最终字库包含全部目标汉字且元数据完整。

## 部件试拼（原型）

在新的空工程中复现 100 字宋体试验。结构表由本项目手写，见 `hanfont/compose.py` 的 `RECIPES`，没有外部 IDS 依赖。

```bash
hanfont --json init build/trial --name Trial --zh-name 试拼 --preset songti
hanfont --json glyph compose build/trial
hanfont --json build build/trial --formats ttf --out build --stem compose
hanfont --json inspect build/compose.ttf --audit --strict
```

可给 `glyph compose` 加 `--chars 休宋湖意回` 只试拼指定字。重复字符去重，已有字跳过，清单外字符会在写入前报错。结果可逐笔编辑。严格审计无法判定字形正误、粘连或重心，仍需看样张。

Python 可用 `from hanfont.compose import Composer, Component, compose`。调用 `compose("森")` 得到 GlyphRecord。自定义时用 `engine = Composer()`，以 `engine.register("甲", Component(strokes))` 注册参数笔画，再调用 `engine.compose("押", "⿰扌甲")`。支持嵌套 ⿰、⿱、⿲、⿳、⿴，全包围外框需用 frame 角色并把封口横放在最后。
