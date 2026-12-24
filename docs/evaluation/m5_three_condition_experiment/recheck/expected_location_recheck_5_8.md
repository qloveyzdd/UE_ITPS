# 期望位置在 UE 5.8 Lyra 工程中的核对（评分前）

> 状态：只做了评分前的位置核对和实验准备。没有答题，没有产生任何答题结果。问题集 `docs/evaluation/location_questions.json` 没有修改。
> 详细逐题记录：`expected_location_recheck_5_8.json`。

- 题目依据：Lyra 5.7 镜像 `/workspace/ue_itps_eval/lyra/Rimor4`（提交 `87981b5a`）。
- 核对对象：UE 5.8 Lyra 工程的只读快照 `/workspace/ue_itps_experiment/lyra58`（来源 `E:\UEProject5.8\LyraStarterGame`，`EngineAssociation` 为 GUID `{D4FEB1A2-4705-4BA5-16D9-3FA462E7DACB}`）。快照不含 `.uasset`/`.umap` 内容，只有 `asset_file_list.tsv`（8689 个资产的路径和字节数）。

## 做法

- 文本位置：检查文件是否存在；有行号的，比较 5.7 镜像该行与 5.8 同一行号的内容。不同时，在 5.8 的同一文件中查找 5.7 该行内容的出现位置。
- 资产位置：检查路径是否在 `asset_file_list.tsv` 中。
- `acceptable_coarser_answers`：提取其中的路径、目录和文件名，检查在 5.8 中是否存在。
- 另外比较两份工程的插件清单、Target 清单和资产清单。

## 汇总（44 题，160 个期望位置）

| 类别 | 题数 | 题目 |
|---|---|---|
| 所有期望位置的文件和行号不变 | 39 | 其余题目 |
| 有行号移动 | 5 | SY03、CF01、CF02、CF03、L03 |
| 有文件或资产缺失 | 0 | — |
| 资产内容需要 Editor 才能核对 | 10 | EA01–EA07、L02、L04、L05 |
| 答案集合有变化（位置本身都在） | 1 | OV02 |

位置层面：108 个带行号的文本位置行号不变，29 个只到文件的文本位置文件存在，5 个行号移动，3 个资产位置确认文件存在，15 个资产位置确认文件存在但内容未核对。`acceptable_coarser_answers` 中的路径在 5.8 中都存在。

## 差异清单

### 行号移动

| 题号 | 位置 | 必需 | 5.7 行 | 5.8 行 | 依据（5.7 该行内容，在 5.8 同一文件中只出现一次） |
|---|---|---|---|---|---|
| SY03 | `Source/LyraGame/Settings/LyraSettingsLocal.cpp` `ULyraSettingsLocal::OnExperienceLoaded` | 是 | 532 | 537 | `void ULyraSettingsLocal::OnExperienceLoaded()` |
| CF01 | `Config/DefaultEngine.ini` `AssetManagerClassName` | 是 | 26 | 31 | `AssetManagerClassName=/Script/LyraGame.LyraAssetManager` |
| CF02 | `Config/DefaultEngine.ini` `GlobalDefaultGameMode` | 是 | 66 | 71 | `GlobalDefaultGameMode=/Game/B_LyraGameMode.B_LyraGameMode_C` |
| CF03 | `Config/DefaultEngine.ini` `GameDefaultMap` | 是 | 68 | 73 | `GameDefaultMap=/Game/System/FrontEnd/Maps/L_LyraFrontEnd.L_LyraFrontEnd` |
| L03 | `Source/LyraGame/Player/LyraPlayerController.cpp` 中 `ProcessAbilityInput` 调用 | 否（补充） | 380 | 379 | `LyraASC->ProcessAbilityInput(DeltaTime, bGamePaused);` |

原因：`DefaultEngine.ini` 开头新增了 `[GameInput]` 一段（5 行）；`LyraSettingsLocal.cpp` 在第 532 行之前插入了代码；`LyraPlayerController.cpp` 删去了第 64 行的一行。

### 答案集合变化

- **OV02**：期望的 17 个 `.uplugin` 在 5.8 中都存在，`Plugins/GameFeatures` 下仍是 5 个。但 5.8 新增了 3 个本地插件：`Plugins/CommonStartupLoadingScreen/CommonStartupLoadingScreen.uplugin`、`Plugins/GreenRoom/GreenRoom.uplugin`、`Plugins/RedRoom/RedRoom.uplugin`（共 20 个）。原评分规则按 17 个计，并写明“列出不存在的插件按误报记录”。评分前需要决定：列出这 3 个新增插件不算误报，以及是否要求列出它们。
- OV03：两份工程的 Target 都是同样的 10 个。

### 需要 Editor 才能核对内容的资产位置

以下位置的资产文件都在 `asset_file_list.tsv` 中，但资产内的期望（父类、属性值、Tag、Actor）无法从快照读取，本次没有核对，也没有推断：

- EA01 `Content/B_LyraGameMode.uasset`（ParentClass）
- EA02 `Content/System/Experiences/B_LyraDefaultExperience.uasset`（DefaultPawnData、Actions[].Layout）
- EA03 `Plugins/GameFeatures/ShooterCore/Content/Game/HeroData_ShooterGame.uasset`（TagRelationshipMapping、AbilitySets）
- EA04 `Plugins/GameFeatures/ShooterCore/Content/Game/AbilitySet_ShooterHero.uasset`（GrantedGameplayAbilities[].InputTag）
- EA05 `Plugins/GameFeatures/ShooterExplorer/Content/Maps/L_InteractionTestMap.umap`（Actor 列表）
- EA06 `Plugins/GameFeatures/ShooterExplorer/Content/Items/B_InteractableRock.uasset`（InteractionOption.InteractionAbilityToGrant）
- EA07 `Plugins/GameFeatures/ShooterCore/Content/Game/TagRelationships_ShooterHero.uasset`（AbilityTagRelationships）
- L02 `Phase_Playing`、`Phase_Warmup`、`Phase_PostGame`（ShooterCore，补充位置，GamePhaseTag）
- L04 `HeroData_ShooterGame.uasset`（补充位置）
- L05 `GA_Interaction_Collect.uasset`（补充位置，AbilityTriggers）

CF02、CF03、CF05 中的资产位置只要求资产文件本身，已确认存在。

### 与题目无关但需记录的工程差异

- 5.8 新增 6 个资产（HDR 校准界面 2 个、GreenRoom 2 个、RedRoom 2 个），没有删除资产。
- `DefaultEngine.ini` 的 `EditorStartupMap` 从 `/ShooterCore/Maps/L_ShooterGym` 改为 `/Game/System/DefaultEditorMap/L_DefaultEditorOverview`。它不是期望位置，但会影响 Editor 当时打开的关卡，EA05 的 `level_actors` 结果与此有关。


## 资产内容期望的 Editor 核对（UE 5.8，运行中的 Editor）

> 详细记录：`expected_asset_content_recheck_5_8.json`。本节只核对上面列出的 10 道题、15 个资产内容期望。没有答题，没有产生答题结果。

- Editor：UE 5.8.4，工程 `E:\UEProject5.8\LyraStarterGame`，当前打开的关卡 `/Game/System/DefaultEditorMap/L_DefaultEditorOverview`。
- 工具：`E:\UE_ITPS` 的 `1e55255`，用 `git archive` 导出到临时目录运行。主要通过 MCP `ue_editor_assets` 只读查询。
- EA02 的 `Actions[].Layout` 和 L05 的 `AbilityTriggers`，`ue_editor_assets` 不展开具体值，改用 UE_ITPS 自带的 remote execution 在 Editor 内执行只读 Python（`load_asset`、读属性和子对象、`export_text`）。
- 探测前后 Editor 的脏包列表都为空。没有修改工程，没有打开或切换关卡。

| 题号 | 资产 | 期望（object → symbol） | 5.8 Editor 实际读到 | 结论 |
|---|---|---|---|---|
| EA01 | `/Game/B_LyraGameMode` | ParentClass → LyraGameMode | parent = `/Script/LyraGame.LyraGameMode` | 一致 |
| EA02 | `/Game/System/Experiences/B_LyraDefaultExperience` | DefaultPawnData → SimplePawnData | `/Game/Characters/Heroes/SimplePawnData/SimplePawnData.SimplePawnData` | 一致 |
| EA02 | 同上 | Actions[].Layout → W_DefaultHUDLayout | Actions 只有 1 项 `GameFeatureAction_AddWidgets_0`；Layout 1 项，`LayoutClass="/Game/UI/Hud/W_DefaultHUDLayout.W_DefaultHUDLayout_C"`，`LayerID=UI.Layer.Game` | 一致 |
| EA03 | `/ShooterCore/Game/HeroData_ShooterGame` | TagRelationshipMapping → TagRelationships_ShooterHero | `/ShooterCore/Game/TagRelationships_ShooterHero.TagRelationships_ShooterHero` | 一致 |
| EA03 | 同上 | AbilitySets → AbilitySet_ShooterHero | `[/ShooterCore/Game/AbilitySet_ShooterHero.AbilitySet_ShooterHero]` | 一致 |
| EA04 | `/ShooterCore/Game/AbilitySet_ShooterHero` | GrantedGameplayAbilities[].InputTag → 8 个 InputTag | 11 项：8 个非 None 的 InputTag 与期望的 8 个相同；GA_Hero_Death、GA_SpawnEffect、LyraGameplayAbility_Reset 的 InputTag 为 None | 一致 |
| EA05 | `/ShooterExplorer/Maps/L_InteractionTestMap` | Actor：B_InteractableRock3、B_InteractableRock6（B_InteractableRock） | 未读到。`level_actors` 返回 unavailable：当前关卡是 L_DefaultEditorOverview，不是 L_InteractionTestMap | 未能核对 |
| EA05 | 同上 | B_InteractableChair 类的 Actor | 未读到，原因同上 | 未能核对 |
| EA06 | `/ShooterExplorer/Items/B_InteractableRock` | InteractionOption.InteractionAbilityToGrant → GA_Interaction_Collect | `Option.interaction_ability_to_grant = /ShooterExplorer/Interact/GA_Interaction_Collect.GA_Interaction_Collect_C` | 一致 |
| EA07 | `/ShooterCore/Game/TagRelationships_ShooterHero` | AbilityTagRelationships → 12 个 Tag | 9 条关系，出现的 Tag 正好是期望的 12 个，没有多出的 Tag | 一致 |
| L02 | `Phase_Playing` / `Phase_Warmup` / `Phase_PostGame` | GamePhaseTag → ShooterGame.GamePhase.Playing / Warmup / PostGame | 分别为 `ShooterGame.GamePhase.Playing`、`ShooterGame.GamePhase.Warmup`、`ShooterGame.GamePhase.PostGame` | 一致 |
| L04 | `/ShooterCore/Game/HeroData_ShooterGame` | TagRelationshipMapping → TagRelationships_ShooterHero | `/ShooterCore/Game/TagRelationships_ShooterHero.TagRelationships_ShooterHero` | 一致 |
| L05 | `/ShooterExplorer/Interact/GA_Interaction_Collect` | AbilityTriggers → Ability.Interaction.Activate | 1 项，`(TriggerTag=(TagName="Ability.Interaction.Activate"),TriggerSource=GameplayEvent)` | 一致 |

汇总：15 个资产内容期望中，13 个与期望一致，0 个不一致，2 个未能核对（都在 EA05）。9 道题的资产内容全部一致；EA05 未能核对。

EA05 未能核对的原因：`level_actors` 只读取 Editor 当前打开的关卡，而当前打开的是 `L_DefaultEditorOverview`。按要求没有打开或切换关卡，也没有用 `asset_graph` 的依赖关系代替 Actor 列表。要核对 EA05，需要在 Editor 中打开 `L_InteractionTestMap` 后再读一次。
