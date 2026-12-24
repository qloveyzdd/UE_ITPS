# 定位检测与评估

| 文件 | 内容 |
| --- | --- |
| [location_questions.json](location_questions.json) | 已接受的定位检测问题集（44 题，Lyra 5.7 镜像），机器可读版本 |
| [location_questions.md](location_questions.md) | 同一问题集的阅读版本 |
| [m5_tool_coverage_report.md](m5_tool_coverage_report.md) | M5 工具覆盖检查报告：MCP 输出覆盖、grep 检索覆盖、`ue_symbol` 观察和紧凑输出抽查；第 8 节补记 UE 5.8 Editor 上 EA01–EA07 的现场覆盖检查及 Editor 输出修复前后的复核 |
| [m5_tool_coverage_results.json](m5_tool_coverage_results.json) | 覆盖检查的逐题数据 |
| [m5_three_condition_experiment_plan.md](m5_three_condition_experiment_plan.md) | M5 三条件 AI 对照实验的方案与记录格式 |
| [m5_three_condition_experiment/](m5_three_condition_experiment/README.md) | 在 UE 5.8 Lyra 上实际执行的三条件对照实验结果，含可选条件 D：答题记录、5.8 期望位置核对、得分和汇总 |
| [m5_three_condition_record_template.json](m5_three_condition_record_template.json)、[m5_three_condition_record_template.csv](m5_three_condition_record_template.csv)、[m5_three_condition_tool_calls_template.csv](m5_three_condition_tool_calls_template.csv) | 对照实验的空记录模板和调用日志模板，结果字段未填写 |

问题集只评定位：检查能否给出相关内容所在的原始文件和位置，不评价对问题本身的解释。覆盖检查衡量的是工具输出或关键词检索中是否含有期望位置，不是 AI 答题结果。

## 引擎版本说明

- 问题集本身对照的是 **Lyra 5.7 镜像**（见 `location_questions.json` 的 `projects`），题目与期望位置未按 5.8 重写。
- **当前测试与评估基线（用户确认）基于 UE 5.8**：在运行中的 Lyra 5.8 Editor（`LyraStarterGame`, engine 5.8.x）上执行的 Editor 资产题 EA01–EA07 现场覆盖检查，以及本仓库随后针对这些 Editor 输出缺口的修复与复核，都以 5.8 为准。
- M5 离线 MCP/grep 覆盖检查若使用本地 5.7 镜像源码与离线图谱，报告中仍保留该事实；不要把离线 5.7 检查改写成 5.8。

## Editor 资产题的现场覆盖检查

离线 M5 覆盖检查时本机没有运行 Editor，EA01–EA07 标为未测，这一记录保留不变。之后在用户运行中的 UE 5.8 Lyra Editor 上做了现场覆盖检查，并在 Editor 输出修复（`510676a`、`b3cb677`、`db2402f`）前后复核，结果记在 [m5_tool_coverage_report.md](m5_tool_coverage_report.md) 第 8 节。这些是工具覆盖检查，不是 AI 答题结果。

三条件 AI 对照实验的做法、各条件限制和记录格式见 [m5_three_condition_experiment_plan.md](m5_three_condition_experiment_plan.md)。该实验已在 UE 5.8 Lyra 上执行，结果见 [m5_three_condition_experiment/](m5_three_condition_experiment/README.md)。
