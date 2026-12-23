# 定位检测与评估

| 文件 | 内容 |
| --- | --- |
| [location_questions.json](location_questions.json) | 已接受的定位检测问题集（44 题，Lyra 5.7 镜像），机器可读版本 |
| [location_questions.md](location_questions.md) | 同一问题集的阅读版本 |
| [m5_tool_coverage_report.md](m5_tool_coverage_report.md) | M5 工具覆盖检查报告：MCP 输出覆盖、grep 检索覆盖、`ue_symbol` 观察和紧凑输出抽查 |
| [m5_tool_coverage_results.json](m5_tool_coverage_results.json) | 覆盖检查的逐题数据 |

问题集只评定位：检查能否给出相关内容所在的原始文件和位置，不评价对问题本身的解释。覆盖检查衡量的是工具输出或关键词检索中是否含有期望位置，不是 AI 答题结果。

## 引擎版本说明

- 问题集本身对照的是 **Lyra 5.7 镜像**（见 `location_questions.json` 的 `projects`），题目与期望位置未按 5.8 重写。
- **当前测试与评估基线（用户确认）基于 UE 5.8**：在运行中的 Lyra 5.8 Editor（`LyraStarterGame`, engine 5.8.x）上执行的 Editor 资产题 EA01–EA07 现场覆盖检查，以及本仓库随后针对这些 Editor 输出缺口的修复与复核，都以 5.8 为准。
- M5 离线 MCP/grep 覆盖检查若使用本地 5.7 镜像源码与离线图谱，报告中仍保留该事实；不要把离线 5.7 检查改写成 5.8。

