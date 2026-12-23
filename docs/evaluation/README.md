# 定位检测与评估

| 文件 | 内容 |
| --- | --- |
| [location_questions.json](location_questions.json) | 已接受的定位检测问题集（44 题，Lyra 5.7 镜像），机器可读版本 |
| [location_questions.md](location_questions.md) | 同一问题集的阅读版本 |
| [m5_tool_coverage_report.md](m5_tool_coverage_report.md) | M5 工具覆盖检查报告：MCP 输出覆盖、grep 检索覆盖、`ue_symbol` 观察和紧凑输出抽查 |
| [m5_tool_coverage_results.json](m5_tool_coverage_results.json) | 覆盖检查的逐题数据 |

问题集只评定位：检查能否给出相关内容所在的原始文件和位置，不评价对问题本身的解释。覆盖检查衡量的是工具输出或关键词检索中是否含有期望位置，不是 AI 答题结果。
