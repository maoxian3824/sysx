# Changelog

本项目的所有重要变更都会记录在此文件。

格式基于 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [1.2.2] - 2027-01-01

### Fixed（修复）

- 修复 `.github/workflows/test.yml` 在 Windows runner 上因默认 PowerShell 执行 Bash 循环而报错的问题（相关冒烟步骤统一指定 `shell: bash`），JSON 冒烟临时文件改为工作目录相对路径。

### Changed（变更）

- **最低 Python 版本调整为 3.10**（`requires-python = ">=3.10"`）：Python 3.8 / 3.9 均已停止官方维护，且 GitHub `ubuntu-latest`（Ubuntu 26.04）已不再提供这两个运行时。
- CI 测试矩阵更新为 Python 3.10 – 3.13（Ubuntu）以及 macOS / Windows（Python 3.11），`pyproject.toml` 补充 3.13 classifier。

## [1.2.1] - 2027-01-01

### Fixed（修复）

- Windows 窄编码控制台（如中文系统默认 GBK 终端）输出 `doctor` 的 `✓/✗`、小节标题 `▸` 时触发 `UnicodeEncodeError` 导致进程退出码 1 的问题。
- 异常兜底打印 `exc` 文本时又包含不可编码字符，导致在 `except` 中二次抛出 `UnicodeEncodeError` 的问题（stdout/stderr 统一加 `errors="replace"` 兜底，符号按流编码自动降级为 `√/×` 或 ASCII 标记）。

### Added（新增）

- 新增窄编码控制台（GBK / ASCII strict）全子命令回归测试。
- CI 测试矩阵加入 `windows-latest`（Python 3.11），`pyproject.toml` 补充 Windows 平台 classifier。

## [1.2.0] - 2026-10-15

### Changed（变更）

- PyPI 项目页描述切换为英文版（`pyproject.toml` 的 `readme` 指向 `README.en.md`），面向国际用户原生展示；中文版 README 仍随仓库分发，两版顶部的语言切换链接改为 GitHub 绝对地址，在 PyPI 页面上也可点击。

## [1.1.0] - 2026-10-14

### Added（新增）

- `ports` 子命令新增 UDP / UDP6 监听展示（原有 TCP / TCP6 不变）。
- 新增英文版文档 `README.en.md`，中文版 `README.md` 顶部提供语言切换链接。
- 新增 `CHANGELOG.md`（即本文件）。
- 测试套件从 46 个扩充至 **75 个**，覆盖两轮代码审查修复的全部回归点。

### Changed（变更）

- 表格渲染改用显示宽度统计（CJK 字符按双宽计算），中英混排下表头与列宽对齐。
- `net` 子命令表格中的"本机 IP"列更名为"默认出口 IP"，语义更准确。
- 非 Linux 平台上，`ports` / `proc` / `disk` 在无数据时给出明确的平台不支持提示，而非静默空表。

### Fixed（修复）

- IPv6 地址解码：修正 `/proc/net/tcp6` 等内核小端字节序还原错误。
- `/proc` 挂载点路径中的八进制转义（如空格 `\040`）未解码的问题。
- `/etc/os-release` 解析：值内 `\n` / `\t` 转义未还原、续行合并不完整的问题。
- `human_bytes` / `render_bar` 对负值、越界百分比未做钳位的问题。
- 读取不到 `MemTotal` 时 `proc` 的 `mem_percent` 渲染异常。
- 网络接口 `speed` 为异常值（0 或 0xFFFFFFFF）时进入 top 带宽列表的问题。
- 管道场景（如 `sysx info | head`）触发 `BrokenPipeError` 时不再刷栈，静默退出。
- 发布工作流：SHA256 校验和不再生成进 `dist/`，避免 PyPI 发布工具误报 `InvalidDistribution`。

### Removed（移除）

- 清理死代码：`emit` / `set_defaults(func=...)` 间接层、`--debug` 外的空操作分支等。

## [1.0.0] - 2026-10-08

首个正式版本，发布至 PyPI（发行包名 `sysx-cli`，运行命令 `sysx`）。

- 纯 Python 标准库实现，运行时零第三方依赖。
- 9 个子命令：`info` / `mem` / `disk` / `net` / `proc` / `ports` / `env` / `doctor` / `top`。
- 人类可读表格与 `--json` 机器可读输出双模式。
- GitHub Actions 覆盖 Python 3.8 – 3.12 的 Linux / macOS 多平台测试，Release 工作流自动构建 wheel 与 sdist。

[1.2.2]: https://github.com/maoxian3824/sysx/compare/v1.2.1...v1.2.2
[1.2.1]: https://github.com/maoxian3824/sysx/compare/v1.2.0...v1.2.1
[1.2.0]: https://github.com/maoxian3824/sysx/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/maoxian3824/sysx/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/maoxian3824/sysx/releases/tag/v1.0.0
