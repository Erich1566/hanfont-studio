# 参与汉造字

欢迎提交可复现的字形问题、命令行反馈、测试和文档修正。已有的试拼范围与测量方法见[工程手记](BENCHMARK-NOTES.md)，尚未发布的改动见[变更记录](CHANGELOG.md)。

## 本地开发

在源码根目录使用 Python 3.9 或更高版本。以下命令使用 Bash，当前本地验证环境为 Linux 和 Python 3.12.3。

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m unittest discover -s tests
```

已有环境可直接激活并运行测试。在 Windows PowerShell 中用 `.\.venv\Scripts\Activate.ps1` 激活。未激活时也可以直接调用虚拟环境中的 Python，例如 `.venv/bin/python -m hanfont --json schema`。

## 报告问题

- 写明系统、Python 和 `hanfont --version` 的输出。若从源码运行，附上 `git rev-parse --short HEAD`。开发分支和旧标签可能使用同一包版本。
- 提供最小输入、完整命令、预期结果、实际结果与退出码。CLI 问题可在子命令前加 `--json`，附上相关的 `error` 或 `data.summary`。
- 字形问题请注明字符、码位、预设、字号和渲染环境。尽量附原尺寸局部图。缺字请区分工程中没有记录、字体没有映射和有映射却未画出三种情况。
- 隐去本地路径中的个人信息。只分享有权公开的样本、底字和图版，必要时换成可复现的合成输入。仓库代码采用 [MIT 许可](LICENSE)。

## 验证改动

围绕一个可说明的问题提交改动。修复缺陷时，先用测试复现原行为，再验证修复和相邻的正常用法。测试文件放在 `tests/test_*.py`，使用临时目录隔离工程和输出。

| 涉及范围 | 建议复查 |
| --- | --- |
| CLI、导出或成品检查 | 对照子命令 `--help` 与 `hanfont --json schema`，核对退出码、JSON 和失败后保留的文件。用[百字试拼](README.md#百字试拼)验证三种格式 |
| 拼字、轮廓或渲染 | 在新目录执行 `python -m tools.proof --out build/review-proof`，对照 `docs/proof/metrics.json`，说明变化与例外。缺少图注字体时参照[打样说明](README.md#同一骨架六种字风) |
| 使用指南 | 同步根目录与 `hanfont/skills/` 下的 `AGENT_SKILL.md`。包内 `README.md` 是独立的离线速查，避免依赖仓库图片 |

提交前在源码根目录运行下列检查，变更说明中列出实测结果和未验证项。

```bash
python -m unittest discover -s tests
git diff --check
git status --short
```

按文件选择改动。保留 `tests/fixtures/4bb8db6.jsonl` 作为历史对照。请勿提交 `build/`、`dist/`、虚拟环境或临时字体。无参数启动工坊还可能在当前目录生成 `hanfont_workspace/` 和 `hanfont-skill/`，提交前留意这两个目录。
