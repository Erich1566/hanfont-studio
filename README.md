# 汉造字 · HanFont Studio

**从古籍字样到可编辑的中文字体。** 在本地工坊里从书页取字、用部件拼字、逐笔修形，再把同一套骨架编译成 TTF、OTF 或 WOFF2。适合做古籍试排、专题字集和字体原型。

[快速开始](#快速开始) · [百字试拼](#百字试拼) · [按字表试拼](#按字表试拼) · [审计说明](#审计说明) · [工程手记](BENCHMARK-NOTES.md) · [命令行指南](AGENT_SKILL.md) · [贡献指南](CONTRIBUTING.md) · [变更记录](CHANGELOG.md)

![宋体修形前后对照，上排为原版，下排为修形版，底部为三个字号的月旁实渲](docs/proof/compare.png)

看「湖」右侧的月钩，再看「岩」中间的留白。上排取自 `4bb8db6` 的骨架，下排使用本地修形版。两排都由编译后的 TTF 经 FreeType 渲染。[打开原图](docs/proof/compare.png)按 100% 比例查看底部 24、48、96 px 字样。

> **当前范围**　基于 v1.2.3 的本地改进，尚未发布。41 条起步字形（含空格）与 100 个试拼配方没有重合。六种预设均通过这 100 字的五项审计。小字号仍需逐字校样，整书覆盖率与出版适用性有待核验。

## 快速开始

项目声明支持 Python 3.9 及以上。本轮使用 Python 3.12.3 和 Bash。在源码根目录安装并启动工坊，后续示例沿用同一虚拟环境。

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python hanfont_entry.py
```

已安装依赖时直接运行 `python hanfont_entry.py`。程序首次创建 `hanfont_workspace/`，载入 41 条起步字形，尝试在浏览器打开本地工坊。默认地址为 `http://127.0.0.1:8765/`，端口被占时看终端输出。再次启动会沿用工程。启动时还会尝试把离线指南写到当前目录的 `hanfont-skill/`。按 `Ctrl+C` 停止。

**先试一个「永」字。** 在工坊选「永」，拖动锚点调整收笔，切换宋体和黑体观察横竖粗细，再按 `Ctrl+S` 保存。也可以在「识图提风」粘贴有权使用的字样，或打开 PDF 按列框选。导入后先核对切片，再把合适的笔形存为模板。参见[工坊界面（v1.0）](docs/studio-ui-v1.0.png)与[快捷键和字风参数](hanfont/skills/README.md)。

## 百字试拼

在**新目录**里跑下面的命令，得到一个可继续编辑的宋体工程。这里省略 `--seed`，便于和[试拼字表](examples/trial100.txt)逐字对照。

每个工程只需运行一次 `init`。若目录已有 `project.json`、`style_template.json` 或 `glyphs/` 下的非隐藏 JSON 文件，初始化会退出 1 并保留原文件。继续使用已有工程时，先运行 `hanfont info build/trial` 查看设置和字形，再从需要的步骤开始。

```bash
hanfont init build/trial --name HanTrial --zh-name 汉造试拼 --preset songti
hanfont glyph compose build/trial
hanfont --json build build/trial --formats ttf,otf,woff2 --stem trial --charset examples/trial100.txt
for fmt in ttf otf woff2; do
  hanfont --json inspect "build/trial/dist/trial.$fmt" --check-metadata build/trial \
    --charset examples/trial100.txt --strict --render-all
done
```

预期新增 100 字，三个文件位于 `build/trial/dist/`。字体另含 `.notdef`，因此编译摘要的 `glyph_count` 为 101。逐条确认退出码为 0，每份检查报告应有 `data.coverage.mapped=100`、`data.metadata.passed=true` 和空的 `data.summary.failed_checks`。运行 `hanfont serve build/trial` 可在工坊继续校字。请把需要长期保留的工程放在构建目录之外。

`build --out 目录` 指定输出位置，`--stem` 只填文件主名，扩展名自动添加。例如 `--out build/export --stem "试拼 v1.2"`。主名去掉首尾空白后不能是空串、`.` 或 `..`，也不能含路径分隔符、冒号或 NUL。

只想试几个字，可在拼字时加 `--chars 湖朋森`。命令会跳过已有字形，缺配方时默认整批不写。配方支持左右、上下、左中右、上中下和全包围，支持嵌套。半包围与穿插结构尚待扩展。

### 复核交付文件

先把构建报告的 `data.outputs.ttf.sha256` 与检查报告的 `data.font_sha256` 比对，确认收到的 TTF 与导出文件逐字节一致。OTF 和 WOFF2 各有自己的摘要。再看 `data.metadata.passed`，确认字体里的中英文名称、版本、字重和行距等与指定工程的 `project.json` 一致。核对只读已保存的设置，不读取字形或模板，不能判定轮廓是否为最新版。

同一环境复编时请保持工程、构建参数和依赖版本一致。`build` 默认把创建和修改时间固定为 Unix 秒 0。可在命令前加 `SOURCE_DATE_EPOCH=1700000000` 指定时间，接受 1–10 位 ASCII 数字，范围为 0–2212122495。构建报告在 `data.source_date_epoch` 记录取值，`inspect` 在 `data.head.created_unix` 和 `modified_unix` 回读。时间戳不参与工程设置核对。

### 同一骨架，六种字风

![湖朋森品岩意回宋八字的宋体、黑体、圆体、仿宋、楷意、雕版对照](docs/proof/six.png)

每行对应一个 `--preset`，依次为 `songti`、`heiti`、`yuanti`、`fangsong`、`kaishu`、`diaoban`。看「回」的转角和「意」的层间距，可以分辨预设怎样处理相同的骨架。

在源码根目录运行 `python -m tools.proof`，可在 `build/proof/` 重建两版六体字体、[指标报告](docs/proof/metrics.json)和四张样张，包括宋体百字全表。图注默认使用 Noto Sans CJK 集合的简体中文字体（索引 2）。缺少默认字体时只生成字体与指标，另用 `--label-font 路径 --label-index 0` 指定单字面中文字体即可出图。

## 按字表试拼

手里有一段原文，先看工程已有多少字、部件能补多少字、哪些字还得另做。下面的 Bash 示例刻意保留三个缺字，用临时工程试排。可将 `sample.txt` 换成 [500 字抽样工具](tools/sample500.py) 的同名输出。

```bash
mkdir -p build
p=$(mktemp -d build/mixed.XXXXXX)
hanfont init "$p" --name Mixed --preset songti
hanfont glyph seed "$p" --chars 明
printf '明湖朋森品岩意回宋休体江昌湖學學𠀀，\n' > "$p/sample.txt"
hanfont glyph compose "$p" --charset "$p/sample.txt" --dry-run
hanfont --json glyph compose "$p" --charset "$p/sample.txt" --allow-partial > "$p/report.json"
hanfont build "$p" --formats ttf --stem mixed
hanfont inspect "$p/dist/mixed.ttf" --charset "$p/sample.txt" --audit --render-all
```

**预期覆盖 13/16。** 「明」已在工程中，新增 12 字。「學」出现两次，「𠀀」和全角逗号各一次，三个码位都没有配方。最后的报告应显示 `coverage` 失败。这里统计的是这份示例的唯一目标数。

- `--dry-run` 试拼但不写入。默认写入模式遇到未解决项退出 1，整批不写。`--allow-partial` 只写入成功项。试拼和允许部分写入时，退出 0 也可能有缺字。
- `report.json` 中的 `data.complete` 表示目标是否都已有或可拼。看 `planned_count` 和 `added_count` 区分可拼与实写。按 `failure_counts` 统计原因，按 `failures` 查码位、次数、配方和出错的部件或结构。`target_sha256` 可与成品覆盖报告对照。
- **正式导出**时给 `build` 加 `--charset 文件`。缺字会在生成轮廓前退出 1，JSON 的 `error.missing` 列全缺字。字表只指定必需字，不裁剪工程。即使不传字表，空工程、码位冲突和非豁免字符的空轮廓也会阻止导出。所有格式编码成功后才替换目标文件。

## 审计说明

先问目标文字能否映射，再看字形能否画出来，最后回到书页校对。

| 选项 | 检查内容 | 读结果 |
| --- | --- | --- |
| `--charset 文件` | 按最佳 Unicode cmap 核对 UTF-8 文本，忽略文件开头的 BOM 及全文空白，保留标点，繁简分计 | `data.coverage` 给出唯一目标数、已映射数、逐字缺失次数和两个文件的 SHA-256 |
| `--check-metadata 工程目录` | 按工程核对 `name`、`head`、`hhea`、`OS/2` 的指定字段 | 单独使用只报告差异。`data.metadata.issues` 列出表、字段、期望值和实测值，名称差异另附 ID 与语言 |
| `--audit` | 空轮廓、退化轮廓、左右越界、墨量分布、24/48/96 px 非空渲染 | 查看 `data.audit.checks` 中各项的 `status`、`checked` 和 `issues` |
| `--render-all` | 启用审计，把默认最多 64 个码位的渲染抽查扩展至全字体符合条件的码位 | 空格、控制符等豁免。字表只用于核对覆盖，不会缩小审计范围 |
| `--strict` | 启用审计，审计失败、指定字表有缺字或指定工程的元数据不符时退出 1。与 `--render-all` 同用时，无法完成渲染也失败 | 查看退出码、顶层 `ok` 和 `data.summary.failed_checks`。单看 `audit.passed` 会漏掉 `coverage` 和 `metadata` |

普通 `inspect` 读取字体信息和 SHA-256。单用 `--charset` 或 `--check-metadata` 不会启用审计，此时分别看 `data.coverage.complete` 或 `data.metadata.passed`，没有 `data.summary`。`--min-contour-area` 和 `--max-gray-cv` 也能启用审计，默认阈值为 0.000004 em² 和 0.65。

启用审计后，`data.summary.passed` 汇总字形、指定字表、工程元数据和所要求的渲染结果。`--audit` 只报告，检查未通过仍可退出 0。加 `--strict` 后，顶层 `ok` 与汇总结论一致。例如 `failed_checks` 为 `["degenerate", "coverage"]` 时，分别查看 `data.audit.checks.degenerate.issues` 和 `data.coverage.missing` 中的码位。执行错误返回 `error`，单字轮廓读取异常另附检查阶段、码位和字形名。

字表为空或含汉字变体选择符时会报错。映射到空轮廓的字可能计入覆盖，需同时看空白检查。灰度样本不足会标为 `insufficient`，默认渲染不可用会标为 `skipped`，两者通常不触发严格失败。

百字试验另测部件净距与八个字的连通区域、封闭内白。六体合计，净距低于 20 设计单位的组合从原版的 **56/600 降至 0/600**。窗口 1 相对 `91dd8cf`，24 px 异常从 **14/48 降至 0/48**，48 和 96 px 仍为 0/48。换到 25 px，宋体和雕版的「朋」、仿宋的「湖」仍需复核。[查看逐体结果与相邻字号反例](BENCHMARK-NOTES.md#2026-12-30-窗口1)。

## 工程架构

| 环节 | 模块与数据 |
| --- | --- |
| 取样 | `sources.py` 读取 PDF 或网页，`layout.py` 定位行列，`vision.py` 提取字风与轮廓 |
| 造字 | `library.py` 提供种子，`compose.py` 根据表意文字描述序列（IDS）分配空间，`styles.py` 和 `strokes.py` 把骨架展开为轮廓，`stroke_templates.py` 复用笔形 |
| 编辑 | Web 工坊与 CLI 共用 `project.py`。工程目录保存 `project.json`、逐字的 `glyphs/*.json` 和可选的 `style_template.json` |
| 输出 | `compiler.py` 合并重叠轮廓，生成字体。`derive.py` 可将定制字合入允许修改的底字 |
| 验收 | `inspector.py` 读取成品，`metadata.py` 提供编译与核对共用的字段，`coverage.py` 核对目标文本，`audit.py` 检查字形，`tools/` 生成对照与抽样清单 |

脚本接入可从 `hanfont --json schema` 开始。[命令行指南](AGENT_SKILL.md)包含 PDF 按列取字、核验拼图和自定义部件示例。在源码根目录运行 `python -m unittest discover -s tests`。窗口 2 第三轮在 Linux 上 **77/77 通过**，无跳过。尚未验证 Windows 实机与单文件 EXE。

## 与芸窗、芸窗文库的校字闭环

以下是建议的文件交接流程，尚未联调。

1. **芸窗文库提供定本。** 固定书名、版本和正文，另存 UTF-8 目标字表，保留异体字、标点及其所在页列，记录素材授权。
2. **汉造字给出缺字单和试排字体。** 按字表检查成品，把缺字、可疑轮廓和人工校字结论关联到码位与原页。每次交付附字体、样张及带哈希的审计报告。
3. **芸窗用原文试排。** 在实际字号下检查字体回退、粘连与断笔。把版本、页列、码位、字号和截图回传，修字后用同一份原文复测，由文库留存确认记录。

## 路线图

- **先校小字。** 复查 20–32 px 的「湖、朋、晶、泪」，并试排「森、章、意」的层间疏密。
- **再抽 500 字。** 确认定本、首期目标表、常用字表和风险字表后，按[抽样方案](BENCHMARK-NOTES.md)记录缺字与修形工时。
- **最后做整书试排。** 依据实测工时安排扩字，补半包围、穿插与异体字处理，再验证跨平台显示与打包。

代码采用 [MIT 许可](LICENSE)。底字、图版、文本和派生字体的使用与分发条件需分别核对。
