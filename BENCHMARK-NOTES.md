# 汉造字工程手记 · 2026-12-29

## 当前状态

`benchmark-20261229` 在 v1.2.3 之后的本地改动尚未发布。窗口 2 第四轮从 `66b05f9` 的 **77/77** 到 **83/83**，无跳过。当前用法见[首页](README.md)和[命令行指南](AGENT_SKILL.md)，改动摘要见[变更记录](CHANGELOG.md)。

以下按轮次保留当时的基线、失败案例、验证命令和测试数。当前[六体指标](docs/proof/metrics.json)对应窗口 1 修形后的结果。窗口 2 保留 41 条起步记录（含空格）、56 个部件键和 100 个配方，未扩字。历史示例中的 `build/` 路径为本机产物，复跑时请用新目录。

## 开工盘点与验收计划

在 `benchmark-20261229` 本地分支，起点 `4bb8db6`（v1.2.3），工作区原先干净。先查阅 README、模块与 CLI、测试、两份工坊截图、旧示例工程及打包配置。代码和样张的变更在这份计划之后进行。

- 41 条内置种子，旧示例 39 条。56 个部件键含内部变体，100 个独立配方（左右 60、上下 25、左中右 4、上中下 4、全包围 7）。CLI 跳过已有字形。没有《四书章句集注》定本、常用字表或首期 3,440 字清单。不能把试拼数量当覆盖率。
- 原实现按骨架包围框线性拉伸，左右与上下各共用一组间隙。月的左撇与钩锋在窄格内收缩，右侧内横近乎封死，湖尤其明显。宋体百字目检还见主的点压横、品的双口挤迫、晶的日偏扁、章的立偏平、宀与下部疏离。旧 docs/specimen-v1.0.png 实际展示编辑界面，不能作六体字样证据。
- Python 3.12.3，离线 pip 缓存安装依赖，`python -m unittest discover -s tests` 基线 37/37。原 README 与 Windows 工作流只跑主测试文件。审计五项默认渲染上限 64，跳过和样本不足不会让 strict 失败。旧版同批 TTF 全量探测 24/48/96 px，宋体通过，墨量均值 0.162702，CV 0.201209。六体中黑体「森」有退化轮廓，其余五体通过。基线工程暂存忽略目录 build/before*。

**选择深度路线。** 先保留同配方、同渲染环境的对照，改位置变体、相邻边缘避让、嵌套与包围结构。用成品字体腔隙和间距等可复测量、六体审计与全表样张复核，记录反例。再补目标文本覆盖报告与抽样工具、测试、复现命令及中文首页。保留 CLI、API 和原工坊编辑流程。只做本地验证，不操作下游、发布或远端。

## 研究依据

- [FontForge 验证窗口](https://fontforge.org/archive/validation.html) 将问题定位到字形，[Glyphs 智能部件](https://glyphsapp.com/learn/smart-components) 让同一部件按位置调形。这里将字形异常、笔画空间和人工校字分开记录。保留可编辑骨架，按角色换形。
- [思源宋体](https://github.com/adobe-fonts/source-han-serif#building-the-fonts-from-source)与[思源黑体](https://github.com/adobe-fonts/source-han-sans#building-the-fonts-from-source)公开源文件与构建命令。[霞鹜文楷](https://github.com/lxgw/LxgwWenKai)区分字形版本、反馈入口与授权。项目的验收物应包括配方、确定的字表版本、环境、产物样张、缺字与例外清单以及各层授权。
- 永乐字体以[广东省博物馆介绍的方正文沁永乐大典体](https://www.gdmuseum.org.cn/cn/col48/17812)为案例，借鉴从特定卷册归纳笔画再复用声旁的做法。[武英殿本检索示例](https://homeinmists.ilotus.org/kangxi/)将字头与页码关联。应能回查到版本、页、列、框与人工校对记录。没有导入这些字形、图版或数据库。
- [zi2zi](https://github.com/kaonashi-tyc/zi2zi)研究图像风格迁移，[CalliGAN](https://arxiv.org/abs/2005.12500)利用部件信息约束结构。[Unicode IDS 文献](https://www.unicode.org/irg/docs/n0584-IDS.pdf)描述抽象组合关系。IDS 本身不给出光学间距。汉造字适合把古籍取样、显式结构、可改笔画和可追踪质检串起来。没有训练模型，也不把图像相似当作字形正确的证明。

## 初轮交付（91dd8cf）

在本地分支 `benchmark-20261229` 续接 `4d70c7b`，沿用 v1.2.3 版本号。交付了可复跑的百字六体对照、按指定文本查缺字的 CLI、500 字抽样工具及[中文首页](README.md)。未推送、发版、部署或产生付费调用。

**结论**　保持原有 100 个配方，六体全部通过五项成品审计。部件净距小于 20 设计单位的组合从 56 个降到 0 个。最值得继续查的是 24 px 的「湖」，六体的墨块数都少于预期。建议先做小字号复核，再用定本抽样估算扩字工时。

### 证据与复现

从 `4bb8db6` 的本地归档重新运行原版拼字，逐条比对[基线快照](tests/fixtures/4bb8db6.jsonl)，100 个字的顺序、IDS 和笔画数据一致。打样时，原版读快照，修形版实时拼字，两组共用当前编译器和渲染环境。这样比较的是骨架与修形效果，旧版发行二进制未参与比较。

在源码根目录使用已有虚拟环境复现。以下对比需在同一版代码和环境中先生成参考输出，再在新目录重建。复现本节历史数据用 `91dd8cf`。

```bash
.venv/bin/python -m unittest discover -s tests
.venv/bin/python -m tools.proof --out build/proof
.venv/bin/python -m tools.proof --out build/check-proof
diff -qr build/proof build/check-proof
```

Linux，Python 3.12.3，fontTools 4.69.1，Shapely 2.2.0，Pillow 10.2.0，FreeType 2.13.2，NumPy 2.5.5，OpenCV 5.1.0，未装可选的 skia-pathops。`tools.proof` 固定 `SOURCE_DATE_EPOCH=1700000000`。本机图注使用 `/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc` 的索引 2。换机可传 `--label-font` 和 `--label-index`。没有图注字体时只输出字体和指标。

| 本地产物 | 用途 |
| --- | --- |
| `build/proof/metrics.json` | 当时的完整指标（当前快照已更新），含环境、字体与字表 SHA-256、各项检查、净距、钩锋及异常码位 |
| `build/proof/fonts/` | 两版各六个 TTF，字样直接用这 12 份字体渲染 |
| `build/proof/compare.png` | [七字前后对照](docs/proof/compare.png)，1680 × 922，底部查看月旁三档字号 |
| `build/proof/trial-before.png`、`build/proof/trial-after.png` | 宋体 10 × 10 通览，均为 1680 × 1980，按[试拼顺序](examples/trial100.txt)标注码位 |
| `build/proof/six.png` | [六体同字](docs/proof/six.png)，1680 × 1340，每体八字，观察封口、转角和层间留白 |

四张 PNG 均已打开目检，图注和字样可读。「岩」山底和石横之间已有白隙，「品」「晶」上部收窄，底部两个部件分开。「森」上木仍显扁，建议连同「章」「意」的层间疏密一起做正文试排。两张精选图和 JSON 合计约 412 KiB，位于 `docs/proof/`。全表、字体及其余构建物留在 Git 忽略的 `build/`。

## 初轮质量对照

数据来自 `build/proof/metrics.json` 的 `before` 和 `after`，箭头左侧为原版。每体 100 字，六体合计 **600 个字与预设的组合**。两版各体在试拼字表上的 `coverage.mapped/required` 都是 100/100。本次没有新增覆盖，也没有测得常用字、3,440 字目标表或任何古籍的覆盖率。

| 预设 | 五项审计 | 最小净距 | 净距 < 20 的字数 | 24 px 异常数（每体 8 字） | 修形后 24 px 待复核 |
| --- | --- | ---: | ---: | ---: | --- |
| 宋体 songti | 通过 → 通过 | 0 → 33.422 | 9 → 0 | 3 → 2 | 湖、朋 |
| 黑体 heiti | 失败 → 通过 | 14.870 → 26.280 | 2 → 0 | 3 → 3 | 湖、晶、泪 |
| 圆体 yuanti | 通过 → 通过 | 0.796 → 20.306 | 20 → 0 | 2 → 1 | 湖 |
| 仿宋 fangsong | 通过 → 通过 | 10.929 → 40.438 | 1 → 0 | 3 → 3 | 湖、朋、泪 |
| 楷意 kaishu | 通过 → 通过 | 6.279 → 29.348 | 8 → 0 | 4 → 3 | 湖、岩、泪 |
| 雕版 diaoban | 通过 → 通过 | 0 → 22.208 | 16 → 0 | 6 → 2 | 湖、朋 |

**成品审计。** 原版黑体「森」U+68EE 出现面积过小、点数不足、零高度的退化轮廓，参与墨量统计的字只有 99 个。修形后六体的 `blank / degenerate / overflow / gray / render` 各检查 100 个码位，均为 `pass`。渲染覆盖 24、48、96 px，只要求有非零像素。宋体 `audit.checks.gray.overall` 的墨量均值由 0.162702 变为 0.160294，变异系数由 0.201209 变为 0.198580，整体略淡、离散度略降。审计阈值未放宽。

**部件净距。** `min_gap` 取施加字风后、去重叠前不同末级部件之间的最小墨迹距离，按 1000 UPM 计。曲线先离散化，20 是本批试拼的筛查线。零距离从 8/600 降至 0/600，原版涉及宋体「岩」和雕版「泊油品晶岩回围」。圆体最小值仅比筛查线多 0.306，换字重后要重测。这项检查不判断同一部件内的笔画关系。

**月钩。** 在宋体成品固定窗口中，比较竖干与钩部的最左墨迹。按 `hook_px` 的朋左、朋右、肝左、肚左、肤左、湖右顺序，96 px 从全部 0 变为 **8、8、7、7、7、6 px**。48 px 从全部 0 变为 3–4 px，24 px 从 −1 至 0 变为全部 1 px。负值表示钩部左缘比参照竖干更靠右。小字号的一像素变化易受栅格化影响。

**连通区域与内白。** `raster_mismatches` 仅抽查「湖朋晶品回岩泪森」，与六体展示图选字不同。灰度掩模以 128 为界，墨迹按八邻域、内白按四邻域计数，忽略小于 4 像素的区域。六体合计，24 px **21/48 → 14/48**，48 px **8/48 → 0/48**，96 px **8/48 → 0/48**。宋体「朋」在 24 px 由原先符合预期变为只剩 3 个可计内白（预期 4 个）。黑体「晶」「泪」也新增告警。需对照原尺寸辨别粘连、断笔和阈值过滤。打样工具只把修形后的覆盖与五项审计、净距、96 px 连通性列为失败条件，24 和 48 px 结果供复查。

## 变更清单

| 文件 | 改动 |
| --- | --- |
| `hanfont/compose.py`、`strokes.py` | 按相邻部件与位置调整间隙、月旁撇钩、木旁落点、品字形上部及包围内缩。横折钩可设置钩喉深度，保留默认值 |
| `hanfont/coverage.py`、`inspector.py`、`cli.py` | 增加 `--charset`、`--render-all` 与 JSON 字段。缺字和要求全量渲染却不可用时，严格模式的终端摘要与退出码一致 |
| `examples/trial100.txt`、`tests/fixtures/4bb8db6.jsonl` | 固定试拼顺序与原版骨架，避免旧工程已有字形干扰对照 |
| `tools/proof.py`、`quality.py`、`sheets.py`、`sample500.py` | 同环境重编、几何与像素诊断、排样、分层抽样。打样日志分别打印审计结果和各字号异常数 |
| `tests/test_{audit,coverage,sample,trial}.py`、`.github/workflows/build-exe.yml` | 增加字表、抽样、六体、重复编译和 CLI 回归。Windows 工作流改用测试发现 |
| `build_exe.bat`、`hanfont.spec` | 本地安装步骤与工作流统一，从项目依赖中补入 pypdfium2。EXE 配置改带离线速查，避免引用未打包的仓库图片。仅做静态检查和模拟资源解包 |
| `README.md`、`docs/proof/`、`AGENT_SKILL.md`、`hanfont/skills/` | 首页展示真实样张，保留离线速查，统一命令行审计说明，记录芸窗与芸窗文库的交接建议 |

## 验证记录与边界

- **48/48 通过**，无跳过。基线 37 项，交接时 46 项，收尾补了严格模式缺字文本摘要和默认抽查 64 字与全量 100 字的对照测试。
- 独立重建目录与 `build/proof/` 逐字节一致，含 12 份 TTF、4 张 PNG、1 份 JSON。固定时间戳另测五字工程保存及重载后的 TTF、OTF、WOFF2 一致性。没有跨环境可复现性承诺。
- 实跑首页百字 CLI，在空工程新增 100 字，再拼「湖朋森」跳过 3 字。宋体三种格式逐个执行 `--charset examples/trial100.txt --strict --render-all`，均为 100/100 且五项通过。六体对照只测 TTF。
- 启动入口用临时目录验证首次创建与重启复用 41 条种子，模拟端口选择、服务和浏览器启动。未实测浏览器交互或全新环境安装。
- 未构建 EXE，未运行 Windows 实机、GitHub Actions、macOS、跨平台安装、系统字体回退或纸样校对。未验证 skia-pathops 路径。字表按单码位检查，含汉字变体选择符的输入会拒绝，复杂排版、字形正误及版本异文仍需人工复核。
- 未取得《四书章句集注》定本与真实抽样清单，未做 500 字实抽、3,440 字生产或芸窗、芸窗文库联调。未引入外部字库或训练模型。

## 下一步建议 · 500 字抽样与成本

**先做一轮宋体校样。** 请文库选定卷册版本，区分正文、注文、标点与异体字，归档原文、授权和页列索引。准备四个 UTF-8 纯文本文件，不带列名、注释或频次数字。`targets.txt` 为拟定的首期 3,440 字总表，至少需有 500 个不同码位。`corpus.txt` 保留定本正文的重复次数。`common.txt` 取约定版本的常用字。`risk.txt` 收录密集、嵌套、罕见部件、半包围和易混异体等需重点复核的字。先单列变体序列，避免丢失版本信息。

以下路径为待提供的输入示例。工具只生成队列，不生成字形。检查命令假设已完成[百字试拼](README.md#百字试拼)，用百字字体检查 500 个不同码位预期退出 1。

```bash
.venv/bin/python -m tools.sample500 \
  --targets inputs/targets.txt --corpus inputs/corpus.txt \
  --common inputs/common.txt --risk inputs/risk.txt \
  --seed hanfont-500-v1 --out build/sample500
.venv/bin/python -m hanfont --json inspect build/trial/dist/trial.ttf \
  --check-metadata build/trial --charset build/sample500/sample.txt --strict --render-all
```

按目标表交集依次取 **风险 75 → 正文高频 200 → 常用 100 → 正文出现 0 或 1 次的低频字 125**。每步去除已选字，高频按出现次数降序、同频按码位升序，其余按种子和字符的 SHA-256 排序。各层不足时最后从剩余目标补为 `reserve`。本机以 900 个合成码位跑两遍，输出字节一致，共 500 个不重复码位，四层达到计划配额。

保存 `sample.txt` 及 `review.json` 的输入哈希、种子、实际分组和频次。拿百字字体试查更大的样本应预期缺字，保留失败报告。逐行另记来源页列与框、是否已有字形、24/48/96 px 复核结论、修形分钟数及复核人。芸窗回传原文试排截图，文库按同一版本验收。报告须分列缺字、错形、需微调与通过。风险字有意超采，不能用样本通过率外推整库。全表映射覆盖应直接用总表跑 `--charset`。

**工时预算为假设，尚无实测单价。** 先从四层抽取合计 50 字试记时，再决定是否扩大。下表按一套宋体、已有可看字形估算。

| 工作 | 估算依据 | 人时 |
| --- | --- | ---: |
| 清理定本、核对清单、归档与出样 | 一批 | 2–4 |
| 首轮校字 | 500 字 × 1–2 分钟 | 8.3–16.7 |
| 微调 | 假设 20% 需改，100 字 × 5–10 分钟 | 8.3–16.7 |
| 复核与试排 | 100 字 × 2–3 分钟 | 3.3–5 |

按原始分钟合计约 **22–42 人时**。首批 50 字用同样假设并计入整批准备时间，约 **4–8 人时**。缺字先登记，另按「缺字数 × 实测每字新绘分钟数 ÷ 60」追加人时。未计新部件开发、多字风适配、素材许可和印样。人工金额可按总人时乘约定时薪，本轮无外部支出。

## 初轮推送前检查清单

- [x] 确认分支、基线、试拼字表和 100 条原版骨架，核对六体指标与四张样张。
- [x] 用项目虚拟环境跑完测试发现和百字 CLI，核对严格模式的退出码与 JSON。
- [x] 核对首页相对链接、两张精选图与指标快照，检查差异和空白错误。`build/`、`.venv/`、生成字体与原文不纳入交付文件。
- [ ] 人工复核 24 px 告警，记录仍需保留的例外。若更新字形，重打样并同步快照。
- [ ] 在 Windows 实机构建单文件 EXE，验证双击启动、中文路径、`--json schema`、打包文档和百字检查，记录系统版本与结果。
- [ ] 如计划交付实际字体，补齐定本、底字和图版授权，核对目标表、试排记录及回退情况。
- [ ] 推送、打标签或发版前单独确认范围。现有工作流会在推送 `v*` 标签时尝试发布，本次未触发。

## 2026-12-30 窗口1

### 起点与口径

本地分支 `benchmark-20261229`，起点 `91dd8cf`，工作区干净。改前测试 48/48，重新打样的 JSON 与该提交的快照逐字节一致。上节数据保留为历史记录，当前 [metrics.json](docs/proof/metrics.json) 已随两张首页样张更新。本节比较的是旧、新两次 `tools.proof` 各自的 **after**。两份 **before** 完全相同，仍用 `tests/fixtures/4bb8db6.jsonl`。100 条配方及顺序、编译器、五项审计和像素计数规则均未变。

### 六体百字 TTF 实测

每体用完整 100 字字体打样。每个字号只筛查「湖朋晶品回岩泪森」八字的连通区域和内白。灰度分界 128，墨迹八邻域，内白四邻域，最小区域 4 像素。部件净距仍以 1000 UPM 下的 20 设计单位筛查。

| 预设 | 最小净距，改前 → 改后 | 改后最窄字 | 24 px 异常，改前 → 改后 | 改前异常字 |
| --- | ---: | --- | ---: | --- |
| 宋体 | 33.422 → 37.544 | 宝 | 2 → 0 | 湖、朋 |
| 黑体 | 26.280 → 26.280 | 音 | 3 → 0 | 湖、晶、泪 |
| 圆体 | 20.306 → 24.513 | 湖 | 1 → 0 | 湖 |
| 仿宋 | 40.438 → 40.438 | 音 | 3 → 0 | 湖、朋、泪 |
| 楷意 | 29.348 → 29.348 | 宁 | 3 → 0 | 湖、岩、泪 |
| 雕版 | 22.208 → 23.091 | 品 | 2 → 0 | 湖、朋 |

- **小字**　24 px **14/48 → 0/48**，48、96 px 各保持 0/48。改前仿宋「湖」有 2 块可计墨迹，另有 1、1、1、2 像素的碎块，不能把少计都归因于粘连。为氵加宽分格、拉长首点、增加点提笔重。月的内横加重，调整首横位置、双月间隔和左月起笔高度。试调时宋体「湖」24 px 钩锋一度从 1 降至 0 像素，延长钩锋后恢复到 1。宋体六个钩锋按上节顺序，96 px 从 8、8、7、7、7、6 变为 10、10、9、8、9、7 像素。
- **层间与净距**　去掉品字形上部的二次压缩，「森」上木和「晶」上日的竖干骨架高度均由 268.65 增至 293.53。拉开山与石、讠与上下叠件、相对的木旁横端以及艹和小下方的间隙。圆体原最窄字「诗」从 20.306 增至 27.341，最小余量从 0.306 增至 4.513。六体低于筛查线均为 0/600。已目检两张精选图，「章」「意」未单独修形，层间观感仍待正文试排。
- **五项审计**　前后六体各项均检查 100 个码位并通过。宋体墨量均值 0.160294 → 0.161858，CV 0.198580 → 0.192962。试拼字表六体均映射 100/100，无法据此外推常用字或整书覆盖率。
- **相邻字号反例**　20–32 px 逐整数测同样八字，13 × 6 × 8 项中异常 **120 → 35**，余下「湖」22、「朋」7、「泪」5、「晶」1。25 px 从 7 项降至 3 项，其中宋体和雕版「朋」均为新增，内白 3 个，预期 4 个。仿宋「湖」有 4 块可计墨迹，预期 5 块。24 px 的结果只适用于本机本批字体。

### 审计、导出与测试

原版黑体「森」退化与字表「湖學學」缺字可同时复现。改前需要分别查两处报告。现在启用审计时，`data.summary.failed_checks` 同时列出 `degenerate` 和 `coverage`，终端可见 U+68EE 和 U+5B78 × 2。两种模式的 `summary.passed` 均为假，`--audit` 返回 0、`ok=true`，`--strict` 返回 1、`ok=false`。单独的 `audit.passed` 保留原有五项语义。`--render-all` 同时核对状态和实际检查数与 `summary.eligible` 是否一致。逐字轮廓测量抛错时，执行错误含 `check=outline`、码位、字符和字形名。测量异常、渲染不可用和部分渲染通过模拟测试验证。

宋体空工程从 0 新增 100 字，重拼「湖朋森」跳过 3 字，100 份字形 JSON 字节未变。真实 CLI 导出 TTF、OTF、WOFF2 均含 101 个字形（含 .notdef），用 fontTools 对照最佳 cmap、逐字前进宽度和 inspect 的 metrics 均相同。三份分别执行严格全量检查，试拼表 100/100、五项各 100 个通过。缺「學」两次时仅 coverage 失败。空白字表、含 U+FE00 或 U+E0100 的字表均返回执行错误，变体选择符会标明路径和码位。未验证三格式逐像素相同。

测试发现 **48/48 → 53/53**，无跳过。新增与扩充部件空间、圆体余量、六体小字、混合失败、补充平面码位、渲染完整性和三格式检查。考虑 FreeType 差异，单测要求 24 px 异常总数低于起点 14，48、96 px 无异常。打样工具的失败条件未变。

### 复现

Linux、Python 3.12.3、Pillow 10.2.0、FreeType 2.13.2、Shapely 2.2.0、fontTools 4.69.1。使用已有虚拟环境和新目录。归档仅供本地对照，无需切换工作区。另在 `build/w1-confirm` 独立重建，与 `build/w1-proof` 的 12 份字体、4 张 PNG 和 JSON 逐字节一致。

```bash
py="$PWD/.venv/bin/python"
mkdir -p build/w1-source
git archive 91dd8cf | tar -x -C build/w1-source
(cd build/w1-source && "$py" -m tools.proof --out ../w1-old)
cmp build/w1-old/metrics.json build/w1-source/docs/proof/metrics.json
.venv/bin/python -m unittest discover -s tests
.venv/bin/python -m tools.proof --out build/w1-proof
.venv/bin/python - <<'PY'
from pathlib import Path
from tools.quality import raster_mismatches
for folder in ("w1-old", "w1-proof"):
    fonts = sorted(Path("build", folder, "fonts").glob("*After*.ttf"))
    assert len(fonts) == 6
    counts = [sum(len(raster_mismatches(f, n)) for f in fonts) for n in range(20, 33)]
    print(folder, counts, sum(counts))
    for f in fonts:
        print(f.name, raster_mismatches(f, 25))
PY
```

用新工程复跑。最后的缺字与变体输入预期退出 1。

```bash
hf() { .venv/bin/python -m hanfont --json "$@"; }
p=build/w1-cli
hf init "$p" --name HanTrial --zh-name 汉造试拼 --preset songti
hf glyph compose "$p"
hf glyph compose "$p" --chars 湖朋森
hf build "$p" --formats ttf,otf,woff2 --stem trial
for ext in ttf otf woff2; do
  hf inspect "$p/dist/trial.$ext" --charset examples/trial100.txt --strict --render-all
done
printf '湖學學' > "$p/missing"
printf '湖\xf3\xa0\x84\x80' > "$p/vs"
hf inspect build/w1-proof/fonts/HanZaoTrialHeitiBefore-Regular.ttf --charset "$p/missing" --strict --render-all
hf inspect "$p/dist/trial.ttf" --charset "$p/vs" --strict --render-all
```

未做浏览器交互、EXE 构建、Windows 实机、GitHub Actions、跨平台安装或显示、skia-pathops、系统回退和纸样验证。未做定本抽样、工时实测或下游联调。下一步先复核 25 px 新增的两个「朋」，再在目标阅读环境试排「湖、泪、森、章、意」。

## 窗口2 第一轮 · 从抽样字表到试排字体

本地分支 `benchmark-20261229`，起点 `ac7094f`，工作区干净，基线 53/53。保留原有 100 条配方、部件、排布和审计阈值。本轮接通目标字表、批量试拼、导出前检查和成品核对。未重做六体打样或扩字。

### 可复现的混合字表

在源码根目录激活虚拟环境，直接运行 [README 的按字表试拼示例](README.md#按字表试拼)。另可在新目录用以下命令对照被拒绝的批次和正式导出。两条标明退出 1 的命令是预期失败。

```bash
mkdir -p build
p=$(mktemp -d build/w2.XXXXXX)
hanfont --json init "$p" --name Mixed --preset songti
hanfont --json glyph seed "$p" --chars 明
printf '明湖朋森品岩意回宋休体江昌湖學學𠀀，\n' > "$p/sample.txt"
hanfont --json glyph compose "$p" --charset "$p/sample.txt" --dry-run > "$p/plan.json"
hanfont --json glyph compose "$p" --charset "$p/sample.txt" > "$p/blocked.json"  # 退出 1
hanfont --json glyph compose "$p" --charset "$p/sample.txt" --allow-partial > "$p/partial.json"
hanfont --json build "$p" --formats ttf --stem mixed --charset "$p/sample.txt" > "$p/missing.json"  # 退出 1
hanfont --json build "$p" --formats ttf --stem mixed
hanfont --json inspect "$p/dist/mixed.ttf" --charset "$p/sample.txt" --audit --render-all > "$p/inspect.json"
```

| 阶段 | 本机实测 |
| --- | --- |
| 试拼 | 18 个非空白字符，16 个唯一码位。已有「明」，可拼「湖朋森品岩意回宋休体江昌」12 字，另有 3 个 `no_recipe`。试拼退出 0，`complete=false`，新增 0 |
| 默认写入 | 退出 1，`ok=false`，工程仍只有「明」。可在 `data.failures` 读完整清单 |
| 允许部分写入 | 退出 0，`complete=false`，实写 12 字。已有记录优先，即使该字没有内置配方 |
| 带目标导出 | 在生成轮廓前报缺「學」U+5B78 两次、「𠀀」U+20000 一次和「，」U+FF0C 一次。没有生成目标 TTF |
| 试排导出与核对 | 省略必需字表后，宋体 TTF 含 14 个字形（含 .notdef）。成品映射 **13/16**，五项各检查 13 个码位且通过，`summary.failed_checks` 仅有 `coverage`。逐项比对试拼、导出与成品的缺字、码位和次数一致，试拼与成品的目标 SHA-256 相同 |

### 接入 500 字队列

将上面各步的输入换为 `tools.sample500` 的 `sample.txt`，按码位与 `review.json` 的分组关联。规划阶段按目标首次出现的顺序去重，每个尚未收录的目标只试拼一次。写入直接复用本次试拼得到的骨架。已有字只查记录，是否可用留给导出和成品检查。若配方自身有问题，报告按 `unknown_component`、`unsupported_structure`、`invalid_ids` 区分，并保留配方与可定位的出错符号。这三类用测试注入的配方验证。

另做**合成输入的只读检查**。在只有「明」的工程中，用 `明湖朋森品岩` 加从 U+20000 开始的 494 个连续码位。500 个目标中已有 1 字，可拼 5 字，未收录配方 494 个。终端列前 5 项并提示余下 489 项，JSON 保留 494 项。Linux、Python 3.12.3，分别用新子进程调用 `python -m hanfont --json glyph compose ... --charset ... --dry-run` 五次，计时含进程启动与 stdout 捕获。16 字用时中位数 295 ms，500 个合成目标 268 ms。后者实际只拼 5 字，耗时不能代表拼出 500 字。两组均未写字，未使用定本，不能推断真实覆盖率或扩字成本。

### 导出与验收边界

- 载入工程时检查重复记录、字符与码位、按码位命名的文件与内容是否相符。批量保存会先核对全批字符和码位，再沿用逐文件原子写入。磁盘写入中断时，工程内多个 JSON 没有整批回滚保证。
- CLI 和工坊导出默认拒绝空工程和非豁免空字形。字风变换后两点线段的包围框可能宽高都非零，因此用 fontTools 逐轮廓检查取整后的有向面积。至少一环非零才通过。空格等沿用审计豁免。PNG 临时预览和刻意含空字形的审计夹具用 Python 的 `allow_blank=True` 保留草稿能力。此筛查不能证明复杂自交、重叠抵消或栅格化后的墨迹正确。
- TTF、WOFF2、OTF 先编码到目标目录下的临时目录，全部成功后逐文件替换。测试模拟 WOFF2 写入部分字节后抛错，以及最后一个 OTF 替换被拒。旧 TTF 字节不变，未留下新增字体或暂存文件。若恢复也失败会保留备份路径。未验证断电、并发覆盖、真实磁盘耗尽或 Windows 文件锁。
- `.venv/bin/python -m unittest discover -s tests` 从 **53/53 到 67/67**，无跳过。新增 `test_batch.py` 6 项与 `test_export.py` 8 项。核对当时 README 两段示例的 10 条 hanfont 命令与实际参数解析、子命令帮助，实跑新增混合字表示例。未验证 Windows、EXE、浏览器交互、可选 skia-pathops 或下游联调。试跑文件只在 Git 忽略的 `build/` 和测试临时目录。

## 窗口2 第二轮 · 可复现构建与成品元数据核对

从本地 `benchmark-20261229` 的 `0bb9c04` 续接未提交改动。沿用原百字配方、宋体预设和审计阈值。交付时用 SHA-256 确认文件是否一致，再用 `inspect --check-metadata 工程目录` 定位成品与已保存设置的差异。

### 复现与实测

Linux，Python 3.12.3，fontTools 4.69.1，Brotli 1.2.1，Shapely 2.2.0。在源码根目录用 Bash 执行，两个输出目录分别由独立进程构建。

```bash
export PATH="$PWD/.venv/bin:$PATH"
mkdir -p build
p=$(mktemp -d build/metadata.XXXXXX)
hanfont init "$p" --name HanTrial --zh-name 汉造试拼 --preset songti
hanfont glyph compose "$p"
for d in a b; do
  env -u SOURCE_DATE_EPOCH hanfont --json build "$p" --formats ttf,otf,woff2 \
    --stem trial --charset examples/trial100.txt --out "$p/$d" > "$p/$d.json"
done
diff -qr "$p/a" "$p/b"
for fmt in ttf otf woff2; do
  hanfont --json inspect "$p/a/trial.$fmt" --check-metadata "$p" \
    --charset examples/trial100.txt --strict --render-all > "$p/$fmt.json"
done
sha256sum "$p"/a/*
```

两次构建的同格式文件逐字节一致。三个文件的 `created_unix` 和 `modified_unix` 均为 0，`fontRevision` 为 1.0。下表摘要由 Python `hashlib` 独立读取文件计算，与 `outputs[格式].sha256`、`font_sha256` 和 `coverage.font_sha256` 一致。三次严格检查均退出 0，元数据差异为 0，字表覆盖 100/100，全量渲染各检查 100 个码位，`summary.failed_checks` 均为空。

| 格式 | 字节 | SHA-256 |
| --- | ---: | --- |
| TTF | 33240 | `3bb348d5c47ba5a7e8ae30a58f0e076588321717b2a1146b4c654dc89f484a00` |
| OTF | 28828 | `fb27460be422c9c73442d6ffe8d94e4cde49b622718aa05c13372626bbcb6b53` |
| WOFF2 | 16688 | `6c6c79f074fe11d4b87729e57c833671d7cd224c652d95d32362667e471bb969` |

### 核对口径与反例

- `hanfont/metadata.py` 统一编译与检查使用的字段。按 Windows 平台 3、编码 1 核对英文 0x0409 的名称 ID 0、1、2、3、4、5、6、9 和简体中文 0x0804 的 ID 1、2、4、16。其他编码下的同名记录不能替代缺失项。
- `head` 核对 UPM 和版本。十进制版本按 16.16 定点精度取整，例中 `2.123` 回读为 `2.1230010986328125`。自由文本或超范围版本沿用 1.0，原标签保留在名称 ID 3、5。`hhea` 核对升降部，`OS/2` 核对版本、排版升降部与行间距、Win 升降部、字重、选择标志和第一组代码页标志。仅展示的字段如 `fsType` 不参与判定。
- `SOURCE_DATE_EPOCH` 默认 0。上限 2212122495 Unix 秒对应字体纪元的 0xFFFFFFFF，避免当前 fontTools 回读时截掉高位。测试覆盖显式时间、上限和非法值，非法值在写出前失败，旧文件保持不变。
- 只改工程设计者后，字形审计仍通过，`--strict` 退出 1，`failed_checks` 为 `["metadata"]`。再要求缺失的「學」时返回 `["coverage", "metadata"]`。单独核对或使用 `--audit` 时可读到差异，退出 0。找不到工程文件属于执行错误。
- `.venv/bin/python -m unittest discover -s tests` **75/75 通过**，无跳过。`tests/test_metadata.py` 新增 8 项，含修改成品字段、删除表和改变系统时钟的反例。仅核对元数据时可报告仍能读取的字体所缺的表。严重损坏或缺少审计必需表的字体仍可能返回执行错误。
- 仅验证本机同环境复编。未验证跨平台、跨依赖版本、Windows EXE 或系统安装显示。元数据核对不扫描字形和模板，不能证明字形、字库覆盖范围或授权正确。构建物留在忽略目录 `build/`。

## 窗口2 第三轮 · 文档核对与导出文件名

在 Linux、Python 3.12.3 和已有虚拟环境中，从干净的 `8d98b3d` 开始。执行 `.venv/bin/python -m unittest discover -s tests`，基线 75/75。新增两项导出测试后 **77/77 通过**，无跳过。

### 导出目录与文件主名

修复前，给 `build` 传入 `--out "$p/fonts" --stem ../trial` 会退出 0，将文件写为 `$p/trial.ttf`。现由 `compile_project` 在生成轮廓前检查文件主名。目录交给 `--out` 或 Python 的 `out_dir`，省略主名仍使用工程的 PostScript 名称。测试覆盖相对路径、绝对路径、Windows 路径写法、空白和点目录，核对原文件未改动、输出目录未创建，并验证带空格和小数点的中文主名。

在源码根目录用 Bash 复核。第三条汉造字命令预期退出 1，返回 `ok=false` 和 `error.code=ValueError`。最后一条应生成 `fonts/试拼 v1.2.ttf`。

```bash
export PATH="$PWD/.venv/bin:$PATH"
mkdir -p build
p=$(mktemp -d build/stem.XXXXXX)
hanfont --json init "$p" --name Trial
hanfont --json glyph compose "$p" --chars 湖
hanfont --json build "$p" --formats ttf --out "$p/fonts" --stem ../trial  # 退出 1
hanfont --json build "$p" --formats ttf --out "$p/fonts" --stem "试拼 v1.2"
```

### 文档和命令核对

- 实跑首页两组示例。百字宋体三种格式的 SHA-256 与第二轮表格一致，逐份执行 `inspect`，同时指定工程、字表、严格模式和全量渲染，均通过。混合目标映射 13/16，`--audit --render-all` 报告 `coverage` 失败并退出 0。
- 实跑命令行指南的百字 TTF 示例、种子初始化、字风修改、模板应用与派生（底字用本机刚生成的百字 TTF），以及离线速查的五字编译和检查。核对 `skill print`、`skill install` 与包内文件。根目录与包内的 `AGENT_SKILL.md` 内容相同，两个 `README.md` 分别用于仓库首页和离线速查。
- 在新目录执行 `python -m tools.proof --out 目录`，将 `metrics.json`、`compare.png` 和 `six.png` 分别与 `docs/proof/` 中的文件逐字节比较，三份一致。未更新配方、字体样张或指标快照。
- 本轮未做全新安装、Windows 实机或 EXE 构建、GitHub Actions、跨平台渲染、浏览器交互、真实书页取字、网页抓取、定本抽样或下游联调。未推送、发布或部署。

## 窗口2 第四轮 · 保护已有工程与自定义字形文件名

从干净的 `benchmark-20261229`、`66b05f9` 开始。Linux、Python 3.12.3，使用已有虚拟环境运行 `.venv/bin/python -m unittest discover -s tests`，基线 77/77。新增 `tests/test_project.py` 六项。首次全量回归发现六体审计在同一目录依次初始化六次，改为每种预设独立子目录，保留所有审计断言和阈值。复跑 **83/83 通过**，无跳过。

- **重复初始化。** 修复前，给已有工程再运行 `init --seed` 会退出 0，重写设置和起步字形。现在 `FontProject.create` 在创建子目录前检查 `project.json`、`style_template.json` 和 `glyphs/` 下文件名不以点开头的 `*.json`。任一存在就报 `FileExistsError`，包括只剩模板或字形的残缺工程。无关文件和空字形目录不妨碍创建。已有工程用 `hanfont info` 查看，Python 用 `FontProject.load`。
- **自定义字形文件名。** 将「湖」的文件改名为 `湖.json` 后重新载入，旧版编辑会另写 `U+6E56.json`，下次载入报重复。直接删除则返回成功，重新打开仍有该字。现在按码位记住载入路径，编辑、删除都用原文件。删除成功再添加时恢复标准命名。模拟删除被拒后，可在同一工程对象上重试。
- **CLI 实测。** 在临时目录按首页参数建百字宋体工程，改名后重复 `init --seed`，退出 1，101 份 JSON 逐字节未变。用 `glyph add` 将「湖」前进宽度改为 960，删除后再试拼，字形数依次为 100、99、100。TTF、OTF、WOFF2 各自的 SHA-256 与第二轮表格一致。`inspect --check-metadata` 配合百字字表、严格模式和全量渲染均通过，三份各覆盖并渲染 100 字。
- **边界。** 初始化检查不提供跨进程互斥。工程打开后若在外部移动字形文件，应重新载入。未验证并发写入、真实文件锁、Windows、EXE、浏览器交互或跨平台显示。
