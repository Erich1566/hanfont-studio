# 汉造字 · 工坊速查

## 命令行

在已安装汉造字的 Python 环境中，用新目录创建宋体工程。先试拼五字，再用浏览器打开终端显示的地址。

```bash
hanfont init demo --name Demo --zh-name 试拼 --preset songti
hanfont glyph compose demo --chars 湖朋森品岩
hanfont serve demo
```

保存修改并按 `Ctrl+C` 停止工坊后，编译字体并检查全部可渲染码位。

```bash
hanfont build demo --formats ttf,otf,woff2 --stem demo
hanfont --json inspect demo/dist/demo.ttf --check-metadata demo --strict --render-all
```

`--stem` 只填文件主名，输出目录用 `--out` 指定。上例检查 TTF，另两种格式可分别替换扩展名复查。看 `data.metadata.passed` 核对工程设置，`data.summary.failed_checks` 汇总严格检查失败项。

`glyph compose` 不指定字表或字符时试拼全部 100 字，已有字形会跳过。用 `hanfont glyph compose demo --charset sample.txt --dry-run` 查看可拼与缺配方的字。给 `build` 加 `--charset 文件` 可在缺字时阻止导出。给 `inspect` 加同一字表可查成品的 `data.coverage.missing`。渲染非空仍需人工校形。详见 [命令行指南](AGENT_SKILL.md)。

## 工坊快捷键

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

## 宋体预设参数

用 `hanfont style get demo` 读取当前工程的值。下表按 1000 UPM 列出起始设置。

| 参数名 | 类型 | 默认值 (`songti`) | 说明 |
| :--- | :--- | :---: | :--- |
| `preset` | `str` | `"songti"` | 预设：`songti` / `heiti` / `yuanti` / `fangsong` / `kaishu` / `diaoban` |
| `h_weight` | `float` | `38.0` | 横画主干粗细（1000 UPM） |
| `v_weight` | `float` | `98.0` | 竖画主干粗细（1000 UPM） |
| `terminal_family` | `str` | `"songti_tri"` | 端头：`songti_tri` / `heiti_flat` / `heiti_flare` / `yuanti_cap` / `fangsong_bevel` / `kaishu_brush` / `diaoban_knife` |
| `corner_family` | `str` | `"songti_shoulder"` | 折角：`songti_shoulder` / `heiti_sharp` / `yuanti_round` / `kaishu_turn` / `diaoban_cut` |
| `hook_style` | `str` | `"classic_sharp"` | 钩锋：`classic_sharp` / `heiti_stub` / `yuanti_soft` / `diaoban_blade` |
| `serif_size` | `float` | `62.0` | 衬线与顿笔装饰尺寸 |
| `shoulder_outset` | `float` | `0.38` | 折笔外肩凸出比例 |
| `corner_radius` | `float` | `0.03` | 外角圆润半径系数 |
| `inner_corner_radius` | `float` | `0.06` | 内转角圆弧缓冲系数 |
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
