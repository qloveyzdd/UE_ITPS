# M5 三条件 AI 对照实验方案与记录格式

> 状态：**只准备了方案和记录格式，实验尚未执行。** 本文不含任何 AI 答题结果，也没有记录读取文件数、token 用量或调用次数。
> 依据：设计文档第 8 节 M5（三种条件比较找到正确文件和位置的比例、读取的文件数、token 用量和调用次数，并评估 `ue_symbol` 的实际收益）和第 1.1 节宗旨（工具只让 AI 知道工程里有什么、去哪里查）。
> 问题集：[location_questions.json](location_questions.json)（44 题，已接受）。已有的工具覆盖检查见 [m5_tool_coverage_report.md](m5_tool_coverage_report.md)，那是工具输出覆盖，不是 AI 答题结果。
> 记录模板：[m5_three_condition_record_template.json](m5_three_condition_record_template.json)、[m5_three_condition_record_template.csv](m5_three_condition_record_template.csv)、[m5_three_condition_tool_calls_template.csv](m5_three_condition_tool_calls_template.csv)。

## 1. 目的和要回答的问题

按 1.1 的宗旨，评估的重点是“AI 借助工具能否更可靠、更省地找到正确的原始文件和位置”，而不是“工具能否直接回答问题”。

1. 在 grep 加读文件、只用 MCP、两者结合三种条件下，AI 找到正确文件和位置的比例有什么差别？
2. 三种条件下，AI 为此读取的文件数、token 用量和调用次数有什么差别？
3. MCP 与两者结合相比，差别在哪里：MCP 是否能给出足够的位置线索，还是需要读原文才能定位？两者结合是否比只用 grep 少读文件、少用 token？
4. `ue_symbol` 的实际收益：见 1.1。
5. 分类别（概览、符号、跨文件引用、消息与 Tag、配置、Editor 资产、保留题改写）看，差别是否不同？

### 1.1 `ue_symbol` 收益怎么看

**选定做法：增加一个对照条件 D“MCP（不提供 `ue_symbol`）”，与条件 B“只用 MCP”配对比较；同时在 B、C、D 中逐次记录 `ue_symbol` 的调用。**

- D 与 B 的唯一差别是答题者的工具列表中没有 `ue_symbol`。其余条件、题目、提示词、顺序都相同。
- B 与 D 的得分差、读取文件数差、token 差和调用次数差，就是 `ue_symbol` 在“只用 MCP”条件下的收益或代价。
- 逐次调用记录（工具名、参数、返回字节数、是否出错）用来说明 `ue_symbol` 在哪些题上被用到、返回了什么，帮助解释差别，但不能单独证明收益。

理由：只记录调用次数只能说明它被用了多少，说明不了不用它结果会怎样。配对去掉工具，才能比较有和没有它的差别。放在“只用 MCP”条件里，是因为那里没有读文件可以替代 `ue_symbol`，工具本身的作用最直接；在两者结合条件下，读原文可以替代它，差别会被稀释。代价是多一组 44 题的答题，所以第 3 节把 D 列为可选的第四组；不做 D 时，只能报告 `ue_symbol` 的使用情况，不能报告它的收益。

## 2. 条件与限制

### 2.1 共同规则（所有条件）

- **答题者只能拿到**：题号、问题原文（`question` 字段）、工程根目录、`.uproject` 路径、本条件允许的手段说明、第 4 节的回答格式和预算。
- **答题者不能看到**：
  - 问题集文件 `location_questions.json`、`location_questions.md` 的其他字段，尤其是 `expected`、`acceptable_coarser_answers`、`scoring`（含 `scoring.rule`）、`evidence_note`、`suggested_search_keywords`、`helpful_tools`、`tool_check`；
  - 已有覆盖检查的结果和报告：`m5_tool_coverage_report.md`、`m5_tool_coverage_results.json`、`m5_coverage_rescore_after_fixes.json`；
  - 生成题目或覆盖检查时留下的中间文件和日志（例如 `/workspace/ue_itps_questions/`）；
  - 其他条件或其他题的回答与记录。
- 执行者在实验前准备一个只含题号和问题原文的题目清单，交给答题者；同时确认答题环境不能读取上面列出的文件。做不到隔离时，该次答题记为无效，原因写 `answer_key_exposure`。
- 工程只读。不修改、不保存、不编译工程；不打开、不切换、不加载 Editor 中的地图；不启动或关闭 Editor。
- 不联网查资料。L10 这类需要外部文档判断原因的题，仍只评定位。
- 每题一个独立会话，不保留上一题的上下文。

### 2.2 条件 A：grep 加读文件

- **允许**：在工程目录内用文本搜索（如 `rg`、`grep`）、按文件名查找和列目录；读取工程内的文本文件（源码、配置、描述符、Build.cs、Target.cs 等）。
- **禁止**：任何 UE_ITPS 的 MCP 工具和 CLI 工具、知识图谱、`information_pool`、预先生成的索引或扫描结果；Editor 和 Editor 远程执行。
- 说明：二进制 `.uasset`/`.umap` 在 5.7 镜像里是 Git LFS 指针，文本搜索只能按文件名找到资产文件。条件 A 在 Editor 资产题上能得到什么，由答题者自己的查找决定，方案不预设结果。

### 2.3 条件 B：只用 MCP

- **允许**：UE_ITPS MCP 服务的 8 个工具：`ue_project_overview`、`ue_config_refs`、`ue_graph_build`、`ue_graph_query`、`ue_references`、`ue_message_flow`、`ue_editor_assets`、`ue_symbol`，包括它们的 `detail`、分页（`cursor`）、`format` 和 `include_snippets` 参数，以及 MCP 的 `tools/list` 和 limits 资源。
- **禁止**：读取或搜索工程文件（不提供读文件、搜索、列目录的手段）；直接调用 UE_ITPS 的 CLI；读取服务缓存目录里的文件。
- 条件 B 下答题者只能根据工具返回的位置作答。这正是要比较的一点：工具给出的线索本身能否支持定位。

### 2.4 条件 C：两者结合

- **允许**：条件 A 和条件 B 的全部手段。
- **禁止**：不属于条件 A 或条件 B 允许范围的手段（例如直接调用 UE_ITPS 的 CLI、读取缓存目录、使用预先生成的索引）。

### 2.5 条件 D：MCP（不提供 `ue_symbol`），可选

- 与条件 B 相同，只是工具列表中去掉 `ue_symbol`，并在提示中说明没有这个工具。
- 答题者若尝试调用 `ue_symbol`，记为违规尝试，在调用日志中记录。

### 2.6 已知限制（只写进执行记录，不告诉答题者）

- 把中文问题整句作为 `ue_graph_query` `search` 的 `query`，覆盖检查中 44 题都返回 0 个节点。答题者需要自己从问题中提取符号名、Tag 名或配置键。这一点不告诉答题者，否则等于提示检索方法；只在汇总时用于解释失败原因。
- EA05 的依赖证据不是 Actor 列表。`asset_graph` 的依赖只能说明关卡引用了这些资产；`level_actors` 只读取 Editor 当前打开的关卡，工具不会打开地图。评分按题目原有的 `scoring.rule`，不因依赖证据而改分；如果答题者只给出依赖证据，由评分者按原规则判断，并在备注中写明。

## 3. 题目分配、顺序、重复和 Editor

### 3.1 分配

- 每道题在每个条件（A、B、C，做 D 时加 D）下各答，共 44 题。不把不同的题分给不同条件，保证各条件比较的是同一组题。
- 主分析集合：37 道不需要 Editor 的题（OV、SY、XR、MS、CF、L）。
- Editor 集合：EA01–EA07，单独统计，见 3.4。

### 3.2 顺序

- 题目按问题集中的原顺序编号。每个条件下的作答顺序由一个固定随机种子打乱，种子在实验开始前写入记录的 `run.question_order_seed`，顺序表写入 `run.question_order`。
- 同一题在不同条件下的先后次序在各题之间轮换，减少条件先后的影响。因为每题独立会话，这个影响本来就应很小。
- 顺序表在实验开始前生成并保存，执行中不改。

### 3.3 答题设置与重复

- 所有条件使用同一答题设置：同一模型及版本、同一客户端、同一系统提示（只替换“可用手段”一段）、同样的采样参数和同样的预算。设置写入 `run.answerer_setup`。
- 不能用已经参与出题、核对标准位置或覆盖检查、因而可能知道答案的会话来答题。如果做不到，结果只能标为非独立试验，不能作为对照实验结论。
- 重复次数：默认每题每条件 1 次。如果答题有随机性，建议每题每条件重复 3 次，重复编号记在 `repetition`。实际次数在实验开始前确定并写入 `run.repetitions_planned`，事后不按结果增减。

### 3.4 需要 Editor 的题

- EA01–EA07 需要运行中的 Editor。MCP 条件通过 `ue_editor_assets`（以及 `ue_message_flow` 的 Editor 合并、`ue_graph_build` 的 `editor` 参数）取得 Editor 证据。
- Editor 必须由用户事先打开并启用所需的远程访问；执行者不启动、不关闭 Editor，也不切换关卡。
- Editor 不可用时（没有运行的 Editor、远程访问未开启、版本不支持等）：该题在需要 MCP 的条件（B、C、D）下记 `status = "editor_unavailable"`，得分留空，不记为未命中，也不计入 Editor 集合的得分分母。条件 A 不依赖 Editor，照常作答和评分，但在 `editor_state` 中注明 Editor 状态，便于解释条件间差别。
- 同一轮实验中，EA01–EA07 各条件应在同一次 Editor 会话、同一工程状态下进行，并记录 Editor 当时打开的关卡。关卡不同会影响 EA05 的 `level_actors` 结果。

### 3.5 工程与版本标注

- 题目和期望位置对照的是 **Lyra 5.7 镜像**（Rimor4/LyraStarterGame，提交 `87981b5a66157092f02e1cc75d77f1bef289469a`，`EngineAssociation` 5.7，本地路径 `/workspace/ue_itps_eval/lyra/Rimor4`）。题目没有按 5.8 重写。
- 用户确认目前所有测试基于 UE 5.8；已有的 Editor 现场覆盖检查在 5.8.4 的 `E:/UEProject5.8/LyraStarterGame` 上完成。
- 因此实验开始前要先决定并记录用哪份工程，二选一：
  1. **在 5.7 镜像上做**：期望位置可以直接沿用。此时 Editor 资产题需要一个打开该工程的、与之匹配的 Editor；如果没有，EA01–EA07 在需要 Editor 的条件下记 `editor_unavailable`。
  2. **在 5.8 工程上做**：评分前由评分者逐条核对该工程中的期望位置（文件是否存在、行号是否移动、资产路径是否相同），把差异写入 `run.project.expected_location_recheck`。期望位置有差异的题，按核对后的位置评分，并在备注中写明；不修改问题集文件本身。
- 每条记录都写工程路径、`EngineAssociation`、工程提交（能取得时）、Editor 版本（用到 Editor 时）和 UE_ITPS 提交。不能把 5.7 镜像标成 5.8，也不能把 5.8 工程的结果写成 5.7 的结果。
- 用户电脑上的 `E:\UE_ITPS` 和 Lyra 工程不因本方案而改动。

### 3.6 预算

- 每题设置统一的上限：调用次数上限、token 上限和墙钟时间上限。具体数值在实验开始前确定，写入 `run.budget`，所有条件相同。
- 超出预算仍未给出回答时，记 `status = "budget_exceeded"`，按已提交的回答评分；没有提交回答则记 0 分。

## 4. 每题的回答格式

答题者每题提交一个 JSON 对象，便于按原 `scoring.rule` 打分：

```json
{
  "question_id": "<题号>",
  "locations": [
    {
      "path": "<相对工程根目录的文件路径，没有则为 null>",
      "line": "<行号，没有则为 null>",
      "end_line": "<结束行，没有则为 null>",
      "symbol": "<类型、函数、字段、Tag 或对象名，没有则为 null>",
      "asset": "<Editor 资产包路径，例如 /Game/...，没有则为 null>",
      "object": "<资产内的属性、图表、节点或 Actor，没有则为 null>",
      "role": "<这个位置与问题的关系，简短说明>"
    }
  ],
  "uncertainty": "<位置或取值无法确定时的说明，没有则为 null>",
  "not_found": "<找不到时写 true 并说明原因，否则为 false>"
}
```

- 路径使用工程相对路径，保留工程中的大小写；Editor 资产同时给出 `asset`，能对应到文件时也给出 `path`。
- 行号只在答题者能确认时给出；不能确认时给文件加符号名。按问题集原则，猜测的行号不计为命中。
- 要求列全的题（`closed_set`）应列出所有找到的位置。答题者不知道题目是哪种模式。
- MS04 这类规则要求说明不确定性的题，用 `uncertainty` 记录这一点。
- 回答中的解释不评分，只评位置。

## 5. 记录格式

- 每次“某条件、某题、某次重复”一条记录。
- JSON 记录文件：顶层是 `run`（整轮实验的设置）和 `records`（逐题记录），字段见 JSON 模板。
- CSV 逐题记录：一行一条记录，只有表头。回答的多个位置合并到 `answer_locations` 一列，用 ` | ` 分隔，每个位置写成 `path:line`、`path + symbol` 或 `asset :: object`；`files_read_list` 中的多个路径用 `;` 分隔。
- CSV 调用日志：一行一次调用，只有表头，用来统计调用次数、`ue_symbol` 次数和返回字节数。`tool_or_command_kind` 取 `mcp` / `search` / `file_read` / `other`。
- 模板中的结果字段为空或 `null`，`status` 为 `"not_started"`，`experiment_status` 为 `"not_executed"`。模板不含示例分数。

### 5.1 字段

| 字段 | 含义 |
| --- | --- |
| `run_id` | 本轮实验编号 |
| `condition` | `A_grep_read` / `B_mcp_only` / `C_combined` / `D_mcp_without_ue_symbol` |
| `question_id` | 题号 |
| `category` | 题目类别 |
| `requires_editor` | EA01–EA07 为 true |
| `repetition` | 重复编号，从 1 开始 |
| `order_index` | 该条件内的作答顺序 |
| `answer_locations` | 答题者给出的位置，按第 4 节格式 |
| `answer_uncertainty` | 答题者的不确定性说明 |
| `status` | `not_started` / `answered` / `no_answer` / `budget_exceeded` / `editor_unavailable` / `tool_error` / `invalid` |
| `score` | 按原 `scoring.rule`：1 / 0.5 / 0；未评分、不可用或无效时为空 |
| `correct_file_found` | 是否给出了期望位置所在的正确文件或资产：true / false / 空 |
| `score_reason` | 评分者的简短依据 |
| `files_read_count` | 答题者读取内容的工程文件数（去重） |
| `files_read_list` | 这些文件的工程相对路径 |
| `tokens_input` / `tokens_output` / `tokens_total` | 该题会话的 token 用量，按客户端或模型接口报告的计数 |
| `token_count_source` | token 计数来源；无法取得时写明，token 字段留空，不用字符数代替 |
| `calls_total` | 答题者的调用总数 |
| `calls_mcp` | 其中 MCP 工具调用次数（含翻页） |
| `calls_search` | 其中文本搜索和文件名查找次数 |
| `calls_file_read` | 其中读文件次数 |
| `calls_other` | 其他调用次数（如列目录） |
| `ue_symbol_used` | 是否调用过 `ue_symbol` |
| `ue_symbol_calls` | `ue_symbol` 调用次数 |
| `tool_output_bytes` | 工具返回给答题者的总字节数，辅助解释 token 用量 |
| `failure_reason` | 失败、不可用、超出预算或无效的原因 |
| `condition_violation` | 是否使用了本条件禁止的手段 |
| `editor_state` | Editor 是否可用、版本、当时打开的关卡 |
| `project_path` / `project_engine_association` / `project_commit` / `editor_version` / `ue_itps_commit` | 工程与版本 |
| `wall_time_seconds` | 该题用时，辅助信息 |
| `notes` | 备注 |

### 5.2 计数口径

- **读取的文件数**：答题者通过读文件手段打开并取得内容的工程文件，按工程相对路径去重。列目录和搜索结果列表不算读取文件。MCP 工具内部读取的文件不算答题者读取的文件；`include_snippets` 返回的源码片段所在文件计入，并在备注中注明。条件 B、D 没有读文件手段，此值应为 0；若不为 0，说明有违规。
- **调用次数**：答题者发出的每一次工具调用或命令，包括 MCP 翻页调用。分项记录后再合计。
- **token 用量**：该题独立会话的输入与输出 token，按同一来源计数。不同来源的计数不混在一起比较。

## 6. 汇总方式

实验完成后才填写汇总。本节只规定算法，不给数字。

1. **有效记录**：`status` 为 `answered`、`no_answer` 或 `budget_exceeded` 且没有条件违规的记录参与得分统计。`editor_unavailable`、`tool_error`、`invalid` 单独列出数量和原因，不计入得分分母，也不记为 0 分。
2. **正确比例**：每个条件的得分之和除以参与统计的题数；同时报告命中、部分命中、未命中的题数，以及 `correct_file_found` 为 true 的比例。
3. **读取文件数、token、调用次数**：每个条件报告参与统计记录的合计、每题平均和中位数。token 无法取得的记录单独计数，不用其他数值补。
4. **分组**：主分析集合（37 道离线题）和 Editor 集合（EA01–EA07）分别汇总；再按类别汇总。Editor 集合只有在各条件的 Editor 状态一致时才做条件间比较。
5. **重复**：有多次重复时，先对每题每条件取重复的平均，再按上面的方法汇总，并报告重复之间的差异范围。
6. **条件间比较**：按题配对，报告 C 与 A、B 与 A、C 与 B 在每题上的得分差，以及读取文件数、token、调用次数的差；给出差值的分布（更好、相同、更差的题数），不只给总平均。
7. **`ue_symbol` 收益**：按题配对比较 B 与 D 的得分、读取文件数、token 和调用次数；同时列出 B 中调用了 `ue_symbol` 的题和未调用的题，分别比较。没有执行 D 时，只报告 `ue_symbol` 的使用情况，不报告收益。
8. **失败分析**：按 `failure_reason` 归类，例如中文整句搜索返回 0 个节点、Editor 不可用、超出预算。
9. **与覆盖检查的关系**：覆盖检查的分数不作为任何条件的结果，也不与 AI 答题得分混在同一张表里比较优劣。

## 7. 执行前检查清单

- [ ] 确定工程（5.7 镜像或 5.8 工程）并记录版本；在 5.8 工程上做时完成期望位置复核。
- [ ] 确定答题设置、重复次数、随机种子、顺序表和预算。
- [ ] 准备只含题号和问题原文的题目清单，确认答题者看不到标准答案、评分规则和覆盖检查结果。
- [ ] 确认各条件的可用手段与第 2 节一致，并能记录调用日志和 token 用量。
- [ ] EA01–EA07：确认 Editor 状态；Editor 由用户打开，执行者不启动、不关闭、不切换关卡。
- [ ] 决定是否执行条件 D。

## 8. 本次状态

方案写入时，三条件 AI 对照实验尚未执行，当时没有填写任何答题结果、得分、读取文件数、token 用量或调用次数。

之后已在 UE 5.8 Lyra 上执行该实验，并包含可选条件 D，每题每条件 1 次。评分前按 5.8 核对了期望位置。答题记录、核对结果和得分见 [m5_three_condition_experiment/](m5_three_condition_experiment/README.md)。问题集、评分规则、产品代码和已有覆盖检查结果没有因这次实验改动。Token 用量没有记录。
