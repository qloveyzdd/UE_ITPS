# M5 工具覆盖检查报告

> 检查对象：UE_ITPS 提交 `fd03f4f` 的 MCP 服务，Lyra 5.7 镜像（Rimor4/LyraStarterGame，提交 `87981b5a`）。
> 问题集：[location_questions.json](location_questions.json)（44 题，已接受）。
> 逐题数据：[m5_tool_coverage_results.json](m5_tool_coverage_results.json)。


## 引擎版本（当前测试基线）

用户确认：**目前所有的测试都是基于 5.8 的版本**。本报告中的 M5 离线覆盖检查使用的是 Lyra **5.7** 镜像源码与离线图谱（见 `location_questions.json`）；Editor 资产题 EA01–EA07 的现场覆盖检查与后续 Editor 输出修复复核，在运行中的 **UE 5.8** Lyra Editor 上完成。问题集未按 5.8 重写。

## 1. 这次检查的是什么

设计第 8 节 M5 要求的对照实验，是让 AI 分别在“grep 加读文件”“MCP”“两者结合”三种条件下回答同一组定位问题，比较找到正确文件和位置的比例、读取的文件数、token 用量和调用次数。

**本次没有做这个对照实验。** 本机没有可以独立运行、并分别置于三种条件下答题的答题模型，因此没有 AI 答题结果，也没有记录读取文件数、token 用量或 AI 的调用次数。下面的数字不能当作 AI 的表现。

本次实际做的是两项**覆盖检查**：

1. **MCP 工具覆盖**：由检查脚本通过 stdio 启动 MCP 服务，对每道不需要 Editor 的题，先从问题或问题集的 `suggested_search_keywords` 中取出符号名、Tag 名或配置键，再按预设的调用计划调用工具（跟随 `next_cursor` 翻页），然后检查返回内容里是否出现期望位置，并按问题集的评分规则打分。关键词是事先选定的，相当于已经知道该搜什么。**这个分数表示“工具输出里有没有正确位置”，不表示“AI 从问题出发能否找到”。**
2. **grep 检索覆盖**：用问题集的 `suggested_search_keywords` 在 Lyra 镜像中做不区分大小写的固定字符串搜索（`rg -F -i`），统计命中文件数，以及期望位置所在文件、期望行是否被命中。**这同样不是 AI 答题结果**，只表示关键词检索能覆盖到哪些文件。

Editor 资产题（EA01–EA07）需要运行中的 Editor。本机没有运行 Editor，调用 `ue_editor_assets` 返回 `editor-unavailable`（无法为该镜像解析引擎安装），因此这 7 题标为**未测**。没有连接用户的 Editor。其他 UE 版本的题目在问题集中仍是占位，没有补题。

## 2. MCP 工具覆盖得分

评分：命中 1、部分命中 0.5、未命中 0。

| 类别 | 题数 | 已测 | 命中 | 部分命中 | 未命中 | 得分 / 已测 | 预设调用次数 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 概览 overview | 3 | 3 | 3 | 0 | 0 | 3.0 / 3 | 3 |
| 符号 symbol | 4 | 4 | 3 | 1 | 0 | 3.5 / 4 | 4 |
| 跨文件引用 cross_file_references | 7 | 7 | 6 | 1 | 0 | 6.5 / 7 | 7 |
| 消息与 Tag messages_tags | 6 | 6 | 6 | 0 | 0 | 6.0 / 6 | 7 |
| 配置 config | 7 | 7 | 7 | 0 | 0 | 7.0 / 7 | 9 |
| Editor 资产 editor_assets | 7 | 0（未测） | - | - | - | - | - |
| 保留题改写 holdout_converted | 10 | 10 | 8 | 2 | 0 | 9.0 / 10 | 26 |
| 合计 | 44 | 37 | 33 | 4 | 0 | 35.0 / 37（0.946） | 56 |

预设调用次数是检查脚本的工具调用数，不含翻页；37 题共返回 59 页。它不是 AI 的调用次数。

部分命中的 4 题：

| 题号 | 情况 |
| --- | --- |
| SY04 | `ue_symbol` 给出头文件和类型名，类型的 `at` 是 `.h:114`（`UCLASS` 行），期望位置是 `:115`（`class` 行）。按规则“给出头文件加类型名记为部分命中” |
| XR03 | 3 个必需调用点出现 2 个。`LyraEquipmentManagerComponent.cpp:93` 的调用在依赖分析中是 unresolved，`ue_references` 和图谱 `neighbors` 都没有列出这个位置 |
| L03 | 4 个必需位置中，`LyraAbilitySystemComponent.cpp:186`、`:216` 精确出现；`LyraHeroComponent.cpp` 只到文件；`LyraAbilitySet.cpp:118` 未出现 |
| L04 | `LyraPawnData.h:45` 出现；应用位置 `LyraPawnExtensionComponent.cpp:146` 未出现 |

其他观察：

- 类型定义的 `at` 指向 `UCLASS(...)` 所在行，比问题集期望的 `class` 行早一行（SY02、SY04、CF01、L09 等）。SY02 和 L09 的规则接受“文件加类型名”，所以仍记为命中。
- MS06：`ue_config_refs` 默认 `only_references=true`，查 `GamePhase` 返回 `matched: 0`；传 `only_references=false` 后 4 行声明全部出现。调用计划使用了 `only_references=false`。
- CF01：用配置引用里的名字 `LyraAssetManager`（不带 `U` 前缀）调用 `ue_symbol` 返回 0 个定义；改用 `ULyraAssetManager` 后找到头文件。
- L01：`ue_symbol` 给出 `LyraPlayerState.h`，规则接受该文件，记为命中；字段行 `:153` 没有出现在类型成员列表中。
- 把 44 道题的中文问题整句作为 `ue_graph_query` `search` 的 `query`，44 题全部返回 0 个节点。

## 3. grep 检索覆盖

| 类别 | 题数 | 关键词命中文件数（合计） | 期望必需位置所在文件被内容命中 | 加上文件名命中后 | 期望行被命中 |
| --- | --- | --- | --- | --- | --- |
| overview | 3 | 88 | 2 / 31 | 31 / 31 | 0 / 31 |
| symbol | 4 | 40 | 9 / 9 | 9 / 9 | 9 / 9 |
| cross_file_references | 7 | 35 | 17 / 17 | 17 / 17 | 17 / 17 |
| messages_tags | 6 | 53 | 12 / 13 | 12 / 13 | 7 / 13 |
| config | 7 | 35 | 9 / 12 | 9 / 12 | 8 / 12 |
| editor_assets | 7 | 43 | 0 / 8 | 8 / 8（只到资产文件名） | 0 / 8 |
| holdout_converted | 10 | 363 | 23 / 23 | 23 / 23 | 19 / 23 |

说明：

- “命中文件数”是关键词出现过的文件数，包含二进制 LFS 指针文件；它反映检索结果的规模，不代表需要阅读的文件数。
- 概览题的关键词 `Build.cs`、`.uplugin`、`Target.cs` 是文件名的一部分，内容搜索找不到，按文件名匹配才能找到。
- 消息题中，调用处使用的是 Tag 宏名（如 `TAG_Lyra_Damage_Message`），Tag 字符串只出现在定义处，所以按 Tag 字符串搜索时调用行本身不一定被命中，但所在文件多数被命中。
- Editor 资产是 LFS 指针，文本搜索只能通过文件名找到资产文件，看不到资产内部内容。

## 4. `ue_symbol` 观察

对 17 个符号调用了 `ue_symbol`，并与对应源文件逐项核对。

- **函数**：返回定义起始 `文件:行`、签名，以及函数体内引用到的符号和调用，各自带 `文件:行`。例如 `EquipItem` 位于 `.cpp:148`，列出 6 个引用位置（150、153、156、158、160 行），函数体是 148–165 行。这些带行号的引用位置是文件路径本身不提供的索引。输出不带函数结束行。输出体积大于函数体本身：`EquipItem` 输出 1550 字节，函数体 445 字节；`RemoveEntry` 输出 1807 字节，函数体 466 字节；`ProcessAbilityInput` 输出 4765 字节，函数体 2719 字节。
- **同名定义**：`OnExperienceLoaded` 返回全部 6 个候选，各带限定名和 `文件:行`，并注明不替调用方选择。
- **类型**：返回类型位置、基类和成员列表，成员带 `文件:行`。成员列表并不总是完整：
  - `ULyraPawnData` 列出了构造函数和 5 个字段，与问题集 SY02 的成员位置一致。
  - `ULyraEquipmentManagerComponent` 只列出 1 个成员（模板函数 `GetFirstInstanceOfType`），头文件中的 `EquipItem`、`UnequipItem`、`EquipmentList` 等没有列出。
  - `ALyraPlayerState` 列出 5 个成员，没有列出字段 `AbilitySystemComponent`（`.h:153`）。
  - `UCommonSessionSubsystem` 只列出构造函数。
  - `ULyraGamePhaseSubsystem`、`ULyraInventoryManagerComponent`、`ULyraGameplayCueManager` 的成员列表较完整。
  - 成员列表不完整时，输出中没有标出省略。
- **类型位置的行号**：类型的 `at` 指向 `UCLASS` 行。

因此，`ue_symbol` 对函数能提供带行号的定义和引用位置；对类型，能提供文件、基类和部分成员位置，但成员列表可能不全，不能当作类型成员的完整清单。

## 5. 紧凑输出抽查

抽查了 7 个离线工具的紧凑输出（`ue_editor_assets` 因没有 Editor 未抽查），包括 `ue_graph_query` 的各 operation。

- 抽查到的 `文件:行` 和文件路径都存在，行号都没有超出文件行数。
- `ue_references`、`ue_config_refs`、`ue_message_flow`、`ue_symbol` 的条目带 `文件:行`。`ue_project_overview` 的条目带文件路径。
- 图谱节点的位置只到文件，不到行；行号可以通过 `evidence` 加 `rel_id` 取得（例如 `LyraEquipmentManagerComponent.cpp:153`）。
- 部分图谱节点没有位置：`search` 命中的类节点（如 `ULyraPawnData`）和 `overview` 中的 `gameplay_tag` 节点没有 `at`。
- `ue_graph_query` `domain` 的汇总只给 `top_node_ids`，不带文件路径；结果中的 `next` 指出可以用 `operation=search` 或 `inspect` 继续查。
- `uncertainty` 在 `detail=full` 下列出的关系只有 `rel_id`、`from`/`to` 节点 ID，没有名称和位置；另外传入 `relation` 和 `certainty` 过滤后，首页仍包含其他关系类型（`UNSUBSCRIBES_EVENT`）。用 `select` 指定节点时仍只返回汇总，提示语仍是 “add relation/kind/select filters to list items”。节点 ID 可以用 `inspect` 换成名称和文件。
- `evidence` 传入节点 ID 时返回空页（`returned: 0`），没有说明需要 `rel_id`。
- 输出文本中没有发现结论性判断或修改建议；关键词匹配到的 “Debug”“Debugger” 是符号名的一部分。

以上问题只记录，没有修改工具行为。

## 6. 测试

在 Python 3.11.18 下运行：`python -m tests --suite core` 267 项通过；`python -m tests --suite components` 38 项通过。两次运行都没有跳过项。


## 7. 覆盖缺口修复后复测

修复后，用与第 2 节相同的调用计划在 Lyra 5.7 镜像上重跑 37 道离线题。37 道题的调用计划输出，在修复提交 `4e6a932` 与之后恢复 CLI 契约的修正之间逐字节相同。

`4e6a932` 中的 [m5_coverage_rescore_after_fixes.json](m5_coverage_rescore_after_fixes.json) 曾记录自动打分结果 33.0 / 37（命中 29、部分命中 8），而本节曾写 37.0 / 37。自动打分只按期望行号是否逐字出现来判断，没有使用各题自己的 `scoring.rule`。例如 OV01–OV03 的期望位置是文件，规则也按文件或目录判定；CF02 的规则接受配置行加资产名。因此自动分数偏低。

本次用修复后的 MCP 输出，按 [location_questions.json](location_questions.json) 中每题自己的 `scoring.rule` 和 `acceptable_coarser_answers` 逐题复核了 12 道争议题：自动分数从 1.0 降到 0.5 的 OV01、OV02、OV03、CF02、CF04、L05、L06、L08，以及修复前部分命中的 SY04、XR03、L03、L04。问题集的期望位置没有改动。

| 题号 | 修复前 | 复核后 | 依据（按该题规则） |
| --- | --- | --- | --- |
| OV01 | 1.0 | 1.0 | 规则：两个模块名都给出，并至少定位到 `.uproject` 声明行或对应 Build.cs，记为命中。输出给出 LyraGame、LyraEditor 和两个 Build.cs 路径；`.uproject` 只给文件名 |
| OV02 | 1.0 | 1.0 | 规则：17 个 `.uplugin` 中至少列出 15 个，并正确区分 5 个 GameFeature 插件。`local_plugins` 列出全部 17 个路径，其中 5 个在 `Plugins/GameFeatures/` 下 |
| OV03 | 1.0 | 1.0 | 规则：10 个 Target 中至少列出 9 个并给出文件路径。输出列出 10 个 Target 及 `Source/*.Target.cs` |
| CF02 | 1.0 | 1.0 | 规则：给出配置行（或 DefaultEngine.ini）并指出资产 B_LyraGameMode。输出为 `Config/DefaultEngine.ini:66`，refs 含 `/Game/B_LyraGameMode.B_LyraGameMode_C` |
| CF04 | 1.0 | 1.0 | 规则：两个配置项都找到记为命中，类定义文件作为补充。输出为 `Config/DefaultGame.ini:15` 和 `:18` |
| L05 | 1.0 | 1.0 | 规则：找到 `LyraGameplayAbility_Interact.cpp` 中的 Tag 定义或使用位置，并能指出 Tag 为 Ability.Interaction.Activate。`ue_symbol` 在 `:96` 列出 `TAG_Ability_Interaction_Activate` 的使用位置。输出给的是宏名，点分字符串只出现在查询参数中 |
| L06 | 1.0 | 1.0 | 规则：Inventory 和 Equipment 两侧的管理组件文件都找到。search 的 related 给出 `LyraInventoryManagerComponent.h:170` 和 `LyraEquipmentManagerComponent.h:155` |
| L08 | 1.0 | 1.0 | 规则：`LyraGameMode.cpp` 与 LyraExperienceManagerComponent 两处都找到，可接受的较粗答案就是这两个文件。`ue_references` 给出 `LyraGameMode.cpp:297` 等位置；search 给出 `LyraExperienceManagerComponent.h`（只到文件） |
| SY04 | 0.5 | 1.0 | 规则：给出 `.h:115` 记为命中。`at` 现为 `LyraEquipmentManagerComponent.h:115`（class 行） |
| XR03 | 0.5 | 1.0 | 规则：找全 3 个必需调用点；unresolved 调用点列出位置也算找到。3 个调用点都列出，`LyraEquipmentManagerComponent.cpp:93` 标记为 unresolved |
| L03 | 0.5 | 1.0 | 规则：4 个必需位置中找到至少 3 个记为命中。精确出现 `LyraHeroComponent.cpp:343`、`LyraAbilitySystemComponent.cpp:186` 和 `:216`；`LyraAbilitySet.cpp:118` 仍未出现 |
| L04 | 0.5 | 1.0 | 规则：`LyraPawnData.h:45` 和应用位置 `LyraPawnExtensionComponent.cpp:146` 都找到。search 的 related 两处都给出 |

12 道争议题复核后都是命中，没有仍为部分命中的题。其余 25 道已测题的自动分数与修复前相同，都是命中，本次没有逐题重新人工复核。

按原评分口径：修复前 **35.0 / 37**，修复后 **37.0 / 37**（命中 37、部分命中 0、未命中 0；仍不含 7 道 Editor 资产题）。

逐题数据见 [m5_coverage_rescore_after_fixes.json](m5_coverage_rescore_after_fixes.json)，其中已改为复核结论，并保留每题在 `4e6a932` 中的自动分数以便对照。

## 8. Editor 资产题 EA01–EA07 的现场覆盖检查（UE 5.8 Editor）

本节补记离线检查之后，在用户运行中的 Lyra Editor 上对 EA01–EA07 做的现场覆盖检查，以及 Editor 输出修复前后的复核。**这些仍然是工具覆盖检查**：按事先选定的资产和属性调用 `ue_editor_assets`，再检查返回内容里是否出现期望位置，按问题集各题的 `scoring.rule` 打分。它不是 AI 答题结果。

设计第 8 节 M5 要求的三条件对照实验（grep 加读文件、MCP、两者结合；比较找到正确文件和位置的比例、读取的文件数、token 用量和调用次数，以及 `ue_symbol` 带来的收益）**没有进行**，因为没有可以独立答题的设置。本节没有 AI 答题结果，也没有 token 用量记录。

版本说明：现场检查使用的 Editor 为 engine `5.8.4-0+UE5`，项目 `E:/UEProject5.8/LyraStarterGame`。问题集的题目和期望位置仍对照 Lyra 5.7 镜像，没有按 5.8 重写。第 1 节中“EA01–EA07 标为未测”的说法仍然成立，它描述的是离线 M5 覆盖检查：那次检查本机没有运行 Editor，没有连接用户的 Editor。

评分：命中 1、部分命中 0.5、未命中 0。“默认紧凑输出”指不带 `format` 的 MCP 紧凑输出；“含 `format: "cli"`”指在默认紧凑输出之外，也允许使用同一工具加 `format: "cli"` 的输出。

### 8.1 各阶段得分汇总

| 阶段 | 默认紧凑输出 | 含 `format: "cli"` |
| --- | --- | --- |
| 离线 M5 覆盖检查（`fd03f4f`，Lyra 5.7 镜像，无 Editor） | 未测 | 未测 |
| 修复前现场检查（Editor 输出修复之前） | 4.5 / 7 | 6.5 / 7 |
| `510676a` / `b3cb677` 之后、`db2402f` 之前（`b3cb677` 复核） | 6.0 / 7 | 7.0 / 7 |
| `db2402f` 之后（EA07 修复后复核） | 7.0 / 7 | 7.0 / 7 |

EA05 在修复后的两个阶段按依赖证据记为命中，见 8.4 的说明；如果只看 Actor 列表，EA05 在这两个阶段只能记为部分命中，两个阶段的得分都要各减 0.5。

### 8.2 修复前现场检查

默认紧凑输出中，EA02、EA03、EA04 的 `data_asset` 条目只给出资产路径和属性名，没有属性值，例如 EA02 为 `{"asset": "/Game/System/Experiences/B_LyraDefaultExperience", "property": "DefaultPawnData", "at": "/Game/System/Experiences/B_LyraDefaultExperience :: DefaultPawnData"}`，没有 `SimplePawnData`。EA05 请求 `level_actors` 时返回的是当时打开的 `/Game/System/DefaultEditorMap/L_DefaultEditorOverview` 中的 Actor，`asset_graph` 默认输出只有 `"dependency_count": 48`，没有依赖名。EA06 的 `blueprint_structure` 默认输出只有资产路径和父类。EA01 默认输出给出 `"parent": "/Script/LyraGame.LyraGameMode"`；EA07 默认输出给出资产路径 `/ShooterCore/Game/TagRelationships_ShooterHero` 和属性 `AbilityTagRelationships`。

| 题号 | 默认紧凑输出 | 含 `format: "cli"` | 依据 |
| --- | --- | --- | --- |
| EA01 | 1.0 | 1.0 | 父类 LyraGameMode 和资产路径都给出 |
| EA02 | 0.5 | 1.0 | 默认只给出资产路径和属性名；`format: "cli"` 的 `DefaultPawnData` 给出 `SimplePawnData` |
| EA03 | 0.5 | 1.0 | 默认只给出 HeroData 资产路径和属性名；`format: "cli"` 给出 `TagRelationships_ShooterHero` 和 `AbilitySet_ShooterHero` |
| EA04 | 0.5 | 0.5 | 默认只给出资产路径；`format: "cli"` 中结构体数组没有展开，元素是 `"<Struct 'LyraAbilitySet_GameplayAbility' (0x...) {}>"`，没有 InputTag |
| EA05 | 0.5 | 1.0 | 默认只给出关卡路径，依赖名没有列出；`format: "cli"` 的 `asset_graph` 依赖中有 `B_InteractableChair` 和 `B_InteractableRock`（依赖证据，不是 Actor 列表） |
| EA06 | 0.5 | 1.0 | 默认只给出资产路径；`format: "cli"` 的 `asset_graph` 依赖中有 `GA_Interaction_Collect` |
| EA07 | 1.0 | 1.0 | 给出资产路径即满足命中的最低要求；`format: "cli"` 中数组元素同样是未展开的结构体字符串 |
| 合计 | 4.5 / 7 | 6.5 / 7 | |

### 8.3 `510676a` / `b3cb677` 之后、`db2402f` 之前

`510676a` 让紧凑投影保留属性值和依赖，让 MCP 展开结构体数组，并在 `level_actors` 请求的关卡不是当前打开的关卡时标明 unavailable；`b3cb677` 修正了数据资产序列化把 Map 当成数组、以及关卡不匹配时 `problem_count` 未更新的问题。这一阶段的复核保存结果中，EA02、EA03、EA04、EA06 的默认紧凑输出已给出属性值，EA04 的 `format: "cli"` 已展开结构体数组并列出 InputTag。

| 题号 | 默认紧凑输出 | 含 `format: "cli"` | 依据 |
| --- | --- | --- | --- |
| EA01 | 1.0 | 1.0 | `"parent": "/Script/LyraGame.LyraGameMode"` |
| EA02 | 1.0 | 1.0 | `DefaultPawnData` 的 `"value": "/Game/Characters/Heroes/SimplePawnData/SimplePawnData.SimplePawnData"` |
| EA03 | 1.0 | 1.0 | `AbilitySets` 给出 `AbilitySet_ShooterHero`，`TagRelationshipMapping` 给出 `TagRelationships_ShooterHero` |
| EA04 | 1.0 | 1.0 | 列出 8 个期望 InputTag；此时仍有值相同的大小写重复字段（`AbilityLevel`、`InputTag`） |
| EA05 | 1.0（依赖证据） | 1.0（依赖证据） | `asset_graph` 的 `"dependencies"` 含 `/ShooterExplorer/Items/B_InteractableChair` 和 `/ShooterExplorer/Items/B_InteractableRock`；`level_actors` 返回 `unavailable` |
| EA06 | 1.0 | 1.0 | `Option` 的 `"interaction_ability_to_grant": "/ShooterExplorer/Interact/GA_Interaction_Collect.GA_Interaction_Collect_C"` |
| EA07 | 0.0 | 1.0 | 默认输出为 `"page": {"returned": 0, "total": 1, "next_cursor": "eyJvIjowLCJzIjoiIn0="}`、`"truncated": true`，没有 `items`，资产路径没有出现，游标解码为 `{"o":0,"s":""}`，停在起点；`format: "cli"` 给出资产路径，但容器内的 Tag 是 `"<Struct 'GameplayTag' (0x...) {}>"` |
| 合计 | 6.0 / 7 | 7.0 / 7 | |

### 8.4 `db2402f` 之后

`db2402f` 修复了 EA07：默认紧凑输出在单项超出字节预算时保留资产路径并标明省略；MCP 展开容器内的 GameplayTag；去掉值相同的大小写重复字段。下表依据这次复核保存的输出，Editor 为 `5.8.4-0+UE5`，项目为 `E:/UEProject5.8/LyraStarterGame`。18 次调用都成功返回。

| 题号 | 默认紧凑输出 | 含 `format: "cli"` | 依据（引自保存的输出） |
| --- | --- | --- | --- |
| EA01 | 1.0 | 1.0 | `blueprint_structure`：`{"asset": "/Game/B_LyraGameMode", ..., "parent": "/Script/LyraGame.LyraGameMode"}`；`format: "cli"` 同样给出 `"parent_class": "/Script/LyraGame.LyraGameMode"` |
| EA02 | 1.0 | 1.0 | `DefaultPawnData`：`"value": "/Game/Characters/Heroes/SimplePawnData/SimplePawnData.SimplePawnData"`，资产为 `/Game/System/Experiences/B_LyraDefaultExperience`。`W_DefaultHUDLayout` 不作要求，输出中的 `Actions` 只给出 `GameFeatureAction_AddWidgets_0` 子对象 |
| EA03 | 1.0 | 1.0 | `AbilitySets`：`"value": {"items": ["/ShooterCore/Game/AbilitySet_ShooterHero.AbilitySet_ShooterHero"]}`；`TagRelationshipMapping`：`"value": "/ShooterCore/Game/TagRelationships_ShooterHero.TagRelationships_ShooterHero"` |
| EA04 | 1.0 | 1.0 | `GrantedGameplayAbilities` 展开为 11 项，其中 `input_tag` 依次有 `InputTag.Jump`、`InputTag.Ability.Dash`、`InputTag.Ability.Emote`、`InputTag.Ability.Quickslot`、`InputTag.Weapon.ADS`、`InputTag.Weapon.Grenade`、`InputTag.Ability.Quickslot.Drop`、`InputTag.Ability.Melee`，与期望的 8 个 InputTag 一致；另外 3 项为 `"None"`。`format: "cli"` 中为 `"input_tag": {"kind": "gameplay_tag", "type": "GameplayTag", "tag": "InputTag.Jump"}` 等。两种输出都不再有大小写重复字段 |
| EA05 | 1.0（依赖证据） | 1.0（依赖证据） | `level_actors`：`"unavailable": true`，原因是请求的 `/ShooterExplorer/Maps/L_InteractionTestMap` 不是当前打开的 `L_DefaultEditorOverview`；`format: "cli"` 的 `level_actors` 为 `"actor_count": 0`，`problem_count` 为 1。`asset_graph` 给出 `"asset": "/ShooterExplorer/Maps/L_InteractionTestMap"` 和 `"dependencies"`，其中有 `/ShooterExplorer/Items/B_InteractableChair`、`/ShooterExplorer/Items/B_InteractableRock` |
| EA06 | 1.0 | 1.0 | `Option`：`"interaction_ability_to_grant": "/ShooterExplorer/Interact/GA_Interaction_Collect.GA_Interaction_Collect_C"`，资产为 `/ShooterExplorer/Items/B_InteractableRock` |
| EA07 | 1.0 | 1.0 | 默认输出 `"page": {"returned": 1, "total": 1}`，条目为 `"asset": "/ShooterCore/Game/TagRelationships_ShooterHero"`、`"property": "AbilityTagRelationships"`，并列出 Tag，例如 `"activation_blocked_tags": ["Status.Death.Dead", "Status.Death.Dying"]` 和 `["Movement.Mode.Falling"]`。`format: "cli"` 给出同一资产路径，容器内 Tag 展开为名称，例如 `"tags": ["Status.Death.Dead", "Status.Death.Dying"]`，没有结构体字符串 |
| 合计 | 7.0 / 7 | 7.0 / 7 | |

EA05 的说明：`level_actors` 只读取 Editor 当前打开的关卡，工具不会打开或加载地图。这几次现场检查时 Editor 打开的是 `L_DefaultEditorOverview`，所以 Actor 列表没有取得。上面按此前的口径，把 `asset_graph` 的依赖证据记为命中；**这些是关卡的依赖关系，不是关卡中放置的 Actor 列表**，依赖只能说明关卡引用了这些资产。要核对 Actor 列表，需要在 Editor 中打开 `L_InteractionTestMap` 后重新调用，本次没有这样做。

EA04 的说明：`db2402f` 之后空的 InputTag 显示为 `"None"`；在较早一次保存的 `db2402f` 复核结果中，这 3 项曾显示为 `"unavailable": true`（“gameplay tag name is not exposed by the Unreal Python wrapper for this value”）。两种情况下 8 个期望 InputTag 都列出，得分相同。

### 8.5 37 道离线题的得分

第 2 节的修复前 35.0 / 37 和第 7 节的修复后 37.0 / 37 没有改动。本次核对了逐题数据：`m5_tool_coverage_results.json` 中 37 道离线题的 `mcp_coverage_score` 之和为 35.0，`m5_coverage_rescore_after_fixes.json` 中的复核得分之和为 37.0，与报告一致。两个文件中 EA01–EA07 仍记为未测或空值，现场得分只记录在本节。
