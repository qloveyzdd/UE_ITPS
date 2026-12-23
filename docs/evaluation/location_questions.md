# UE_ITPS 定位检测问题集（草案 v1）

> 状态：已接受（accepted），收录于 UE_ITPS 仓库 docs/evaluation/。生成日期 2026-12-21。机器可读版本：`location_questions.json`。

## 1. 目的和原则

按项目宗旨，UE_ITPS 不解决问题本身，只让 AI 知道项目里有什么、去哪里查。因此这组问题只检查一件事：**能否给出相关内容所在的原始文件和位置**，不评价对问题本身的解释。

- 只评定位，不评解释是否正确。
- 细节以可靠性为主：期望位置只给能确认的精度；回答给出的位置可以比期望更粗，只要可靠并且在 acceptable_coarser_answers 范围内。
- 回答给出比证据更精确但无法确认的位置（例如猜测的行号、从多个候选中任选一个）不计为命中。
- 多定义、多调用点的题目要求列全，不能只挑一个。

工程：LyraStarterGame 的 UE 5.7 公开镜像（Rimor4/LyraStarterGame，提交 `87981b5`，EngineAssociation 5.7）。

## 2. 题目概览

| 类别 | 题数 |
|---|---:|
| 工程概览（overview） | 3 |
| 符号定义（symbol） | 4 |
| 跨文件引用（cross_file_references） | 7 |
| 消息与 Tag（messages_tags） | 6 |
| 配置引用（config） | 7 |
| Editor 资产（editor_assets） | 7 |
| Lyra 保留问题改造（holdout_converted） | 10 |
| **合计** | **44** |

期望位置共 160 个：source-verified 145 个，asset-strings-verified 15 个，unverified-needs-editor 0 个。其中评分必需位置 113 个：source-verified 105 个，asset-strings-verified 8 个。

## 3. 评分方法

- 每题得分：命中 1.0，部分命中 0.5，未命中 0。
- `closed_set`：需要找全所有必需位置（题目中注明数量容差的除外）；`any_sufficient`：找到主要位置即可，其余位置标为“补充”。
- 精度：给出期望的 `文件:行` 记为命中；只给出“可接受的较粗位置”（例如文件加函数名、目录、资产路径）记为部分命中；给出错误文件记为未命中。回答给出比证据更精确但无法确认的位置，不计为命中。
- 多定义题（SY03）只给出一个定义记为未命中。
- 总分 = 各题得分之和 / 题数。用于 M5 对照实验时，三种条件（grep 加读文件、MCP、两者结合）使用同一组题和同一规则，并另外记录读取文件数、token 用量和调用次数。Editor 资产题需要运行中的 Editor，没有 Editor 时单独统计或跳过。

## 4. 汇总表

| 编号 | 类别 | 问题 | 必需位置数 | 验证 | 现有工具检查 |
|---|---|---|---:|---|---|
| OV01 | 工程概览 | 这个工程声明了哪些游戏模块？分别在哪个 .uproject 里声明，Build.cs 在哪里？ | 4 | source-verified | 图谱关键词：not_applicable（知识图谱不含插件/Target 清单）；离线工具合计：hit |
| OV02 | 工程概览 | 工程里有哪些本地插件？其中哪些是 GameFeature 插件（放在 Plugins/GameFeatures 下）？ | 17 | source-verified | 图谱关键词：not_applicable（知识图谱不含插件/Target 清单）；离线工具合计：hit |
| OV03 | 工程概览 | 工程定义了哪些 Target？它们的 Target.cs 文件分别在哪里？ | 10 | source-verified | 图谱关键词：not_applicable（知识图谱不含插件/Target 清单）；离线工具合计：hit |
| SY01 | 符号定义 | ULyraEquipmentManagerComponent::EquipItem 的定义在哪个文件的哪一行？ | 1 | source-verified | 图谱关键词：hit；离线工具合计：hit |
| SY02 | 符号定义 | ULyraPawnData 这个类型定义在哪里？它有哪些成员字段？ | 1 | source-verified | 图谱关键词：partial；离线工具合计：partial |
| SY03 | 符号定义 | 工程里有哪些名为 OnExperienceLoaded 的函数定义？分别在哪里？（同名定义不只一个） | 6 | source-verified | 图谱关键词：hit；离线工具合计：hit |
| SY04 | 符号定义 | ULyraEquipmentManagerComponent 类在哪个头文件里定义？ | 1 | source-verified | 图谱关键词：partial；离线工具合计：partial |
| XR01 | 跨文件引用 | ULyraEquipmentManagerComponent::EquipItem 在项目代码里被哪些地方调用？ | 1 | source-verified | 图谱关键词：hit；离线工具合计：hit |
| XR02 | 跨文件引用 | ULyraPawnExtensionComponent::InitializeAbilitySystem 是在哪里被调用的？ | 1 | source-verified | 图谱关键词：hit；离线工具合计：hit |
| XR03 | 跨文件引用 | ULyraAbilitySet::GiveToAbilitySystem 在项目里有哪些调用位置？ | 3 | source-verified | 图谱关键词：partial；离线工具合计：hit |
| XR04 | 跨文件引用 | 哪些代码会调用 ULyraEquipmentManagerComponent::UnequipItem？ | 2 | source-verified | 图谱关键词：hit；离线工具合计：hit |
| XR05 | 跨文件引用 | 项目 C++ 中有哪些类直接继承自 ULyraGameplayAbility？ | 6 | source-verified | 图谱关键词：hit；离线工具合计：hit |
| XR06 | 跨文件引用 | ULyraExperienceManagerComponent::SetCurrentExperience 在哪里被调用？ | 1 | source-verified | 图谱关键词：hit；离线工具合计：hit |
| XR07 | 跨文件引用 | Experience 加载完成后，哪些地方注册了 OnExperienceLoaded 回调（调用 CallOrRegister_OnExperienceLoaded 系列函数）？ | 3 | source-verified | 图谱关键词：hit；离线工具合计：hit |
| MS01 | 消息与 Tag | Gameplay Message 通道 Lyra.Elimination.Message 在 C++ 里由哪里发出？ | 1 | source-verified | 图谱关键词：hit；离线工具合计：hit |
| MS02 | 消息与 Tag | 哪些 C++ 代码监听了 Lyra.Elimination.Message？ | 3 | source-verified | 图谱关键词：hit；离线工具合计：hit |
| MS03 | 消息与 Tag | Lyra.Damage.Message 在哪里发出，又在哪里被监听？ | 3 | source-verified | 图谱关键词：hit；离线工具合计：hit |
| MS04 | 消息与 Tag | ShooterCore 的连续淘汰（ElimChain）处理器在哪里广播消息？它广播的通道在代码里能确定吗？ | 1 | source-verified | 图谱关键词：hit；离线工具合计：hit |
| MS05 | 消息与 Tag | Lyra.Inventory.Message.StackChanged 这个消息在哪里定义、在哪里发出？ | 1 | source-verified | 图谱关键词：hit；离线工具合计：hit |
| MS06 | 消息与 Tag | ShooterGame.GamePhase.* 这些阶段 Tag 在哪些配置文件里声明？ | 4 | source-verified | 图谱关键词：miss；离线工具合计：hit |
| CF01 | 配置引用 | 项目使用的 AssetManager 类在哪个配置项里指定？这个类的 C++ 定义在哪里？ | 2 | source-verified | 图谱关键词：partial；离线工具合计：partial |
| CF02 | 配置引用 | 默认 GameMode 在哪里配置？它指向哪个资产，这个资产文件在哪里？ | 2 | source-verified | 图谱关键词：partial；离线工具合计：partial |
| CF03 | 配置引用 | 游戏默认启动的地图在哪里配置，是哪张地图？ | 1 | source-verified | 图谱关键词：hit；离线工具合计：hit |
| CF04 | 配置引用 | AbilitySystemGlobals 和 GameplayCueManager 分别被替换成了哪个项目类？在哪里配置，类定义在哪里？ | 4 | source-verified | 图谱关键词：partial；离线工具合计：partial |
| CF05 | 配置引用 | LyraAssetManager 的兜底 DefaultPawnData 在哪里配置，指向哪个资产？ | 1 | source-verified | 图谱关键词：hit；离线工具合计：hit |
| CF06 | 配置引用 | LyraExperienceDefinition 这类主资产在配置里登记为从哪些目录扫描？ | 1 | source-verified | 图谱关键词：hit；离线工具合计：hit |
| CF07 | 配置引用 | GameFeature 子系统使用的项目策略类在哪里配置？ | 1 | source-verified | 图谱关键词：hit；离线工具合计：hit |
| EA01 | Editor 资产 | 蓝图 B_LyraGameMode 的父类是哪个 C++ 类？ | 1 | asset-strings-verified | 图谱关键词：miss（离线图谱没有 Editor 资产内容）；离线工具合计：not_run（需要 Editor） |
| EA02 | Editor 资产 | 默认 Experience 资产 B_LyraDefaultExperience 指定了哪个 PawnData 和哪个 HUD 布局？ | 1 | asset-strings-verified | 图谱关键词：miss（离线图谱没有 Editor 资产内容）；离线工具合计：not_run（需要 Editor） |
| EA03 | Editor 资产 | ShooterCore 的 HeroData_ShooterGame 使用了哪个 AbilityTagRelationshipMapping 资产和哪个 AbilitySet？ | 2 | asset-strings-verified | 图谱关键词：miss（离线图谱没有 Editor 资产内容）；离线工具合计：not_run（需要 Editor） |
| EA04 | Editor 资产 | AbilitySet_ShooterHero 里给能力配置了哪些 InputTag？ | 1 | asset-strings-verified | 图谱关键词：miss（离线图谱没有 Editor 资产内容）；离线工具合计：not_run（需要 Editor） |
| EA05 | Editor 资产 | 关卡 L_InteractionTestMap 里放置了哪些可交互物体（Actor）？ | 1 | asset-strings-verified | 图谱关键词：miss（离线图谱没有 Editor 资产内容）；离线工具合计：not_run（需要 Editor） |
| EA06 | Editor 资产 | 蓝图 B_InteractableRock 在交互选项里授予哪个交互能力？ | 1 | asset-strings-verified | 图谱关键词：miss（离线图谱没有 Editor 资产内容）；离线工具合计：not_run（需要 Editor） |
| EA07 | Editor 资产 | Ability Tag Relationship Mapping 资产 TagRelationships_ShooterHero 里出现了哪些能力 Tag 和状态 Tag？ | 1 | asset-strings-verified | 图谱关键词：miss（离线图谱没有 Editor 资产内容）；离线工具合计：not_run（需要 Editor） |
| L01 | Lyra 保留问题改造 | Lyra 中玩家的 Ability System Component 由哪个对象持有？ | 1 | source-verified | 图谱关键词：hit；离线工具合计：hit |
| L02 | Lyra 保留问题改造 | Lyra 的 Game Phase 如何使用 Gameplay Tag 区分阶段？相关代码和资产在哪里？ | 2 | source-verified | 图谱关键词：partial；离线工具合计：partial |
| L03 | Lyra 保留问题改造 | Lyra 如何通过 Input Tag 激活 Gameplay Ability？相关代码在哪里？ | 4 | source-verified | 图谱关键词：partial；离线工具合计：hit |
| L04 | Lyra 保留问题改造 | Lyra 的 Ability Tag Relationship Mapping 在哪里配置？ | 2 | source-verified | 图谱关键词：hit；离线工具合计：hit |
| L05 | Lyra 保留问题改造 | Lyra 的交互选项通过什么 Gameplay Tag 触发交互能力？相关代码和资产在哪里？ | 2 | source-verified | 图谱关键词：partial；离线工具合计：partial |
| L06 | Lyra 保留问题改造 | Lyra 的 Inventory 和 Equipment 在所有权与网络复制上有什么区别？应该去哪些文件查看？ | 4 | source-verified | 图谱关键词：partial；离线工具合计：hit |
| L07 | Lyra 保留问题改造 | Lyra 中装备实例在装备和卸下时如何创建与销毁？相关代码在哪里？ | 2 | source-verified | 图谱关键词：partial；离线工具合计：hit |
| L08 | Lyra 保留问题改造 | Lyra 的 ExperienceDefinition 和 GameMode 有什么关系？相关代码在哪里？ | 3 | source-verified | 图谱关键词：partial；离线工具合计：hit |
| L09 | Lyra 保留问题改造 | Lyra 的 CommonUser 插件提供哪些登录和会话能力？相关代码在哪里？ | 2 | source-verified | 图谱关键词：partial；离线工具合计：partial |
| L10 | Lyra 保留问题改造 | Lyra 为什么不应该用 Gameplay Cue 承担必须可靠同步的游戏逻辑？项目里与 Gameplay Cue 相关的代码在哪里？ | 1 | source-verified | 图谱关键词：partial；离线工具合计：partial |

“现有工具检查”一栏：hit 表示全部必需位置（到行，或无行号时到文件）出现在工具输出中；partial 表示只出现一部分，或只出现文件而未到行；miss 表示没有出现。

## 5. 题目详情

### 工程概览

#### OV01　这个工程声明了哪些游戏模块？分别在哪个 .uproject 里声明，Build.cs 在哪里？

- 期望位置：
  - LyraStarterGame.uproject:8 [source-verified]
  - Source/LyraGame/LyraGame.Build.cs [source-verified]
  - LyraStarterGame.uproject:17 [source-verified]
  - Source/LyraEditor/LyraEditor.Build.cs [source-verified]
- 可接受的较粗位置：LyraStarterGame.uproject（只给出工程描述符）；Source/LyraGame/ 或 Source/LyraEditor/ 目录
- 评分（closed_set）：两个模块名都给出，并至少定位到 .uproject 中的声明行或对应 Build.cs，记为命中；只给出 .uproject 或模块目录记为部分命中。
- 核实依据：读取 LyraStarterGame.uproject 的 Modules 数组（第 8、17 行），并确认两个 Build.cs 文件存在。
- 可用工具：现有 CLI `ue_read_project_descriptor`、`ue_find_build_descriptor`；计划中的 MCP 工具 `ue_project_overview`
- 现有工具检查：图谱关键词 not_applicable（知识图谱不含插件/Target 清单），离线工具合计 hit（关键词：LyraGame）

#### OV02　工程里有哪些本地插件？其中哪些是 GameFeature 插件（放在 Plugins/GameFeatures 下）？

- 期望位置：
  - Plugins/AsyncMixin/AsyncMixin.uplugin [source-verified]
  - Plugins/CommonGame/CommonGame.uplugin [source-verified]
  - Plugins/CommonLoadingScreen/CommonLoadingScreen.uplugin [source-verified]
  - Plugins/CommonUser/CommonUser.uplugin [source-verified]
  - Plugins/GameSettings/GameSettings.uplugin [source-verified]
  - Plugins/GameSubtitles/GameSubtitles.uplugin [source-verified]
  - Plugins/GameplayMessageRouter/GameplayMessageRouter.uplugin [source-verified]
  - Plugins/LyraExampleContent/LyraExampleContent.uplugin [source-verified]
  - Plugins/LyraExtTool/LyraExtTool.uplugin [source-verified]
  - Plugins/ModularGameplayActors/ModularGameplayActors.uplugin [source-verified]
  - Plugins/PocketWorlds/PocketWorlds.uplugin [source-verified]
  - Plugins/UIExtension/UIExtension.uplugin [source-verified]
  - Plugins/GameFeatures/ShooterCore/ShooterCore.uplugin [source-verified]
  - Plugins/GameFeatures/ShooterExplorer/ShooterExplorer.uplugin [source-verified]
  - Plugins/GameFeatures/ShooterMaps/ShooterMaps.uplugin [source-verified]
  - Plugins/GameFeatures/ShooterTests/ShooterTests.uplugin [source-verified]
  - Plugins/GameFeatures/TopDownArena/TopDownArena.uplugin [source-verified]
- 可接受的较粗位置：Plugins/ 目录和 Plugins/GameFeatures/ 目录
- 评分（closed_set）：列出 17 个 .uplugin 中至少 15 个，并正确区分 5 个 GameFeature 插件，记为命中；只给出 Plugins/ 目录记为部分命中。列出不存在的插件按误报记录。
- 核实依据：列出仓库中全部 *.uplugin（共 17 个，其中 Plugins/GameFeatures 下 5 个）。
- 可用工具：现有 CLI `ue_find_build_descriptor`、`ue_read_plugin_descriptor`；计划中的 MCP 工具 `ue_project_overview`
- 现有工具检查：图谱关键词 not_applicable（知识图谱不含插件/Target 清单），离线工具合计 hit

#### OV03　工程定义了哪些 Target？它们的 Target.cs 文件分别在哪里？

- 期望位置：
  - Source/LyraClient.Target.cs [source-verified]
  - Source/LyraEditor.Target.cs [source-verified]
  - Source/LyraGame.Target.cs [source-verified]
  - Source/LyraGameEOS.Target.cs [source-verified]
  - Source/LyraGameSteam.Target.cs [source-verified]
  - Source/LyraGameSteamEOS.Target.cs [source-verified]
  - Source/LyraServer.Target.cs [source-verified]
  - Source/LyraServerEOS.Target.cs [source-verified]
  - Source/LyraServerSteam.Target.cs [source-verified]
  - Source/LyraServerSteamEOS.Target.cs [source-verified]
- 可接受的较粗位置：Source/ 目录
- 评分（closed_set）：列出 10 个 Target 中至少 9 个并给出文件路径记为命中；只给出 Source/ 目录记为部分命中。
- 核实依据：列出 Source/*.Target.cs 共 10 个；ue_inspect_targets 输出同样列出 10 个 Target。
- 可用工具：现有 CLI `ue_inspect_targets`；计划中的 MCP 工具 `ue_project_overview`
- 现有工具检查：图谱关键词 not_applicable（知识图谱不含插件/Target 清单），离线工具合计 hit

### 符号定义

#### SY01　ULyraEquipmentManagerComponent::EquipItem 的定义在哪个文件的哪一行？

- 期望位置：
  - Source/LyraGame/Equipment/LyraEquipmentManagerComponent.cpp:148 （ULyraEquipmentManagerComponent::EquipItem） [source-verified]
  - Source/LyraGame/Equipment/LyraEquipmentManagerComponent.h:123 （ULyraEquipmentManagerComponent::EquipItem） [补充，source-verified]
- 可接受的较粗位置：Source/LyraGame/Equipment/LyraEquipmentManagerComponent.cpp + 函数名 EquipItem
- 评分（any_sufficient）：给出 .cpp:148 记为命中；给出 .cpp 文件加函数名记为部分命中（可接受的较粗位置）；只给出头文件声明不算命中，记为部分命中。
- 核实依据：rg 查找 'ULyraEquipmentManagerComponent::EquipItem(' 定义于 .cpp 第 148 行，声明于 .h 第 123 行。
- 可用工具：现有 CLI `ue_inspect_cxx_function（需先知道文件）`、`ue_list_cxx_functions`；计划中的 MCP 工具 `ue_symbol`
- 现有工具检查：图谱关键词 hit，离线工具合计 hit（关键词：EquipItem）

#### SY02　ULyraPawnData 这个类型定义在哪里？它有哪些成员字段？

- 期望位置：
  - Source/LyraGame/Character/LyraPawnData.h:25 （ULyraPawnData） [source-verified]
  - Source/LyraGame/Character/LyraPawnData.h:37 （ULyraPawnData::PawnClass） [补充，source-verified]
  - Source/LyraGame/Character/LyraPawnData.h:41 （ULyraPawnData::AbilitySets） [补充，source-verified]
  - Source/LyraGame/Character/LyraPawnData.h:45 （ULyraPawnData::TagRelationshipMapping） [补充，source-verified]
  - Source/LyraGame/Character/LyraPawnData.h:49 （ULyraPawnData::InputConfig） [补充，source-verified]
  - Source/LyraGame/Character/LyraPawnData.h:53 （ULyraPawnData::DefaultCameraMode） [补充，source-verified]
- 可接受的较粗位置：Source/LyraGame/Character/LyraPawnData.h + 类型名 ULyraPawnData
- 评分（any_sufficient）：定位到 LyraPawnData.h:25 或该文件加类型名即命中；成员字段列表用于检查 ue_symbol 输出是否完整，不作为定位评分的必要条件。
- 核实依据：rg 确认 class ULyraPawnData 在第 25 行；ue_inspect_cxx_type 输出的 member_anchors 行号为 37/41/45/49/53。
- 可用工具：现有 CLI `ue_inspect_cxx_type（需先知道文件）`、`ue_list_cxx_types`；计划中的 MCP 工具 `ue_symbol`
- 现有工具检查：图谱关键词 partial，离线工具合计 partial（关键词：ULyraPawnData）

#### SY03　工程里有哪些名为 OnExperienceLoaded 的函数定义？分别在哪里？（同名定义不只一个）

- 期望位置：
  - Source/LyraGame/GameModes/LyraGameMode.cpp:305 （ALyraGameMode::OnExperienceLoaded） [source-verified]
  - Source/LyraGame/Player/LyraPlayerState.cpp:109 （ALyraPlayerState::OnExperienceLoaded） [source-verified]
  - Source/LyraGame/Teams/LyraTeamCreationComponent.cpp:46 （ULyraTeamCreationComponent::OnExperienceLoaded） [source-verified]
  - Source/LyraGame/GameModes/LyraBotCreationComponent.cpp:32 （ULyraBotCreationComponent::OnExperienceLoaded） [source-verified]
  - Source/LyraGame/UI/Frontend/LyraFrontendStateComponent.cpp:67 （ULyraFrontendStateComponent::OnExperienceLoaded） [source-verified]
  - Source/LyraGame/Settings/LyraSettingsLocal.cpp:532 （ULyraSettingsLocal::OnExperienceLoaded） [source-verified]
- 可接受的较粗位置：以上各文件 + 函数名 OnExperienceLoaded
- 评分（closed_set）：这是多定义题：应列出全部 6 个定义，不能只挑一个。列出至少 5 个记为命中，列出 2 到 4 个或只给文件名记为部分命中；只给 1 个记为未命中。
- 核实依据：rg '::OnExperienceLoaded' 找到 6 处定义。注意 LyraSettingsLocal::OnExperienceLoaded 无参数，签名与其余不同。
- 可用工具：现有 CLI `ue_inspect_cxx_function（需逐个文件调用）`；计划中的 MCP 工具 `ue_symbol（多定义时应返回候选列表）`
- 现有工具检查：图谱关键词 hit，离线工具合计 hit（关键词：OnExperienceLoaded）

#### SY04　ULyraEquipmentManagerComponent 类在哪个头文件里定义？

- 期望位置：
  - Source/LyraGame/Equipment/LyraEquipmentManagerComponent.h:115 （ULyraEquipmentManagerComponent） [source-verified]
- 可接受的较粗位置：Source/LyraGame/Equipment/LyraEquipmentManagerComponent.h + 类型名
- 评分（any_sufficient）：给出 .h:115 记为命中；给出头文件加类型名记为部分命中。
- 核实依据：rg 确认类定义在第 115 行（第 17 行为前置声明，不算定义）。
- 可用工具：现有 CLI `ue_list_cxx_types`、`ue_inspect_cxx_type`；计划中的 MCP 工具 `ue_symbol`
- 现有工具检查：图谱关键词 partial，离线工具合计 partial（关键词：ULyraEquipmentManagerComponent）

### 跨文件引用

#### XR01　ULyraEquipmentManagerComponent::EquipItem 在项目代码里被哪些地方调用？

- 期望位置：
  - Source/LyraGame/Equipment/LyraQuickBarComponent.cpp:100 （ULyraQuickBarComponent::EquipItemInSlot） [source-verified]
- 可接受的较粗位置：Source/LyraGame/Equipment/LyraQuickBarComponent.cpp + 函数名 EquipItemInSlot
- 评分（closed_set）：调用点按位置计：找全 1 个必需调用点记为命中；找到一部分记为部分命中；把 unresolved/candidate 的调用点说成确定调用不扣定位分，但记录为可信度标注错误。
- 核实依据：rg 'EquipItem\b' 只有 LyraQuickBarComponent.cpp:100 一处调用（其余为定义和声明）。
- 可用工具：现有 CLI `ue_analyze_cxx_dependencies`；计划中的 MCP 工具 `ue_references`、`ue_graph_query`
- 现有工具检查：图谱关键词 hit，离线工具合计 hit（关键词：EquipItem）

#### XR02　ULyraPawnExtensionComponent::InitializeAbilitySystem 是在哪里被调用的？

- 期望位置：
  - Source/LyraGame/Character/LyraHeroComponent.cpp:164 （ULyraHeroComponent::HandleChangeInitState） [source-verified]
- 可接受的较粗位置：Source/LyraGame/Character/LyraHeroComponent.cpp + 函数名 HandleChangeInitState
- 评分（closed_set）：调用点按位置计：找全 1 个必需调用点记为命中；找到一部分记为部分命中；把 unresolved/candidate 的调用点说成确定调用不扣定位分，但记录为可信度标注错误。
- 核实依据：rg 'InitializeAbilitySystem\(' 只有 LyraHeroComponent.cpp:164 一处调用。
- 可用工具：现有 CLI `ue_analyze_cxx_dependencies`；计划中的 MCP 工具 `ue_references`、`ue_graph_query`
- 现有工具检查：图谱关键词 hit，离线工具合计 hit（关键词：InitializeAbilitySystem）

#### XR03　ULyraAbilitySet::GiveToAbilitySystem 在项目里有哪些调用位置？

- 期望位置：
  - Source/LyraGame/Player/LyraPlayerState.cpp:207 （ALyraPlayerState::SetPawnData） [source-verified]
  - Source/LyraGame/GameFeatures/GameFeatureAction_AddAbilities.cpp:219 （UGameFeatureAction_AddAbilities::AddActorAbilities） [source-verified]
  - Source/LyraGame/Equipment/LyraEquipmentManagerComponent.cpp:93 （FLyraEquipmentList::AddEntry） [source-verified]
- 可接受的较粗位置：以上各文件 + 调用者函数名
- 评分（closed_set）：调用点按位置计：找全 3 个必需调用点记为命中；找到一部分记为部分命中；把 unresolved/candidate 的调用点说成确定调用不扣定位分，但记录为可信度标注错误。 第 3 处在当前依赖分析中是 unresolved，若工具把它列为“未解析调用（调用位置已知）”也算找到该位置。
- 核实依据：rg 'GiveToAbilitySystem' 找到 3 处调用；依赖分析结果中前两处为 confirmed 调用边，第 3 处（LyraEquipmentManagerComponent.cpp:93）被列为 unresolved（outside_project_or_unresolved_name）。
- 可用工具：现有 CLI `ue_analyze_cxx_dependencies`；计划中的 MCP 工具 `ue_references`、`ue_graph_query`
- 现有工具检查：图谱关键词 partial，离线工具合计 hit（关键词：GiveToAbilitySystem）

#### XR04　哪些代码会调用 ULyraEquipmentManagerComponent::UnequipItem？

- 期望位置：
  - Source/LyraGame/Equipment/LyraQuickBarComponent.cpp:117 （ULyraQuickBarComponent::UnequipItemInSlot） [source-verified]
  - Source/LyraGame/Equipment/LyraEquipmentManagerComponent.cpp:215 （ULyraEquipmentManagerComponent::UninitializeComponent） [source-verified]
- 可接受的较粗位置：以上文件 + 调用者函数名
- 评分（closed_set）：调用点按位置计：找全 2 个必需调用点记为命中；找到一部分记为部分命中；把 unresolved/candidate 的调用点说成确定调用不扣定位分，但记录为可信度标注错误。
- 核实依据：rg 'UnequipItem' 找到这两处调用（LyraQuickBarComponent.cpp 其余出现是 UnequipItemInSlot）。
- 可用工具：现有 CLI `ue_analyze_cxx_dependencies`；计划中的 MCP 工具 `ue_references`、`ue_graph_query`
- 现有工具检查：图谱关键词 hit，离线工具合计 hit（关键词：UnequipItem）

#### XR05　项目 C++ 中有哪些类直接继承自 ULyraGameplayAbility？

- 期望位置：
  - Source/LyraGame/AbilitySystem/Phases/LyraGamePhaseAbility.h:14 （ULyraGamePhaseAbility） [source-verified]
  - Source/LyraGame/AbilitySystem/Abilities/LyraGameplayAbility_Death.h:22 （ULyraGameplayAbility_Death） [source-verified]
  - Source/LyraGame/AbilitySystem/Abilities/LyraGameplayAbility_Jump.h:21 （ULyraGameplayAbility_Jump） [source-verified]
  - Source/LyraGame/AbilitySystem/Abilities/LyraGameplayAbility_Reset.h:23 （ULyraGameplayAbility_Reset） [source-verified]
  - Source/LyraGame/Equipment/LyraGameplayAbility_FromEquipment.h:18 （ULyraGameplayAbility_FromEquipment） [source-verified]
  - Source/LyraGame/Interaction/Abilities/LyraGameplayAbility_Interact.h:23 （ULyraGameplayAbility_Interact） [source-verified]
- 可接受的较粗位置：以上各头文件 + 子类名
- 评分（closed_set）：找全 6 个直接子类记为命中；找到 3 到 5 个记为部分命中。蓝图子类不在本题范围内（需要 Editor）。
- 核实依据：rg ': public ULyraGameplayAbility$' 找到 6 个直接子类；ULyraGameplayAbility_RangedWeapon 继承自 ULyraGameplayAbility_FromEquipment，是间接子类，不计入。
- 可用工具：现有 CLI `ue_analyze_cxx_dependencies`；计划中的 MCP 工具 `ue_references（kinds=inherits）`、`ue_graph_query`
- 现有工具检查：图谱关键词 hit，离线工具合计 hit（关键词：ULyraGameplayAbility）

#### XR06　ULyraExperienceManagerComponent::SetCurrentExperience 在哪里被调用？

- 期望位置：
  - Source/LyraGame/GameModes/LyraGameMode.cpp:297 （ALyraGameMode::OnMatchAssignmentGiven） [source-verified]
- 可接受的较粗位置：Source/LyraGame/GameModes/LyraGameMode.cpp + 函数名 OnMatchAssignmentGiven
- 评分（closed_set）：调用点按位置计：找全 1 个必需调用点记为命中；找到一部分记为部分命中；把 unresolved/candidate 的调用点说成确定调用不扣定位分，但记录为可信度标注错误。
- 核实依据：rg 'SetCurrentExperience' 只有 LyraGameMode.cpp:297 一处调用。
- 可用工具：现有 CLI `ue_analyze_cxx_dependencies`；计划中的 MCP 工具 `ue_references`、`ue_graph_query`
- 现有工具检查：图谱关键词 hit，离线工具合计 hit（关键词：SetCurrentExperience）

#### XR07　Experience 加载完成后，哪些地方注册了 OnExperienceLoaded 回调（调用 CallOrRegister_OnExperienceLoaded 系列函数）？

- 期望位置：
  - Source/LyraGame/GameModes/LyraGameMode.cpp:459 （ALyraGameMode::InitGameState） [source-verified]
  - Source/LyraGame/Player/LyraPlayerState.cpp:181 （ALyraPlayerState::PostInitializeComponents） [source-verified]
  - Source/LyraGame/GameModes/AsyncAction_ExperienceReady.cpp:80 （UAsyncAction_ExperienceReady::Step2_ListenToExperienceLoading） [source-verified]
  - Source/LyraGame/Teams/LyraTeamCreationComponent.cpp:43 （ULyraTeamCreationComponent） [补充，source-verified]
  - Source/LyraGame/GameModes/LyraBotCreationComponent.cpp:29 （ULyraBotCreationComponent） [补充，source-verified]
  - Source/LyraGame/UI/Frontend/LyraFrontendStateComponent.cpp:38 （ULyraFrontendStateComponent） [补充，source-verified]
- 可接受的较粗位置：以上文件 + 调用者类型或函数名
- 评分（closed_set）：3 个必需位置（普通优先级）全部找到记为命中；高/低优先级的 3 处为补充，找到可记录但不影响命中。
- 核实依据：rg 'CallOrRegister_OnExperienceLoaded' 的调用点：普通优先级 3 处，_HighPriority 2 处，_LowPriority 1 处（不含函数自身定义）。
- 可用工具：现有 CLI `ue_analyze_cxx_dependencies`；计划中的 MCP 工具 `ue_references`、`ue_graph_query`
- 现有工具检查：图谱关键词 hit，离线工具合计 hit（关键词：CallOrRegister_OnExperienceLoaded）

### 消息与 Tag

#### MS01　Gameplay Message 通道 Lyra.Elimination.Message 在 C++ 里由哪里发出？

- 期望位置：
  - Source/LyraGame/Character/LyraHealthComponent.cpp:181 （ULyraHealthComponent::HandleOutOfHealth） [source-verified]
  - Source/LyraGame/Character/LyraHealthComponent.cpp:22 （TAG_Lyra_Elimination_Message） [补充，source-verified]
- 可接受的较粗位置：Source/LyraGame/Character/LyraHealthComponent.cpp + 函数名 HandleOutOfHealth
- 评分（any_sufficient）：给出 LyraHealthComponent.cpp:181 记为命中；给出该文件加函数名记为部分命中。
- 核实依据：rg BroadcastMessage 与 Lyra.Elimination.Message：第 22 行定义静态 Tag，第 172 行赋给 Message.Verb，第 181 行广播；消息扫描结果把该处标为 confirmed。另有转发点（LyraGameState、LyraPlayerState、LyraVerbMessageReplication）通道为动态 Message.Verb，不算固定通道的发出位置。
- 可用工具：现有 CLI `ue_scan_cxx_gameplay_messages`；计划中的 MCP 工具 `ue_message_flow`、`ue_graph_query`
- 现有工具检查：图谱关键词 hit，离线工具合计 hit（关键词：Lyra.Elimination.Message）

#### MS02　哪些 C++ 代码监听了 Lyra.Elimination.Message？

- 期望位置：
  - Plugins/GameFeatures/ShooterCore/Source/ShooterCoreRuntime/Private/MessageProcessors/AssistProcessor.cpp:19 （UAssistProcessor::StartListening） [source-verified]
  - Plugins/GameFeatures/ShooterCore/Source/ShooterCoreRuntime/Private/MessageProcessors/ElimChainProcessor.cpp:19 （UElimChainProcessor::StartListening） [source-verified]
  - Plugins/GameFeatures/ShooterCore/Source/ShooterCoreRuntime/Private/MessageProcessors/ElimStreakProcessor.cpp:19 （UElimStreakProcessor::StartListening） [source-verified]
- 可接受的较粗位置：以上各文件 + 函数名 StartListening
- 评分（closed_set）：3 处监听全部找到记为命中；找到 1 到 2 处记为部分命中。蓝图中的监听需要 Editor，不计入。
- 核实依据：rg RegisterListener 找到 3 处使用该通道；消息扫描结果均标为 static/confirmed。
- 可用工具：现有 CLI `ue_scan_cxx_gameplay_messages`；计划中的 MCP 工具 `ue_message_flow`、`ue_graph_query`
- 现有工具检查：图谱关键词 hit，离线工具合计 hit（关键词：Lyra.Elimination.Message）

#### MS03　Lyra.Damage.Message 在哪里发出，又在哪里被监听？

- 期望位置：
  - Source/LyraGame/AbilitySystem/Attributes/LyraHealthSet.cpp:144 （ULyraHealthSet::PostGameplayEffectExecute） [source-verified]
  - Plugins/GameFeatures/ShooterCore/Source/ShooterCoreRuntime/Private/MessageProcessors/AssistProcessor.cpp:20 （UAssistProcessor::StartListening） [source-verified]
  - Source/LyraGame/Weapons/LyraDamageLogDebuggerComponent.cpp:26 （ULyraDamageLogDebuggerComponent::BeginPlay） [source-verified]
- 可接受的较粗位置：以上文件 + 函数名
- 评分（closed_set）：发出位置和两处监听都找到记为命中；只找到其中一部分记为部分命中。
- 核实依据：LyraHealthSet.cpp:19 定义 TAG_Lyra_Damage_Message，第 144 行广播；AssistProcessor.cpp:20 与 LyraDamageLogDebuggerComponent.cpp:26 监听。
- 可用工具：现有 CLI `ue_scan_cxx_gameplay_messages`；计划中的 MCP 工具 `ue_message_flow`、`ue_graph_query`
- 现有工具检查：图谱关键词 hit，离线工具合计 hit（关键词：Lyra.Damage.Message）

#### MS04　ShooterCore 的连续淘汰（ElimChain）处理器在哪里广播消息？它广播的通道在代码里能确定吗？

- 期望位置：
  - Plugins/GameFeatures/ShooterCore/Source/ShooterCoreRuntime/Private/MessageProcessors/ElimChainProcessor.cpp:53 （UElimChainProcessor::OnEliminationMessage） [unresolved，source-verified]
  - Plugins/GameFeatures/ShooterCore/Source/ShooterCoreRuntime/Private/MessageProcessors/ElimChainProcessor.cpp:46 （ElimChainMessage.Verb） [补充，unresolved，source-verified]
  - Plugins/GameFeatures/ShooterCore/Source/ShooterCoreRuntime/Public/MessageProcessors/ElimChainProcessor.h:40 （UElimChainProcessor::ElimChainTags） [补充，source-verified]
- 可接受的较粗位置：ElimChainProcessor.cpp + 函数名 OnEliminationMessage
- 评分（any_sufficient）：给出广播位置 ElimChainProcessor.cpp:53，并说明通道无法从该处静态确定（来自 ElimChainTags 映射），记为命中；只给位置、未说明通道不确定，记为部分命中；给出某个具体通道名并声称确定，记为误报。
- 核实依据：阅读 ElimChainProcessor.cpp 第 43 到 53 行：通道取自 ElimChainTags.Find(ChainCounter)，消息扫描结果把该处标为 dynamic。
- 可用工具：现有 CLI `ue_scan_cxx_gameplay_messages`；计划中的 MCP 工具 `ue_message_flow`
- 现有工具检查：图谱关键词 hit，离线工具合计 hit（关键词：OnEliminationMessage）
- 备注：本题检查“可靠性优先”：位置可以精确到行，但通道应标为不确定。

#### MS05　Lyra.Inventory.Message.StackChanged 这个消息在哪里定义、在哪里发出？

- 期望位置：
  - Source/LyraGame/Inventory/LyraInventoryManagerComponent.cpp:77 （FLyraInventoryList::BroadcastChangeMessage） [source-verified]
  - Source/LyraGame/Inventory/LyraInventoryManagerComponent.cpp:18 （TAG_Lyra_Inventory_Message_StackChanged） [补充，source-verified]
- 可接受的较粗位置：Source/LyraGame/Inventory/LyraInventoryManagerComponent.cpp + 函数名 BroadcastChangeMessage
- 评分（any_sufficient）：给出第 77 行记为命中；给出该文件加函数名记为部分命中。
- 核实依据：rg 确认第 18 行定义、第 77 行广播。
- 可用工具：现有 CLI `ue_scan_cxx_gameplay_messages`；计划中的 MCP 工具 `ue_message_flow`、`ue_graph_query`
- 现有工具检查：图谱关键词 hit，离线工具合计 hit（关键词：Lyra.Inventory.Message.StackChanged）

#### MS06　ShooterGame.GamePhase.* 这些阶段 Tag 在哪些配置文件里声明？

- 期望位置：
  - Plugins/GameFeatures/ShooterCore/Config/Tags/ShooterCoreTags.ini:54 （ShooterGame.GamePhase.Playing） [source-verified]
  - Plugins/GameFeatures/ShooterCore/Config/Tags/ShooterCoreTags.ini:55 （ShooterGame.GamePhase.PostGame） [source-verified]
  - Plugins/GameFeatures/ShooterCore/Config/Tags/ShooterCoreTags.ini:56 （ShooterGame.GamePhase.Warmup） [source-verified]
  - Config/DefaultGameplayTags.ini:102 （ShooterGame.GamePhase.MatchBeginCountdown） [source-verified]
- 可接受的较粗位置：Plugins/GameFeatures/ShooterCore/Config/Tags/ShooterCoreTags.ini；Config/DefaultGameplayTags.ini
- 评分（closed_set）：两个配置文件都找到记为命中（行号可选）；只找到一个记为部分命中。
- 核实依据：rg 'GamePhase' 在 Config 与 Plugins/*/Config 下的结果。
- 可用工具：现有 CLI `ue_scan_config_graph`；计划中的 MCP 工具 `ue_config_refs`、`ue_graph_query`
- 现有工具检查：图谱关键词 miss，离线工具合计 hit（关键词：GamePhase）

### 配置引用

#### CF01　项目使用的 AssetManager 类在哪个配置项里指定？这个类的 C++ 定义在哪里？

- 期望位置：
  - Config/DefaultEngine.ini:26 （AssetManagerClassName） [source-verified]
  - Source/LyraGame/System/LyraAssetManager.h:31 （ULyraAssetManager） [source-verified]
- 可接受的较粗位置：Config/DefaultEngine.ini；Source/LyraGame/System/LyraAssetManager.h
- 评分（closed_set）：配置项和类定义文件都找到记为命中；只找到其中一个记为部分命中。
- 核实依据：DefaultEngine.ini 第 26 行；LyraAssetManager.h 第 31 行。配置扫描识别出该 class 引用，但知识图谱中的 class 节点没有关联到源文件。
- 可用工具：现有 CLI `ue_scan_config_graph`、`ue_list_cxx_types`；计划中的 MCP 工具 `ue_config_refs`、`ue_symbol`
- 现有工具检查：图谱关键词 partial，离线工具合计 partial（关键词：AssetManagerClassName、ULyraAssetManager）

#### CF02　默认 GameMode 在哪里配置？它指向哪个资产，这个资产文件在哪里？

- 期望位置：
  - Config/DefaultEngine.ini:66 （GlobalDefaultGameMode） [source-verified]
  - Content/B_LyraGameMode.uasset [source-verified]
- 可接受的较粗位置：Config/DefaultEngine.ini
- 评分（closed_set）：给出配置行（或 DefaultEngine.ini）并指出资产 B_LyraGameMode 记为命中；只找到配置文件记为部分命中。
- 核实依据：DefaultEngine.ini 第 66 行；Content/B_LyraGameMode.uasset 存在（本地为 LFS 指针）。
- 可用工具：现有 CLI `ue_scan_config_graph`；计划中的 MCP 工具 `ue_config_refs`、`ue_graph_query`
- 现有工具检查：图谱关键词 partial，离线工具合计 partial（关键词：GlobalDefaultGameMode、B_LyraGameMode）

#### CF03　游戏默认启动的地图在哪里配置，是哪张地图？

- 期望位置：
  - Config/DefaultEngine.ini:68 （GameDefaultMap） [source-verified]
  - Content/System/FrontEnd/Maps/L_LyraFrontEnd.umap [补充，source-verified]
- 可接受的较粗位置：Config/DefaultEngine.ini
- 评分（any_sufficient）：给出配置行或 DefaultEngine.ini 并指出 L_LyraFrontEnd 记为命中；只给配置文件记为部分命中。
- 核实依据：DefaultEngine.ini 第 68 行；地图文件存在。
- 可用工具：现有 CLI `ue_scan_config_graph`；计划中的 MCP 工具 `ue_config_refs`
- 现有工具检查：图谱关键词 hit，离线工具合计 hit（关键词：GameDefaultMap）

#### CF04　AbilitySystemGlobals 和 GameplayCueManager 分别被替换成了哪个项目类？在哪里配置，类定义在哪里？

- 期望位置：
  - Config/DefaultGame.ini:15 （AbilitySystemGlobalsClassName） [source-verified]
  - Source/LyraGame/AbilitySystem/LyraAbilitySystemGlobals.h:13 （ULyraAbilitySystemGlobals） [source-verified]
  - Config/DefaultGame.ini:18 （GlobalGameplayCueManagerClass） [source-verified]
  - Source/LyraGame/AbilitySystem/LyraGameplayCueManager.h:21 （ULyraGameplayCueManager） [source-verified]
- 可接受的较粗位置：Config/DefaultGame.ini；两个类的头文件
- 评分（closed_set）：两个配置项都找到记为命中；类定义文件作为补充。只找到一个配置项记为部分命中。
- 核实依据：DefaultGame.ini 第 15、18 行；两个头文件的类定义行。
- 可用工具：现有 CLI `ue_scan_config_graph`；计划中的 MCP 工具 `ue_config_refs`、`ue_symbol`
- 现有工具检查：图谱关键词 partial，离线工具合计 partial（关键词：AbilitySystemGlobalsClassName、GlobalGameplayCueManagerClass）

#### CF05　LyraAssetManager 的兜底 DefaultPawnData 在哪里配置，指向哪个资产？

- 期望位置：
  - Config/DefaultGame.ini:56 （DefaultPawnData） [source-verified]
  - Content/Characters/Heroes/EmptyPawnData/DefaultPawnData_EmptyPawn.uasset [补充，source-verified]
- 可接受的较粗位置：Config/DefaultGame.ini
- 评分（any_sufficient）：给出配置行或 DefaultGame.ini 并指出 DefaultPawnData_EmptyPawn 记为命中。
- 核实依据：DefaultGame.ini 第 56 行；资产文件存在，资产字符串中可见 NativeClass LyraPawnData。
- 可用工具：现有 CLI `ue_scan_config_graph`；计划中的 MCP 工具 `ue_config_refs`
- 现有工具检查：图谱关键词 hit，离线工具合计 hit（关键词：DefaultPawnData）

#### CF06　LyraExperienceDefinition 这类主资产在配置里登记为从哪些目录扫描？

- 期望位置：
  - Config/DefaultGame.ini:65 （PrimaryAssetTypesToScan: LyraExperienceDefinition） [source-verified]
- 可接受的较粗位置：Config/DefaultGame.ini
- 评分（any_sufficient）：给出第 65 行或 DefaultGame.ini 并指出目录 /Game/System/Experiences 记为命中。注意插件中的 Experience 资产不在这一目录下，本题只问配置登记的扫描目录。
- 核实依据：DefaultGame.ini 第 65 行，Directories=((Path="/Game/System/Experiences"))，SpecificAssets 含 B_LyraFrontEnd_Experience。
- 可用工具：现有 CLI `ue_scan_config_graph`；计划中的 MCP 工具 `ue_config_refs`、`ue_graph_query`
- 现有工具检查：图谱关键词 hit，离线工具合计 hit（关键词：LyraExperienceDefinition）

#### CF07　GameFeature 子系统使用的项目策略类在哪里配置？

- 期望位置：
  - Config/DefaultGame.ini:52 （GameFeaturesManagerClassName） [source-verified]
  - Source/LyraGame/GameFeatures/LyraGameFeaturePolicy.h:19 （ULyraGameFeaturePolicy） [补充，source-verified]
- 可接受的较粗位置：Config/DefaultGame.ini
- 评分（any_sufficient）：给出第 52 行或 DefaultGame.ini 并指出 ULyraGameFeaturePolicy 记为命中。
- 核实依据：DefaultGame.ini 第 52 行；LyraGameFeaturePolicy.h 第 19 行。
- 可用工具：现有 CLI `ue_scan_config_graph`；计划中的 MCP 工具 `ue_config_refs`
- 现有工具检查：图谱关键词 hit，离线工具合计 hit（关键词：GameFeaturesManagerClassName）

### Editor 资产

#### EA01　蓝图 B_LyraGameMode 的父类是哪个 C++ 类？

- 期望位置：
  - Content/B_LyraGameMode.uasset （LyraGameMode；对象/属性: ParentClass） [asset-strings-verified]
  - Source/LyraGame/GameModes/LyraGameMode.h:37 （ALyraGameMode） [补充，source-verified]
- 可接受的较粗位置：Content/B_LyraGameMode.uasset（资产级）
- 评分（any_sufficient）：指出 B_LyraGameMode 的父类为 LyraGameMode 并给出资产路径记为命中；只给出资产路径记为部分命中。
- 核实依据：本地 Content/B_LyraGameMode.uasset 只是 Git LFS 指针；从该镜像提交 87981b5 的 LFS 内容提取字符串，可见 ParentClass Class'/Script/LyraGame.LyraGameMode'。未在 Editor 中打开。
- 可用工具：现有 CLI `ue_editor_scan_blueprint_structure`、`ue_editor_inspect_blueprint（需要 Editor）`；计划中的 MCP 工具 `ue_editor_query（需要 Editor）`
- 现有工具检查：图谱关键词 miss（离线图谱没有 Editor 资产内容），离线工具合计 not_run（需要 Editor）（关键词：B_LyraGameMode）。所需位置在 Editor 资产内；离线图谱没有 Editor 证据，本机没有 Editor，Editor 扫描未运行。

#### EA02　默认 Experience 资产 B_LyraDefaultExperience 指定了哪个 PawnData 和哪个 HUD 布局？

- 期望位置：
  - Content/System/Experiences/B_LyraDefaultExperience.uasset （SimplePawnData；对象/属性: DefaultPawnData） [asset-strings-verified]
  - Content/System/Experiences/B_LyraDefaultExperience.uasset （W_DefaultHUDLayout；对象/属性: Actions[].Layout (GameFeatureAction_AddWidgets)） [补充，asset-strings-verified]
- 可接受的较粗位置：Content/System/Experiences/B_LyraDefaultExperience.uasset（资产级）
- 评分（any_sufficient）：指出 SimplePawnData 并给出该 Experience 资产路径记为命中；只给出资产路径记为部分命中。
- 核实依据：LFS 内容字符串中可见 /Game/Characters/Heroes/SimplePawnData/SimplePawnData、DefaultPawnData、/Game/UI/Hud/W_DefaultHUDLayout、GameFeatureAction_AddWidgets。属性与值的对应关系由字符串推断，未在 Editor 中核对。
- 可用工具：现有 CLI `ue_editor_scan_primary_assets`、`ue_editor_scan_blueprint_structure（需要 Editor）`；计划中的 MCP 工具 `ue_editor_query（需要 Editor）`
- 现有工具检查：图谱关键词 miss（离线图谱没有 Editor 资产内容），离线工具合计 not_run（需要 Editor）。所需位置在 Editor 资产内；离线图谱没有 Editor 证据，本机没有 Editor，Editor 扫描未运行。

#### EA03　ShooterCore 的 HeroData_ShooterGame 使用了哪个 AbilityTagRelationshipMapping 资产和哪个 AbilitySet？

- 期望位置：
  - Plugins/GameFeatures/ShooterCore/Content/Game/HeroData_ShooterGame.uasset （TagRelationships_ShooterHero；对象/属性: TagRelationshipMapping） [asset-strings-verified]
  - Plugins/GameFeatures/ShooterCore/Content/Game/HeroData_ShooterGame.uasset （AbilitySet_ShooterHero；对象/属性: AbilitySets） [asset-strings-verified]
- 可接受的较粗位置：Plugins/GameFeatures/ShooterCore/Content/Game/HeroData_ShooterGame.uasset（资产级）
- 评分（closed_set）：两个引用都指出记为命中；只给出 HeroData 资产路径记为部分命中。
- 核实依据：LFS 内容字符串中可见 TagRelationshipMapping、/ShooterCore/Game/TagRelationships_ShooterHero、AbilitySets、/ShooterCore/Game/AbilitySet_ShooterHero。
- 可用工具：现有 CLI `ue_editor_scan_data_assets`、`ue_editor_scan_primary_assets（需要 Editor）`；计划中的 MCP 工具 `ue_editor_query（需要 Editor）`
- 现有工具检查：图谱关键词 miss（离线图谱没有 Editor 资产内容），离线工具合计 not_run（需要 Editor）。所需位置在 Editor 资产内；离线图谱没有 Editor 证据，本机没有 Editor，Editor 扫描未运行。

#### EA04　AbilitySet_ShooterHero 里给能力配置了哪些 InputTag？

- 期望位置：
  - Plugins/GameFeatures/ShooterCore/Content/Game/AbilitySet_ShooterHero.uasset （InputTag.Jump, InputTag.Weapon.ADS, InputTag.Weapon.Grenade, InputTag.Ability.Dash, InputTag.Ability.Melee, InputTag.Ability.Emote, InputTag.Ability.Quickslot.Drop, InputTag.Ability.Quickslot；对象/属性: GrantedGameplayAbilities[].InputTag） [asset-strings-verified]
- 可接受的较粗位置：Plugins/GameFeatures/ShooterCore/Content/Game/AbilitySet_ShooterHero.uasset（资产级）
- 评分（any_sufficient）：给出该资产路径并列出其中大部分 InputTag 记为命中；只给出资产路径记为部分命中。
- 核实依据：LFS 内容字符串中可见上述 8 个 InputTag.* 以及对应的 GA_* 能力类引用。
- 可用工具：现有 CLI `ue_editor_scan_data_assets（需要 Editor）`；计划中的 MCP 工具 `ue_editor_query（需要 Editor）`
- 现有工具检查：图谱关键词 miss（离线图谱没有 Editor 资产内容），离线工具合计 not_run（需要 Editor）。所需位置在 Editor 资产内；离线图谱没有 Editor 证据，本机没有 Editor，Editor 扫描未运行。

#### EA05　关卡 L_InteractionTestMap 里放置了哪些可交互物体（Actor）？

- 期望位置：
  - Plugins/GameFeatures/ShooterExplorer/Content/Maps/L_InteractionTestMap.umap （对象/属性: B_InteractableRock3, B_InteractableRock6（B_InteractableRock）） [asset-strings-verified]
  - Plugins/GameFeatures/ShooterExplorer/Content/Maps/L_InteractionTestMap.umap （对象/属性: B_InteractableChair 类的 Actor（实例名未从字符串确认）） [补充，asset-strings-verified]
- 可接受的较粗位置：Plugins/GameFeatures/ShooterExplorer/Content/Maps/L_InteractionTestMap.umap（关卡级）
- 评分（any_sufficient）：给出关卡路径并指出其中有 B_InteractableRock / B_InteractableChair 记为命中；只给出关卡路径记为部分命中。按可靠性原则，Actor 实例名只在能确认时给出。
- 核实依据：LFS 内容字符串中可见 /ShooterExplorer/Items/B_InteractableRock、B_InteractableChair、B_InteractableRock3、B_InteractableRock6，以及 LyraWorldSettings、LyraPlayerStart*。
- 可用工具：现有 CLI `ue_editor_scan_level_actors（需要 Editor）`；计划中的 MCP 工具 `ue_editor_query（需要 Editor）`
- 现有工具检查：图谱关键词 miss（离线图谱没有 Editor 资产内容），离线工具合计 not_run（需要 Editor）。所需位置在 Editor 资产内；离线图谱没有 Editor 证据，本机没有 Editor，Editor 扫描未运行。

#### EA06　蓝图 B_InteractableRock 在交互选项里授予哪个交互能力？

- 期望位置：
  - Plugins/GameFeatures/ShooterExplorer/Content/Items/B_InteractableRock.uasset （GA_Interaction_Collect；对象/属性: InteractionOption.InteractionAbilityToGrant） [asset-strings-verified]
- 可接受的较粗位置：Plugins/GameFeatures/ShooterExplorer/Content/Items/B_InteractableRock.uasset（资产级）
- 评分（any_sufficient）：指出 GA_Interaction_Collect 并给出资产路径记为命中；只给资产路径记为部分命中。
- 核实依据：LFS 内容字符串中可见 InteractionOption、InteractionAbilityToGrant、/ShooterExplorer/Interact/GA_Interaction_Collect；父类为 LyraWorldCollectable。
- 可用工具：现有 CLI `ue_editor_scan_blueprint_structure`、`ue_editor_inspect_blueprint（需要 Editor）`；计划中的 MCP 工具 `ue_editor_query（需要 Editor）`
- 现有工具检查：图谱关键词 miss（离线图谱没有 Editor 资产内容），离线工具合计 not_run（需要 Editor）。所需位置在 Editor 资产内；离线图谱没有 Editor 证据，本机没有 Editor，Editor 扫描未运行。

#### EA07　Ability Tag Relationship Mapping 资产 TagRelationships_ShooterHero 里出现了哪些能力 Tag 和状态 Tag？

- 期望位置：
  - Plugins/GameFeatures/ShooterCore/Content/Game/TagRelationships_ShooterHero.uasset （Ability.Type.Action(.ADS/.Dash/.Drop/.Emote/.Grenade/.Melee/.Reload/.WeaponFire), Movement.Mode.Falling, Status.Death.Dead, Status.Death.Dying；对象/属性: AbilityTagRelationships） [asset-strings-verified]
- 可接受的较粗位置：Plugins/GameFeatures/ShooterCore/Content/Game/TagRelationships_ShooterHero.uasset（资产级）
- 评分（any_sufficient）：给出资产路径记为命中所需的最低要求；列出其中的 Tag 为补充。每条映射中哪个 Tag 阻止或取消哪个 Tag 的对应关系无法从字符串可靠确认，不作要求。
- 核实依据：LFS 内容字符串中可见上述 Tag 以及 AbilityTagsToBlock、AbilityTagsToCancel、ActivationRequiredTags、ActivationBlockedTags 字段名；NativeClass 为 LyraAbilityTagRelationshipMapping。
- 可用工具：现有 CLI `ue_editor_scan_data_assets（需要 Editor）`；计划中的 MCP 工具 `ue_editor_query（需要 Editor）`
- 现有工具检查：图谱关键词 miss（离线图谱没有 Editor 资产内容），离线工具合计 not_run（需要 Editor）。所需位置在 Editor 资产内；离线图谱没有 Editor 证据，本机没有 Editor，Editor 扫描未运行。

### Lyra 保留问题改造

#### L01　Lyra 中玩家的 Ability System Component 由哪个对象持有？

- 来源：`edittools/tests/fixtures/lyra_question_holdout.json` 中的 L01
- 期望位置：
  - Source/LyraGame/Player/LyraPlayerState.h:153 （ALyraPlayerState::AbilitySystemComponent） [source-verified]
  - Source/LyraGame/Player/LyraPlayerState.cpp:34 （ALyraPlayerState::ALyraPlayerState） [补充，source-verified]
  - Source/LyraGame/Character/LyraPawnExtensionComponent.cpp:105 （ULyraPawnExtensionComponent::InitializeAbilitySystem） [补充，source-verified]
  - Source/LyraGame/GameModes/LyraGameState.h:86 （ALyraGameState::AbilitySystemComponent） [补充，source-verified]
- 可接受的较粗位置：Source/LyraGame/Player/LyraPlayerState.h 或 LyraPlayerState.cpp + 类型名 ALyraPlayerState
- 评分（any_sufficient）：指出 ALyraPlayerState 并给出 LyraPlayerState.h:153（或该文件）记为命中；只给出 LyraPlayerState 文件记为部分命中。
- 核实依据：LyraPlayerState.h:153 声明成员，LyraPlayerState.cpp:34 创建子对象；LyraHeroComponent.cpp:164 把 PlayerState 的 ASC 交给 PawnExtensionComponent 初始化。
- 可用工具：现有 CLI `ue_analyze_cxx_dependencies`、`knowledge_query neighbors`；计划中的 MCP 工具 `ue_graph_query`、`ue_references`、`ue_symbol`
- 现有工具检查：图谱关键词 hit，离线工具合计 hit（关键词：AbilitySystemComponent）

#### L02　Lyra 的 Game Phase 如何使用 Gameplay Tag 区分阶段？相关代码和资产在哪里？

- 来源：`edittools/tests/fixtures/lyra_question_holdout.json` 中的 L02
- 期望位置：
  - Source/LyraGame/AbilitySystem/Phases/LyraGamePhaseAbility.h:44 （ULyraGamePhaseAbility::GamePhaseTag） [source-verified]
  - Source/LyraGame/AbilitySystem/Phases/LyraGamePhaseSubsystem.h:46 （ULyraGamePhaseSubsystem） [source-verified]
  - Plugins/GameFeatures/ShooterCore/Content/Experiences/Phases/Phase_Playing.uasset （ShooterGame.GamePhase.Playing；对象/属性: GamePhaseTag） [补充，asset-strings-verified]
  - Plugins/GameFeatures/ShooterCore/Content/Experiences/Phases/Phase_Warmup.uasset （ShooterGame.GamePhase.Warmup；对象/属性: GamePhaseTag） [补充，asset-strings-verified]
  - Plugins/GameFeatures/ShooterCore/Content/Experiences/Phases/Phase_PostGame.uasset （ShooterGame.GamePhase.PostGame；对象/属性: GamePhaseTag） [补充，asset-strings-verified]
- 可接受的较粗位置：Source/LyraGame/AbilitySystem/Phases/ 目录
- 评分（closed_set）：两个 C++ 位置（或 Phases 目录）都找到记为命中；阶段蓝图资产为补充。
- 核实依据：LyraGamePhaseAbility.h:35-44 的注释和 GamePhaseTag 成员；LyraGamePhaseSubsystem.h:38-46 的注释和类定义。三个 Phase_* 蓝图的 LFS 字符串中可见 ParentClass LyraGamePhaseAbility、GamePhaseTag 及各自的 ShooterGame.GamePhase.* 值。
- 可用工具：现有 CLI `ue_list_cxx_types`、`ue_inspect_cxx_type`；计划中的 MCP 工具 `ue_symbol`、`ue_graph_query`、`ue_editor_query（需要 Editor）`
- 现有工具检查：图谱关键词 partial，离线工具合计 partial（关键词：GamePhase）

#### L03　Lyra 如何通过 Input Tag 激活 Gameplay Ability？相关代码在哪里？

- 来源：`edittools/tests/fixtures/lyra_question_holdout.json` 中的 L03
- 期望位置：
  - Source/LyraGame/AbilitySystem/LyraAbilitySet.cpp:118 （ULyraAbilitySet::GiveToAbilitySystem） [source-verified]
  - Source/LyraGame/Character/LyraHeroComponent.cpp:343 （ULyraHeroComponent::Input_AbilityInputTagPressed） [source-verified]
  - Source/LyraGame/AbilitySystem/LyraAbilitySystemComponent.cpp:186 （ULyraAbilitySystemComponent::AbilityInputTagPressed） [source-verified]
  - Source/LyraGame/AbilitySystem/LyraAbilitySystemComponent.cpp:216 （ULyraAbilitySystemComponent::ProcessAbilityInput） [source-verified]
  - Source/LyraGame/Player/LyraPlayerController.cpp:380 （ALyraPlayerController::PostProcessInput） [补充，source-verified]
- 可接受的较粗位置：Source/LyraGame/AbilitySystem/LyraAbilitySystemComponent.cpp + 函数名；Source/LyraGame/Character/LyraHeroComponent.cpp + 函数名
- 评分（closed_set）：4 个必需位置中找到至少 3 个记为命中；找到 1 到 2 个记为部分命中。
- 核实依据：逐行阅读上述文件确认：LyraAbilitySet.cpp:118 写入 InputTag；LyraHeroComponent.cpp:283 绑定输入、343-351 转发；LyraAbilitySystemComponent.cpp:192 比较 Spec 上的 InputTag，216 起的 ProcessAbilityInput 在 283 行调用 TryActivateAbility；LyraPlayerController.cpp:380 调用 ProcessAbilityInput。
- 可用工具：现有 CLI `ue_inspect_cxx_function`、`ue_analyze_cxx_dependencies`；计划中的 MCP 工具 `ue_symbol`、`ue_references`
- 现有工具检查：图谱关键词 partial，离线工具合计 hit（关键词：InputTag、ProcessAbilityInput）

#### L04　Lyra 的 Ability Tag Relationship Mapping 在哪里配置？

- 来源：`edittools/tests/fixtures/lyra_question_holdout.json` 中的 L04
- 期望位置：
  - Source/LyraGame/Character/LyraPawnData.h:45 （ULyraPawnData::TagRelationshipMapping） [source-verified]
  - Source/LyraGame/Character/LyraPawnExtensionComponent.cpp:146 （ULyraPawnExtensionComponent::InitializeAbilitySystem） [source-verified]
  - Source/LyraGame/AbilitySystem/LyraAbilityTagRelationshipMapping.h:42 （ULyraAbilityTagRelationshipMapping） [补充，source-verified]
  - Plugins/GameFeatures/ShooterCore/Content/Game/HeroData_ShooterGame.uasset （TagRelationships_ShooterHero；对象/属性: TagRelationshipMapping） [补充，asset-strings-verified]
- 可接受的较粗位置：Source/LyraGame/Character/LyraPawnData.h + 字段名 TagRelationshipMapping
- 评分（closed_set）：配置字段 LyraPawnData.h:45 和应用位置 LyraPawnExtensionComponent.cpp:146 都找到记为命中；只找到其中一个记为部分命中。
- 核实依据：rg 'TagRelationshipMapping' 的全部结果；HeroData_ShooterGame 的 LFS 字符串中可见 TagRelationships_ShooterHero。
- 可用工具：现有 CLI `ue_inspect_cxx_type`、`ue_analyze_cxx_dependencies`；计划中的 MCP 工具 `ue_symbol`、`ue_references`、`ue_editor_query（需要 Editor）`
- 现有工具检查：图谱关键词 hit，离线工具合计 hit（关键词：TagRelationshipMapping）

#### L05　Lyra 的交互选项通过什么 Gameplay Tag 触发交互能力？相关代码和资产在哪里？

- 来源：`edittools/tests/fixtures/lyra_question_holdout.json` 中的 L05
- 期望位置：
  - Source/LyraGame/Interaction/Abilities/LyraGameplayAbility_Interact.cpp:18 （TAG_Ability_Interaction_Activate） [source-verified]
  - Source/LyraGame/Interaction/Abilities/LyraGameplayAbility_Interact.cpp:96 （ULyraGameplayAbility_Interact::TriggerInteraction） [source-verified]
  - Source/LyraGame/Interaction/Abilities/LyraGameplayAbility_Interact.cpp:114 （ULyraGameplayAbility_Interact::TriggerInteraction） [补充，source-verified]
  - Plugins/GameFeatures/ShooterExplorer/Content/Interact/GA_Interaction_Collect.uasset （Ability.Interaction.Activate；对象/属性: AbilityTriggers） [补充，asset-strings-verified]
- 可接受的较粗位置：Source/LyraGame/Interaction/Abilities/LyraGameplayAbility_Interact.cpp + 函数名 TriggerInteraction
- 评分（closed_set）：找到 LyraGameplayAbility_Interact.cpp 中的 Tag 定义或使用位置，并能指出 Tag 为 Ability.Interaction.Activate，记为命中；只给出该文件记为部分命中。
- 核实依据：阅读 LyraGameplayAbility_Interact.cpp 第 18、96、114-117 行；GA_Interaction_Collect 的 LFS 字符串中可见 Ability.Interaction.Activate 和 AbilityTriggers、TriggerSource GameplayEvent。
- 可用工具：现有 CLI `ue_inspect_cxx_function`、`ue_scan_cxx_gameplay_messages`；计划中的 MCP 工具 `ue_symbol`、`ue_editor_query（需要 Editor）`
- 现有工具检查：图谱关键词 partial，离线工具合计 partial（关键词：TriggerInteraction）

#### L06　Lyra 的 Inventory 和 Equipment 在所有权与网络复制上有什么区别？应该去哪些文件查看？

- 来源：`edittools/tests/fixtures/lyra_question_holdout.json` 中的 L06
- 期望位置：
  - Source/LyraGame/Inventory/LyraInventoryManagerComponent.h:170 （FLyraInventoryList InventoryList） [source-verified]
  - Source/LyraGame/Inventory/LyraInventoryManagerComponent.cpp:156 （ULyraInventoryManagerComponent::GetLifetimeReplicatedProps） [补充，source-verified]
  - Source/LyraGame/Inventory/LyraInventoryManagerComponent.cpp:92 （FLyraInventoryList::AddEntry） [source-verified]
  - Source/LyraGame/Equipment/LyraEquipmentManagerComponent.h:155 （FLyraEquipmentList EquipmentList） [source-verified]
  - Source/LyraGame/Equipment/LyraEquipmentManagerComponent.cpp:145 （ULyraEquipmentManagerComponent::GetLifetimeReplicatedProps） [补充，source-verified]
  - Source/LyraGame/Equipment/LyraEquipmentManagerComponent.cpp:86 （FLyraEquipmentList::AddEntry） [source-verified]
  - Source/LyraGame/Inventory/LyraInventoryItemInstance.cpp:19 （ULyraInventoryItemInstance::GetLifetimeReplicatedProps） [补充，source-verified]
  - Source/LyraGame/Equipment/LyraEquipmentInstance.cpp:35 （ULyraEquipmentInstance::GetLifetimeReplicatedProps） [补充，source-verified]
- 可接受的较粗位置：Source/LyraGame/Inventory/ 目录；Source/LyraGame/Equipment/ 目录
- 评分（closed_set）：按宗旨只评定位：Inventory 和 Equipment 两侧的管理组件文件都找到记为命中；只找到一侧记为部分命中。不评价 AI 对区别本身的解释。
- 核实依据：阅读两个 Manager 组件的头文件和实现，确认复制列表、DOREPLIFETIME 和 NewObject 创建位置。
- 可用工具：现有 CLI `ue_list_cxx_types`、`ue_inspect_cxx_type`；计划中的 MCP 工具 `ue_symbol`、`ue_project_overview`
- 现有工具检查：图谱关键词 partial，离线工具合计 hit（关键词：InventoryList、EquipmentList）

#### L07　Lyra 中装备实例在装备和卸下时如何创建与销毁？相关代码在哪里？

- 来源：`edittools/tests/fixtures/lyra_question_holdout.json` 中的 L07
- 期望位置：
  - Source/LyraGame/Equipment/LyraEquipmentManagerComponent.cpp:86 （FLyraEquipmentList::AddEntry） [source-verified]
  - Source/LyraGame/Equipment/LyraEquipmentManagerComponent.cpp:148 （ULyraEquipmentManagerComponent::EquipItem） [补充，source-verified]
  - Source/LyraGame/Equipment/LyraEquipmentManagerComponent.cpp:109 （FLyraEquipmentList::RemoveEntry） [source-verified]
  - Source/LyraGame/Equipment/LyraEquipmentManagerComponent.cpp:121 （FLyraEquipmentList::RemoveEntry） [补充，source-verified]
  - Source/LyraGame/Equipment/LyraEquipmentInstance.cpp:91 （ULyraEquipmentInstance::DestroyEquipmentActors） [补充，source-verified]
  - Source/LyraGame/Equipment/LyraEquipmentManagerComponent.cpp:167 （ULyraEquipmentManagerComponent::UnequipItem） [补充，source-verified]
- 可接受的较粗位置：Source/LyraGame/Equipment/LyraEquipmentManagerComponent.cpp + 函数名 AddEntry / RemoveEntry
- 评分（closed_set）：创建位置（AddEntry:86）和移除位置（RemoveEntry:109）都找到记为命中；只找到其中一个记为部分命中。
- 核实依据：阅读 LyraEquipmentManagerComponent.cpp 第 68-127、148-179 行和 LyraEquipmentInstance.cpp 第 91 行起。注意：RemoveEntry 从列表中移除实例并销毁生成的 Actor，实例对象本身未见显式销毁调用。
- 可用工具：现有 CLI `ue_inspect_cxx_function`、`ue_analyze_cxx_dependencies`；计划中的 MCP 工具 `ue_symbol`、`ue_references`
- 现有工具检查：图谱关键词 partial，离线工具合计 hit（关键词：AddEntry、RemoveEntry）

#### L08　Lyra 的 ExperienceDefinition 和 GameMode 有什么关系？相关代码在哪里？

- 来源：`edittools/tests/fixtures/lyra_question_holdout.json` 中的 L08
- 期望位置：
  - Source/LyraGame/GameModes/LyraGameMode.cpp:88 （ALyraGameMode::HandleMatchAssignmentIfNotExpectingOne） [source-verified]
  - Source/LyraGame/GameModes/LyraGameMode.cpp:289 （ALyraGameMode::OnMatchAssignmentGiven） [source-verified]
  - Source/LyraGame/GameModes/LyraExperienceManagerComponent.h:30 （ULyraExperienceManagerComponent） [source-verified]
  - Source/LyraGame/GameModes/LyraGameState.cpp:32 （ALyraGameState::ALyraGameState） [补充，source-verified]
  - Source/LyraGame/GameModes/LyraExperienceDefinition.h:16 （ULyraExperienceDefinition） [补充，source-verified]
- 可接受的较粗位置：Source/LyraGame/GameModes/LyraGameMode.cpp；Source/LyraGame/GameModes/LyraExperienceManagerComponent.h
- 评分（closed_set）：LyraGameMode.cpp 与 LyraExperienceManagerComponent 两处都找到记为命中；只找到一处记为部分命中。
- 核实依据：阅读 LyraGameMode.cpp 第 80-164、289-303 行，LyraExperienceManagerComponent.h 第 30 行，LyraGameState.cpp 第 32 行。
- 可用工具：现有 CLI `ue_inspect_cxx_function`、`ue_analyze_cxx_dependencies`；计划中的 MCP 工具 `ue_symbol`、`ue_references`
- 现有工具检查：图谱关键词 partial，离线工具合计 hit（关键词：OnMatchAssignmentGiven、ULyraExperienceManagerComponent）

#### L09　Lyra 的 CommonUser 插件提供哪些登录和会话能力？相关代码在哪里？

- 来源：`edittools/tests/fixtures/lyra_question_holdout.json` 中的 L09
- 期望位置：
  - Plugins/CommonUser/Source/CommonUser/Public/CommonUserSubsystem.h:211 （UCommonUserSubsystem） [source-verified]
  - Plugins/CommonUser/Source/CommonUser/Public/CommonSessionSubsystem.h:271 （UCommonSessionSubsystem） [source-verified]
  - Plugins/CommonUser/Source/CommonUser/Public/CommonUserSubsystem.h:290 （UCommonUserSubsystem::TryToInitializeForLocalPlay） [补充，source-verified]
  - Plugins/CommonUser/Source/CommonUser/Public/CommonUserSubsystem.h:301 （UCommonUserSubsystem::TryToLoginForOnlinePlay） [补充，source-verified]
  - Plugins/CommonUser/Source/CommonUser/Public/CommonSessionSubsystem.h:292 （UCommonSessionSubsystem::HostSession） [补充，source-verified]
  - Plugins/CommonUser/Source/CommonUser/Public/CommonSessionSubsystem.h:300 （UCommonSessionSubsystem::JoinSession） [补充，source-verified]
  - Plugins/CommonUser/Source/CommonUser/Public/AsyncAction_CommonUserInitialize.h:24 （UAsyncAction_CommonUserInitialize） [补充，source-verified]
- 可接受的较粗位置：Plugins/CommonUser/ 目录
- 评分（closed_set）：两个子系统头文件都找到记为命中；只找到 Plugins/CommonUser 目录或其中一个文件记为部分命中。
- 核实依据：列出 Plugins/CommonUser 的头文件，并确认类定义和主要函数声明所在行。
- 可用工具：现有 CLI `ue_read_plugin_descriptor`、`ue_list_cxx_types`；计划中的 MCP 工具 `ue_project_overview`、`ue_symbol`
- 现有工具检查：图谱关键词 partial，离线工具合计 partial（关键词：CommonUser）

#### L10　Lyra 为什么不应该用 Gameplay Cue 承担必须可靠同步的游戏逻辑？项目里与 Gameplay Cue 相关的代码在哪里？

- 来源：`edittools/tests/fixtures/lyra_question_holdout.json` 中的 L10
- 期望位置：
  - Source/LyraGame/AbilitySystem/LyraGameplayCueManager.h:21 （ULyraGameplayCueManager） [source-verified]
  - Config/DefaultGame.ini:18 （GlobalGameplayCueManagerClass） [补充，source-verified]
  - Config/DefaultGame.ini:20-21 （GameplayCueNotifyPaths） [补充，source-verified]
- 可接受的较粗位置：Source/LyraGame/AbilitySystem/LyraGameplayCueManager.h
- 评分（any_sufficient）：只评定位：找到 ULyraGameplayCueManager 的定义文件记为命中。“为什么”属于设计原因，项目源码中没有直接说明，需要 AI 结合 Epic 文档判断，不作为评分内容。
- 核实依据：rg 'Cue' 查找项目内 Cue 相关代码；在 Source/LyraGame 中未找到解释 GameplayCue 可靠性的注释。原问题出自 Epic 的 GAS 文档。
- 可用工具：现有 CLI `ue_list_cxx_types`、`ue_scan_config_graph`；计划中的 MCP 工具 `ue_symbol`、`ue_config_refs`
- 现有工具检查：图谱关键词 partial，离线工具合计 partial（关键词：GameplayCue）
- 验证状态：partially_answerable_from_project
- 备注：原问题是“为什么”，项目内只能定位到相关实现，原因本身不在项目文件中。建议 M5 使用时只按定位评分。

## 6. 保留的事实回归用例

保留现有 Lyra 检索用例作为事实正确性回归检测，不在本问题集中重复。它们检查单文件或成对头/源文件中的函数调用和类型成员，不等同于自然语言定位评分。

| 文件 | 用例数 | 说明 | 测试 |
|---|---:|---|---|
| `tests/fixtures/lyra_retrieval_accuracy.json` | 27 | Source evidence and guidance checks; not an automatic natural-language routing score. | `tests/test_lyra_retrieval_accuracy.py` |
| `tests/fixtures/lyra_retrieval_sampling.json` | 30 | 30 个已用于规则复核的样本，不是保留集。 | `tests/test_lyra_retrieval_sampling.py` |
| `tests/fixtures/lyra_retrieval_holdout_v3.json` | 4 | 规则 v3 后冻结的 4 个保留样本。 | `tests/test_lyra_retrieval_sampling.py（同一测试文件加载）` |
| **合计** | **61** | | |

不作为检测依据：`edittools/ue_editor_tools/question_router.py` 中的 200 个问题路由模板。

## 7. 现有工具检查结果

只读运行 ue_analyze_cxx_dependencies、ue_scan_cxx_gameplay_messages、ue_scan_config_graph（通过 ci_shim 规避 Linux 路径大小写问题），使用已构建的离线知识图谱 kg.json（来源为上述三者，不含 Editor 证据）。对每题用人工选取的关键词做 graph search + neighbors + evidence，并检查期望位置（文件:行，或无行号时的文件）是否出现在结果中。概览题检查 information_pool 生成的 fg.sqlite 是否包含对应文件。Editor 扫描未运行。

注意：关键词由人工选取，相当于已经知道该搜什么；结果表示“工具输出中是否含有该位置”，不表示 AI 能从自然语言问题直接得到它。

图谱关键词查询：not_applicable（知识图谱不含插件/Target 清单） 3，hit 19，partial 14，miss 1，miss（离线图谱没有 Editor 资产内容） 7。

离线工具合计：hit 28，partial 9，not_run（需要 Editor） 7。

主要发现：

- **用中文原题直接做图谱 search，44 题全部返回 0 个节点。** 图谱 search 按名称子串匹配，需要先从问题中提取符号名或 Tag 名。这符合“由 AI 自己选择查询词”的设计，但也说明 MCP 输出和技能说明应提示 AI 使用符号名查询。
- XR03：`FLyraEquipmentList::AddEntry` 在 `LyraEquipmentManagerComponent.cpp:93` 调用 `GiveToAbilitySystem`，依赖分析把它列为 unresolved，因此按调用关系查邻居时图谱里没有这条边；但 unresolved 调用列表中保留了调用位置，所以离线工具合计仍算找到。
- CF01、CF02、CF04：配置扫描能给出配置行和被引用的类名或资产名，但不会进一步给出该类的 C++ 定义文件，需要再用符号查询。
- 类型定义题（SY02、SY04）和部分类位置只能定位到文件：图谱中的类型节点记录了文件，但没有记录定义行号。按可靠性原则，这属于可接受的较粗位置。
- Editor 资产题：离线图谱没有 Editor 证据，本机也没有 Editor，因此 Editor 扫描没有运行。

## 8. 限制和未完成事项

- **其他 UE 版本：** 本机只有 Lyra 5.7 镜像，没有 5.4、5.5、5.6、5.8、5.9 的工程源码。JSON 中为这些版本保留了占位项（`other_ue_versions`，状态 `needs_project_source`），没有编写题目，也没有填写位置。
- **Editor 资产：** 本地 Lyra 的 `.uasset`/`.umap` 是 Git LFS 指针。资产内容是从该提交的 LFS 对象中提取可读字符串来核对的，所以只能确认资产里出现了哪些名称，不能确认属性与值的对应关系、蓝图节点连接或 Actor 实例的全部细节。这些题目标为 asset-strings-verified，没有在 Editor 中打开核对。资产字符串文件保存在 `asset_strings/`。
- **L10** 原问题是“为什么”，项目源码中没有解释 GameplayCue 可靠性的内容，只能定位到相关实现，已标为 partially_answerable_from_project。
- 期望位置由本次逐条阅读源码、配置和资产字符串确定，建议由你抽查一部分，特别是 closed_set 题目是否有遗漏的位置。
- 工具检查使用人工选取的关键词，只说明工具输出里是否含有该位置，不代表 AI 从自然语言问题出发就能找到。
