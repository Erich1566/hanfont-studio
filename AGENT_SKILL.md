# 汉造字 HanFont Studio · Agent 命令行指南

本指南对应 v1.2.3 之后的未发布源码。包版本仍为 `1.2.3`，旧版同名命令的选项可能不同。先用 `hanfont --json schema` 查看当前能力，具体参数及互斥关系以子命令帮助为准，例如 `hanfont glyph compose --help`。单文件程序可将命令中的 `hanfont` 换成可执行文件路径。

源码自检命令为 `python -m unittest discover -s tests`。窗口 2 第三轮在 Linux、Python 3.12.3 下通过 77/77，未跳过测试。

## 一、开始前

- 以下示例使用 Bash。自动处理时将 `--json` 放在子命令前，读取 stdout 的单个 JSON 对象，同时检查退出码。`--help`、`--version` 输出文本，`serve` 启动常驻服务。
- 成功通常返回 `ok=true`、`command` 和 `data`。执行错误退出 1，读 `error.code` 与 `error.message`。拼字被拒时还可读 `data.failures`。严格检查未通过也退出 1，返回 `ok=false` 和完整的 `data` 报告。
- PDF、网页和图片示例是三种独立入口。请替换示例路径、列号、坐标与文字，确认素材可用。各流程先在新目录初始化一次。已有工程用 `hanfont --json info ./my_font` 查看。遇到已有工程设置、字风模板或字形 JSON 时，`init` 退出 1，返回 `FileExistsError`，不会写入起步字形。

```bash
hanfont --json init ./my_font --name HanSong --zh-name 汉造宋体 --preset songti
```

取字优先使用内置检测和按列批量矢量化，避免手写脚本猜坐标。按 `pdf info` → `pdf detect` → `pdf extract-chars` 核对页码、阅读顺序、字框和核验图。界栏去除、偏旁保护和触边扩框仍可能误判。**取字命令会写入工程并替换同码位字形，完整度告警不会阻止写入。** 先在临时工程复核，再决定是否采用。

## 二、标准作业流程（SOP）

### SOP-1 从 PDF 按列取字

> 适用场景：古籍扫描 PDF、书法碑帖 PDF、字体样张 PDF、排版文档 PDF。

1. **探测 PDF 页数与尺寸**
   ```bash
   hanfont --json pdf info ./source.pdf
   ```
   - 读取 `data.page_count` 与推荐清晰度 `data.recommended_dpi`（默认 `250`，细笔画或小字号改用 `300`）。

2. **按列自动检测并输出带编号的检测图**
   ```bash
   hanfont --json pdf detect ./source.pdf \
     --page 1 --dpi 250 --layout vertical_rtl \
     --overlay-out ./work/page1_detect.png
   ```
   - 用 `--crop x,y,w,h` 圈定正文时，后续按列提取要沿用相同的页码、DPI、布局和裁剪区。坐标按渲染图像的像素计。竖排从右到左用 `vertical_rtl`，从左到右用 `vertical_ltr`。
   - 在 `data.columns` 中查看每一列的 `col_index`（列号，1 起始）、`char_count`（该列字数）、`bbox` 与 `boxes`。
   - 若 `data.warning_count > 0`，按顺序将 `data.diagnostics` 中 `ok=false` 的项与 `data.boxes` 对照，并查看 `page1_detect.png` 核实列号与文字顺序。

3. **从指定列同步提取字体风格模板（可选，用于统一整库字风）**
   ```bash
   hanfont --json pdf extract-style ./my_font \
     --pdf ./source.pdf --page 1 --dpi 250 \
     --layout vertical_rtl --columns 1,2
   ```

4. **按列多字同步矢量化入库 + 生成完整度核验拼图**
   ```bash
   hanfont --json pdf extract-chars ./my_font \
     --pdf ./source.pdf --page 1 --dpi 250 \
     --layout vertical_rtl --columns 1,2 \
     --chars "天地玄黄宇宙洪荒" \
     --simplify 1.5 --smooth 0.22 \
     --verify-out ./work/page1_verify.png
   ```
   - `--chars` 忽略空白，按 `--columns` 给出的列号顺序、竖排列内从上到下与字框一一对应。示例假设两列共八字。重复码位只保留最后写入的字形，`data.added_count` 统计处理的记录数。
   - 检查 `data.completeness.all_ok` 和 `data.verify_path` 指向的拼图。若有告警，按 `data.completeness.warnings` 中的 `char`、`box` 和 `warnings` 定位，修正后重跑。在 `pdf detect` 的 `data.diagnostics` 中查看检测框的 `clipped_edges`、`aspect_ratio` 和 `ink_ratio`。提取时框可能自动扩展。

5. **核验通过后渲染样张、编译并检查交付文件**
   ```bash
   printf '天地玄黄宇宙洪荒\n' > ./work/target.txt
   hanfont --json preview ./my_font --text "天地玄黄宇宙洪荒" --out ./my_font/specimen.svg --png ./my_font/specimen.png
   hanfont --json build ./my_font --formats ttf,otf,woff2 --stem HanSong-Regular --charset ./work/target.txt
   for fmt in ttf otf woff2; do
     hanfont --json inspect "./my_font/dist/HanSong-Regular.$fmt" --check-metadata ./my_font \
       --charset ./work/target.txt --strict --render-all
   done
   ```

   逐条检查结果。任一格式失败都要复核。脚本需要遇错停止时可在 Bash 脚本开头加 `set -e`。工程默认输出到 `dist/`，改目录用 `--out`。`--stem` 只填文件主名。去掉首尾空白后不能是空串、`.` 或 `..`，也不能含路径分隔符、冒号或 NUL。

### 读取构建和检查报告

- 将 `data.outputs.ttf.sha256` 与对应文件的 `data.font_sha256` 比对。其他格式换用相应键。同环境复编时保持工程、参数和依赖一致。`build` 默认使用 Unix 秒 0，可用环境变量 `SOURCE_DATE_EPOCH` 指定 1–10 位 ASCII 数字（0–2212122495）。查看 `data.source_date_epoch` 与成品 `data.head.created_unix`、`data.head.modified_unix`。
- 普通 `inspect` 读取字体信息。`--check-metadata 工程目录` 将 `name`、`head`、`hhea`、`OS/2` 的指定字段与已保存的 `project.json` 对照，查看 `data.metadata.passed` 与 `issues`。不核对字形、模板或时间戳。`--charset 文件` 检查映射，查看 `data.coverage.complete` 和 `missing`。仅指定其中一项或两项时没有 `data.summary`，发现差异也可退出 0。
- `--audit`、`--strict`、`--render-all`、`--min-contour-area` 或 `--max-gray-cv` 均启用审计。`--render-all` 将渲染范围扩至全部非豁免映射，字表不限制审计范围。看 `data.summary.failed_checks` 汇总失败项。`data.audit.passed` 只涵盖五项字形检查，可能漏掉缺字、元数据差异和全量渲染未完成。未加 `--strict` 时检查不通过仍可退出 0。单字轮廓测量异常会在 `error` 里标明阶段、码位和字形名。
- 在 `data.audit.checks` 中按最佳 Unicode cmap 的码位计数，豁免空格、控制符、变体选择符等。检查空轮廓、少于 3 个不同点、零宽高、未闭合或面积低于 0.000004 em² 的轮廓。左右各允许超出字宽 0.02 em。各项 `count` 为问题码位总数，`issues` 默认最多 30 条，余项由 `truncated` 标记。
- 灰度取非空且无退化轮廓的字形有向面积之和的绝对值除以 UPM²。按 15% 和 30% 分疏、中、密，查看各档与整体均值、总体标准差和变异系数 CV。整体 CV 超过 0.65 时失败，并列出相对均值偏差超过阈值的字。重叠笔画可能重复计量，混合文字需按项目调整阈值。
- Pillow 在 24、48、96 px 等距抽查最多 64 个码位。渲染不可用时看 `skipped` 的原因。灰度样本不足 5 个或均值为零时标记 `insufficient`。默认严格检查允许这两种状态。指定 `--strict --render-all` 后，全量渲染不可用也会失败。

---

### SOP-2 从网页 URL 提取风格或批量取字

1. **抓取网页截图（自动调用本机 Edge/Chrome/Chromium 或 Playwright）**
   ```bash
   hanfont --json web capture "https://example.com/specimen" \
     --out ./work/web_page.png --width 1440 --height 1080
   ```
   - 如需长页面可加 `--full-page`。Playwright 支持整页截图，系统浏览器命令行回退时只把视口高度提高到至少 2400。先检查 `data.engine` 和实际截图尺寸再取坐标。
2. **指定正文区提取字风模板**
   ```bash
   hanfont --json master from-image ./my_font \
     --image ./work/web_page.png --crop 120,180,960,420 --layout horizontal_ltr
   ```
3. **多字同步矢量化入库 + 核验拼图**
   ```bash
   hanfont --json glyph from-image ./my_font \
     --image ./work/web_page.png --crop 120,180,960,420 \
     --layout horizontal_ltr --chars "永明汉字造设计韵" \
     --verify-out ./work/web_verify.png
   ```

---

### SOP-3 从单张清晰图片提取风格与多字同步矢量化

1. **提取字风模板（默认保存 `style_template.json` 和工程字风，`--dry-run` 只分析）**
   ```bash
   hanfont --json master from-image ./my_font --image ./sample.png --layout vertical_rtl
   ```
2. **多字同步矢量化**（支持 `--columns`、`--crop` 或精确 `--boxes-json`）
   ```bash
   hanfont --json glyph from-image ./my_font \
     --image ./chars.png --chars "永明汉字" \
     --layout vertical_rtl --simplify 1.5 --smooth 0.22 \
     --verify-out ./work/verify.png
   ```
   - 若自动检测后仅需取其中几个特定框，可直接传入原图像素坐标 `[x,y,w,h]`，以下坐标仅作示例。
     ```bash
     hanfont --json glyph from-image ./my_font \
       --image ./chars.png --chars "永明" \
       --boxes-json '[[120,80,110,115],[120,210,112,118]]' \
       --verify-out ./work/verify.png
     ```

---

### SOP-4 项目初始化、参数微调、笔画同步与底字派生

1. **新建独立示例工程并导入 41 条起步记录（含空格，`schema` 的 `data.starter_chars` 只列其余 40 条）**
   ```bash
   hanfont --json init ./seed_font --name "HanSong" --zh-name "汉造宋体" --preset songti --seed
   ```
2. **精细调整正交字风参数**（6 套预设 `songti|heiti|yuanti|fangsong|kaishu|diaoban`）
   ```bash
   hanfont --json style set ./seed_font --h-weight 36 --v-weight 104 --terminal-family diaoban_knife --aspect-ratio 1.06
   ```
3. **笔画模板 2D 相似变换全库同步**
   ```bash
   hanfont --json template apply ./seed_font --key heng --all-type --apply-all-glyphs
   ```
4. **用允许修改的 TTF 或 OTF/CFF 底字派生字体。`--project` 会合入该工程的全部字形，子集还会保留底字中可用的 `--text` 字符**
   ```bash
   hanfont --json derive --base ./base.ttf --out ./derived.ttf --text "永明汉字" --project ./seed_font
   ```

---

## 三、按告警排查

| 异常信号（来自 JSON 或核验图） | 可能原因 | 建议操作 |
| :--- | :--- | :--- |
| `clipped_edges` 非空（笔画触边疑似截断） | 手动 `--crop` 过紧或扫描分辨率过低 | 保持默认 `auto-expand` 开启（勿加 `--no-auto-expand`），将 `--crop` 四周外扩 15–30px，或将 `--dpi` 提高至 `300` 后重跑 |
| `aspect_ratio < 0.45` 或 `> 2.15`（偏旁拆分或双字粘连） | 排版方向选反（横排当竖排），或左右/上下结构间距过大 | 核对 `--layout`（竖排按列序选 `vertical_rtl` 或 `vertical_ltr`，现代横排用 `horizontal_ltr`）。若仍有粘连，用 `--boxes-json` 传入精调后的单字框 |
| `ink_ratio < 0.015`（墨迹过少） | 空白或噪点 | 核对字框是否覆盖目标字，再裁定正文范围 |
| 整页文字被合并成 1 个超大框 | 古籍版框/乌丝栏/表格线将多列连通 | 确保未关闭界栏去除（勿加 `--no-remove-rulers`），并用 `--crop` 排除最外层粗版框与天头地脚页码 |
| `Selected column(s) [1, 2] contain M detected char(s), expected N` | 列内含标点/印章/页码导致字数不一致 | 先看 `pdf detect --overlay-out` 中的编号，过滤掉印章/页码对应的框，将有效框列表通过 `--boxes-json` 传入 `pdf extract-chars` |
| `web capture` 报无浏览器或目标网页需登录 | 运行环境无 Chrome/Edge/Playwright 或页面有登录墙 | 引导用户在 Web Studio（`hanfont serve ./my_font`）的大屏工作台使用「屏幕/标签页取帧」或 `Ctrl+V` 粘贴截图 |
| 单个字符笔画过细/断笔 | PDF 渲染 DPI 偏低 | 提高 `--dpi 300`，并将 `--simplify` 调小至 `1.2` |

---

## 四、Agent 交付前自检清单

按实际使用的流程核对。

- [ ] 全程未手写任何临时 PDF/图片裁切脚本，均通过 `hanfont --json` 流水线执行。
- [ ] 所有 PDF/多列取字任务均优先按列（`--columns`）多字同步提取，且 `completeness.all_ok == true`（或已对异常框通过 `--boxes-json` 修正并复核 `verify_path`）。
- [ ] 已用 `build` 编译所需格式（TTF / OTF / WOFF2），并保留各文件的 SHA-256。
- [ ] 对每个工程编译产物运行 `inspect`，带 `--check-metadata 工程目录 --strict --render-all`，有目标字表时加 `--charset 文件`。核对摘要、检查结果并目检样张。

## 五、部件试拼（原型）

在源码根目录用新工程复现 100 字宋体试验。若已运行首页示例，请为本例另选工程路径。离线解包目录不含示例字表。结构表由本项目手写，见 `hanfont/compose.py` 的 `RECIPES`，没有外部 IDS 依赖。

```bash
hanfont --json init build/trial --name Trial --zh-name 试拼 --preset songti
hanfont --json glyph compose build/trial
hanfont --json build build/trial --formats ttf --out build --stem compose --charset examples/trial100.txt
hanfont --json inspect build/compose.ttf --check-metadata build/trial --charset examples/trial100.txt --strict --render-all
```

可给 `glyph compose` 加 `--chars 休宋湖意回` 只试拼指定字。重复字符去重，已有字跳过，其余字符缺配方时默认在写入前报错。结果可逐笔编辑。严格审计无法判定字形正误、粘连或重心，仍需看样张。

Python 可用 `from hanfont.compose import Composer, Component, compose`。调用 `compose("森")` 得到 GlyphRecord。自定义时用 `engine = Composer()`，以 `engine.register("甲", Component(strokes))` 注册参数笔画，再调用 `engine.compose("押", "⿰扌甲")`。支持嵌套 ⿰、⿱、⿲、⿳、⿴，全包围外框需用 frame 角色并把封口横放在最后。

### 按目标字表规划、补字和交付

用 UTF-8 原文或抽样输出替换 `sample.txt`。先跑 `hanfont --json glyph compose build/trial --charset sample.txt --dry-run`。`--charset` 与 `--chars` 互斥。字表按 UTF-8 读取，去掉开头 BOM 和全文空白，保留标点，拒绝空表和汉字变体选择符。`--chars` 按字面取字符。已有字形计入 `skipped_count`，不会校验其轮廓。对照 `data.target_sha256` 与成品 `data.coverage.target_sha256` 确认两次检查使用了同一输入。

- `data.required` 等于已有数、`planned_count` 与 `failures` 条数之和。`data.complete=false` 时看 `failure_counts` 和逐字 `failures`。原因包括缺配方 `no_recipe`、缺部件 `unknown_component`、不支持的结构 `unsupported_structure` 和配方错误 `invalid_ids`。后几类可按 `ids` 与 `token` 定位。
- 去掉 `--dry-run` 执行写入。有未解决项时默认退出 1，返回 `ok=false`、`error` 和 `data`，整批不写。允许部分写入时改用 `--allow-partial`，不能与 `--dry-run` 同用。此模式和 `--dry-run` 可在目标不全时返回 0。以 `added_count` 核对实写数量。
- 正式编译时加 `--charset sample.txt`。缺字会阻止导出并返回 `error.missing`。补齐后重编，参照上例对每个成品运行 `inspect`，使用同一份字表与工程目录。
