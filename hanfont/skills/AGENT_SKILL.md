# HanFont Studio (汉造字) v1.0.0 — AI Agent Skill Guide

`hanfont` 是一个本地优先、面向 AI Agent 设计的命令行中文字体设计系统。所有命令均支持在 `hanfont` 后紧跟全局 `--json` 标志；无论执行成功还是参数解析错误，一律向 `stdout` 输出标准结构化 JSON：

```json
{"ok": true, "command": "...", "data": { ... }}
```

或错误时：

```json
{"ok": false, "error": { "code": "...", "message": "..." }}
```

## 标准工作流

1. **自检完整 CLI 与笔画 Schema**：
   ```bash
   hanfont --json schema
   ```
2. **初始化项目并导入内置 41 字基础骨架**：
   ```bash
   hanfont --json init ./my_font --name "HanSong" --zh-name "汉造宋体" --preset songti --seed
   ```
3. **从文字图片提取风格模板（写入 `style_template.json` 并更新正交字风令牌）**：
   ```bash
   hanfont --json master from-image ./my_font --image sample.png
   ```
4. **高精度亚像素矢量化导入单字**：
   ```bash
   hanfont --json glyph from-image ./my_font --image chars.png --chars "龙凤" --simplify 1.5 --smooth 0.22
   ```
5. **精细调整正交字风参数**（6 套预设 `songti|heiti|yuanti|fangsong|kaishu|diaoban`，支持 `--terminal-family` / `--corner-family` / `--hook-style` / `--h-arch` / `--v-bow` / `--waist-thinning` / `--center-tightness` / `--aspect-ratio` / `--shoulder-outset` / `--density-compensation` / `--xuanzhen-enabled`）：
   ```bash
   hanfont --json style set ./my_font --h-weight 36 --v-weight 104 --terminal-family diaoban_knife --aspect-ratio 1.06
   ```
6. **笔画模板 2D 相似变换同步（按目标笔画首尾跨度自动缩放与旋转，不破坏原字比例）**：
   ```bash
   hanfont --json template apply ./my_font --key heng --all-type --apply-all-glyphs
   ```
7. **渲染样张、编译去重叠 TTF / OTF / WOFF2 并自动质检**：
   ```bash
   hanfont --json preview ./my_font --text "永明汉字造设计韵国" --out ./my_font/specimen.svg --png ./my_font/specimen.png
   hanfont --json build ./my_font --formats ttf,otf,woff2
   hanfont --json inspect ./my_font/dist/HanSong-Regular.ttf
   ```
8. **基于现有 TTF 或 OTF/CFF 底字子集化、变形并合并本项目定制字**：
   ```bash
   hanfont --json derive --base SourceHanSansSC.otf --out ./derived.otf --text "永明汉字" --project ./my_font
   ```
