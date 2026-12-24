# M5 三条件 AI 定位实验评分汇总（UE 5.8 Lyra）

> 评分日期：2026-12-24（Asia/Shanghai）  
> 工程：UE 5.8 LyraStarterGame（用户机 `E:\UEProject5.8\LyraStarterGame`；实验快照 `/workspace/ue_itps_experiment/lyra58`）  
> 期望位置已按 5.8 核对（`expected_location_recheck_5_8.json` / `.md`，资产内容 `expected_asset_content_recheck_5_8.json`）。行号移动按 5.8 计分：SY03 532→537；CF01 26→31；CF02 66→71；CF03 68→73；L03 380→379。  
> 问题集与原 `scoring.rule` 未改写。  
> **覆盖检查（coverage-check）得分不与本次 AI 定位得分比较。**

## 计分口径

- 命中 1 / 部分命中 0.5 / 未命中 0；只评位置，不评解释。
- 主分析集合：37 道离线题（OV、SY、XR、MS、CF、L）。Editor 集合：EA01–EA07，单独统计。
- `editor_unavailable`：得分留空，不记未命中，不计入 Editor 集合分母（计划 3.4）。B、D 的 EA01–EA07 均为 `editor_unavailable`。A 不依赖 Editor，照常评分；C 的 EA 题通过资产文件作答，按普通作答评分。
- L02、L04、L05 不是 Editor 集合题。
- OV02：原 17 个 `.uplugin` 仍为必需，且须区分 5 个 GameFeature；5.8 新增 3 个插件（CommonStartupLoadingScreen、GreenRoom、RedRoom）不算误报、也不要求列出。
- Token 用量未记录，相关字段留空（不用字符数代替）。
- `files_read_count`：B、D 记 0；A、C 无法从记录可靠还原，留空。
- 调用次数取自各题记录的 `command_count` 与 `mcp_calls`。
- `runs/pilot` 不计入评分；`runs/superseded` 中较早的 A EA03/EA06（无资产）不评分。

## 各条件总分（37 道离线题）

| 条件 | 有效题数 | 总分 | 平均 | 命中 | 部分 | 未命中 | 正确文件数 | 正确文件比例 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A（grep+读文件） | 37 | 36.5 | 0.9865 | 36 | 1 | 0 | 37 | 100% |
| B（仅 MCP） | 37 | 37 | 1 | 37 | 0 | 0 | 37 | 100% |
| C（两者结合） | 37 | 37 | 1 | 37 | 0 | 0 | 37 | 100% |
| D（MCP 无 ue_symbol） | 37 | 36 | 0.973 | 35 | 2 | 0 | 37 | 100% |

### 离线题非满分明细

- **A/L08** = 0.5：找到 LyraGameMode.cpp 所需位置，但未给出 LyraExperienceManagerComponent.h（只有 GameState 成员），按规则记部分命中。
- **D/SY04** = 0.5：给出头文件与类型名但无第 115 行，按规则记部分命中。
- **D/L05** = 0.5：给出 Interact.cpp 与 TriggerInteraction，并指出 Ability.Interaction.Activate（来自 DefaultGameplayTags.ini），但未命中文件内 Tag 定义/使用行（18/96）；按较粗位置记部分命中。

## Editor 集合（EA01–EA07）

| 条件 | 有效评分题数 | 总分 | 平均 | 命中 | 部分 | 未命中 | editor_unavailable |
|---|---:|---:|---:|---:|---:|---:|---:|
| A | 7 | 7 | 1 | 7 | 0 | 0 | 0 |
| B | 0 | 0 | — | 0 | 0 | 0 | 7 |
| C | 7 | 7 | 1 | 7 | 0 | 0 | 0 |
| D | 0 | 0 | — | 0 | 0 | 0 | 7 |

说明：B、D 的 7 道 EA 题因 Editor 远程不可用记 `editor_unavailable`（得分 null）。A、C 通过读取/解析资产文件完成作答并全部命中。按计划，Editor 集合仅在各条件 Editor 状态一致时做条件间比较；因此 **不把 B/D 的 unavailable 与 A/C 的得分直接比优劣**。A 与 C 的 Editor 集合可比较（见下）。

## 偏差（deviations）

| 条件 | 题号 | 偏差 | 处理 |
|---|---|---|---|
| C | XR01 | `opened_saved_output_file` | 打开的已保存终端输出仅含本题自身的 EquipItem 搜索与 MCP tools/list 输出，**不是** answer_key_exposure；题目仍计分。 |

未发现其它 deviation 或 answer_key_exposure（期望位置、评分规则或覆盖检查结果被暴露）。仅在否定句中提到相关字样的记录未计为暴露。

## 配对比较（离线 37 题：前者相对后者）

| 比较 | 更好 | 相同 | 更差 | 说明 |
|---|---:|---:|---:|---|
| C vs A | 1 | 36 | 0 | L08: C=1 > A=0.5 |
| B vs A | 1 | 36 | 0 | L08: B=1 > A=0.5 |
| C vs B | 0 | 37 | 0 | 全部相同 |
| B vs D（ue_symbol 收益） | 2 | 35 | 0 | SY04: B=1 > D=0.5；L05: B=1 > D=0.5 |

### Editor 集合配对（仅 A 与 C，二者均有有效得分）

| 比较 | 更好 | 相同 | 更差 |
|---|---:|---:|---:|
| C vs A | 0 | 7 | 0 |

## 可能两可的判断（judgment calls）

- **A/L08**（得分 0.5）：有 GameState 上的 ExperienceManagerComponent 成员，但无 LyraExperienceManagerComponent.h；按“GameMode.cpp 与 ExperienceManagerComponent 两处”规则记部分命中。若把 GameState 成员视为组件侧定位，可争辩为命中。
- **D/SY04**（得分 0.5）：规则写明“头文件加类型名记为部分命中”；行号空缺，故 0.5。
- **D/L05**（得分 0.5）：未给出 cpp 内 Tag 定义/使用行，但有 TriggerInteraction（acceptable_coarser）并点名 Tag；若把 TriggerInteraction 视为使用位置可争辩为命中，本次按部分命中。

## 未能填写的字段

- **Token**（`tokens_input` / `tokens_output` / `tokens_total`）：全程未记录，全部留空；`token_count_source = unavailable`。
- **files_read_count（A、C）**：答题记录与 isolation_audit 无法可靠还原去重后的工程文件读取数，留空。
- **files_read_count（B、D）**：记 0（无读文件手段；未记录读文件违规）。
- **runs/pilot**：未纳入评分。
- **runs/superseded**：未纳入评分。

## 输出文件

- `/workspace/ue_itps_experiment/scoring/scores.json`
- `/workspace/ue_itps_experiment/scoring/scores.csv`
- `/workspace/ue_itps_experiment/scoring/summary.md`（本文件）

答题记录 `runs/*` 未改写（得分写入 `scoring/`）。
