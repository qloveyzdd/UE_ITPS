# UE ITPS

<p align="center">
  <strong>面向 Unreal Engine 工程的只读定位工具集</strong><br />
  告诉 AI 和开发者工程里有什么、内容在哪里，并给出可以回到原始文件核对的位置。
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue.svg" alt="Apache-2.0 license" /></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.11%2B-3776AB.svg?logo=python&logoColor=white" alt="Python 3.11 or newer" /></a>
  <a href="show/README.md"><img src="https://img.shields.io/badge/node.js-22.13%2B-339933.svg?logo=node.js&logoColor=white" alt="Node.js 22.13 or newer" /></a>
</p>

<p align="center">
  <img src="docs/assets/ue-itps-overview.svg" alt="UE ITPS 总览：工程材料经只读工具生成结构化结果，再用于继续定位" />
</p>

UE ITPS 用于回答“这个 Unreal Engine 工程里有什么、它们如何关联、我应该从哪里继续阅读”这类问题。工具只读明确选择的文件、配置范围或 Editor 证据，把工程描述符、构建规则、C++/C# 源码和配置转换为带有 `validation` 和 `limits` 的结构化结果，供 AI、脚本和浏览器继续使用。

工具本身不替调用方解决问题：它指出相关内容在哪里，由调用方打开原始文件阅读和判断。结果给出位置，不给出结论或修改建议。

**目录：** [定位流程](#定位流程) · [能力范围](#能力范围) · [快速开始](#快速开始) · [MCP 服务](#mcp-服务可选) · [评估](#评估) · [测试与验证](#测试与验证) · [设计边界](#设计边界)

## 定位流程

<p align="center">
  <img src="docs/assets/ue-itps-workflow.svg" alt="定位流程：AI 或使用者提出定位问题，经 MCP 服务或 CLI 调用只读分析，得到带 文件:行 或资产路径的结果，再按位置打开原始文件" />
</p>

面向 AI 的主要入口是 [MCP 服务](#mcp-服务可选)：它把常用的离线分析和 Editor 证据查询封装为 8 个工具，默认返回紧凑、分页的结果。CLI 提供同一套分析能力的命令行入口，输出完整 JSON，适合脚本调用和人工排查。

## 能力范围

| 子系统 | 作用 |
| --- | --- |
| `sourcetools/` | 工程、构建、模块、Include、类型、函数、依赖和 Scope 导航的核心 CLI |
| `edittools/` | 资产、Blueprint、配置、Gameplay Message 和知识图谱相关的 Editor/离线 CLI |
| `information_pool/` | 扫描工程文件并生成带证据的 SQLite 文件图谱 |
| `show/` | 在浏览器中本地搜索文件、证据和关系 |
| `mcp_connection_pool/` | 被动匹配宿主已暴露的 UE 只读连接 |
| `mcp_server/`、`compact/` | 可选的 stdio MCP 服务和紧凑输出投影 |
| `tests/` | 统一运行核心、组件和 Lyra 回归测试 |

## 快速开始

### 环境

- Python 3.11 或更高版本
- Node.js 22.13 或更高版本（仅运行 `show/` 时需要）
- Git，以及可用的 `parsers/tree-sitter-ue-cpp` 子模块

### 安装

```bash
git clone https://github.com/qloveyzdd/UE_ITPS.git
cd UE_ITPS
git submodule update --init --recursive
python -m pip install -r requirements.txt
python -m pip install -r requirements-dev.txt
```

### 使用核心 CLI

先发现目标工程，再明确选择一个 `.uproject`：

```bash
python sourcetools/ue_find_projects.py --search-root D:/Projects
python sourcetools/ue_list_tools.py
```

例如，查看一组 C++ 文件中的函数定义：

```bash
python sourcetools/ue_list_cxx_functions.py \
  --source D:/Projects/MyGame/Source/MyGame/Private/MyActor.cpp \
           D:/Projects/MyGame/Source/MyGame/Public/MyActor.h
```

所有 CLI 都输出 JSON。`validation` 描述本次扫描是否有问题，`limits` 说明结果边界；退出码 0、1、2 分别表示完成、发现阻断问题、参数或输入失败。

### 启动本地浏览器

`show/` 用于查看由 `information_pool/` 或知识图谱工具生成的本地 JSON/SQLite 文件：

```bash
cd show
npm ci
npm run dev
```

页面在浏览器内读取图谱，不上传数据，也不会修改 Unreal 工程。页面测试使用：

```bash
npm test
```

## MCP 服务（可选）

`mcp_server/` 把常用的离线分析和 Editor 证据查询封装成一个 stdio MCP 服务，供支持 MCP 的客户端调用。服务对工程只读；`ue_graph_build` 只写服务自己的缓存目录。它的作用是告诉调用方工程里有什么、在哪里，不判断错误，也不给出修改建议。现有 CLI 的参数、输出和退出码不受影响。

### 安装与启动

MCP 依赖是可选项，需要 Python 3.11 或更高版本：

```bash
python -m pip install -r requirements-mcp.txt
```

在仓库根目录启动：

```bash
python -m mcp_server --project D:/Projects/MyGame/MyGame.uproject
```

服务通过 stdin/stdout 交换 MCP 协议消息，日志写到 stderr。缺少 `mcp` 依赖时，服务在 stderr 给出安装提示并以退出码 2 结束。

| 启动参数 | 作用 |
| --- | --- |
| `--project X.uproject` | 工具调用的默认 `.uproject`。设置后，调用时可以省略 `project` 参数。必须是已存在的 `.uproject` 文件 |
| `--cache-dir DIR` | 图谱和分析结果的缓存目录。默认是用户缓存目录：Windows 为 `%LOCALAPPDATA%/ue-itps/cache`，macOS 为 `~/Library/Caches/ue-itps`，Linux 为 `$XDG_CACHE_HOME/ue-itps` 或 `~/.cache/ue-itps` |
| `--no-disk-cache` | 不写磁盘缓存，只在当前进程内缓存 |
| `--allow-root DIR` | 路径参数必须位于该目录内，可以重复指定。默认是 `--project` 所在目录 |

`--project` 和 `--allow-root` 都没有给出时，允许目录为空，工具调用中的路径会被拒绝并返回 `path-outside-allow-root`。因此至少应给出其中之一。调用参数里的相对路径，在有 `--project` 时相对该 `.uproject` 所在目录解析；否则相对唯一的 `--allow-root`；再否则相对当前工作目录。

### 工具

<p align="center">
  <img src="docs/assets/ue-itps-mcp-tools.svg" alt="MCP 工具地图：8 个工具分为工程与配置、符号与引用、知识图谱、消息与资产四组，结果带有 文件:行 或资产路径" />
</p>

| 工具 | 用途 |
| --- | --- |
| `ue_project_overview` | 工程组成索引：`.uproject` 声明的模块及 Build.cs 路径、EngineAssociation 与解析到的引擎版本、插件声明统计、Target 及 Target.cs 路径、本地 `.uplugin` 列表，可选 Editor 会话和单个模块的依赖与文件数 |
| `ue_graph_build` | 用离线 C++ 依赖、配置和 C++ Gameplay Message（可选已保存的 Editor 证据或现场 Editor 扫描）构建或刷新知识图谱，返回 `graph_id`、指纹、统计和校验状态，不返回图本身 |
| `ue_graph_query` | 在已构建的图谱上查询：`search`、`inspect`、`neighbors`、`trace`、`impact`、`evidence`、`uncertainty`、`domain`、`compare`、`overview` |
| `ue_references` | 工程内 C++ 调用方/被调用方、继承和字段关系；不给 `symbol` 时返回汇总计数，给 `symbol` 时返回带 `文件:行` 的关系 |
| `ue_message_flow` | 按通道列出 C++ Gameplay Message 的发布、订阅和取消订阅位置；`include_editor=true` 时合并现场 Blueprint 消息扫描，`tags=true` 时附带 Gameplay Tag 信息 |
| `ue_editor_assets` | 现场 Editor 证据：Blueprint 结构与引用、资产依赖、DataTable、DataAsset、Primary Asset 和关卡 Actor，定位到资产、图表、节点或属性。需要运行中且启用了 Python Remote Execution 的 Editor |
| `ue_config_refs` | 配置声明及其中写出的资产、类和 Gameplay Tag 引用，以及 Primary Asset 类型规则；不带过滤条件时返回计数和文件汇总，带 `query`、`file` 或 `reference_kind` 时返回带 `文件:行` 的声明 |
| `ue_symbol` | 定位 C++ 函数或类型定义。只有一个匹配时返回签名、`文件:行`、引用到的符号或成员；同名定义有多个时返回候选列表（限定名和 `文件:行`），不替调用方选择 |

所有工具都接受 `project`（默认用 `--project`）、`detail`（`summary` / `compact` / `full`）、`limit`、`cursor`、`max_bytes`、`limits`、`warnings` 和 `format`。各工具自己的参数见客户端列出的工具说明。

### 输出约定

- **默认紧凑输出。** `format` 默认为 `compact`，返回不缩进的 JSON；`pretty` 返回同样内容的缩进 JSON；`cli` 返回对应 CLI 写出的原始文档，使用 `indent=2`。
- **8 KB 上限与分页。** 单次结果默认上限 8 KB，可用 `max_bytes` 调整，最大 64 KB。列表默认每页 50 条，`limit` 最大 200。结果带 `page: {returned, total, next_cursor}`，没有后续页时省略 `next_cursor`。超过字节上限时按条目截断，标记 `truncated: true` 并给出 `next_cursor`；把 `next_cursor` 作为下一次调用的 `cursor` 继续读取。cursor 对应的快照变化后返回 `cursor_stale`，需要重新查询。
- **省略的字段。** 紧凑输出省略默认值和空值，字段缺失表示默认值或空，不表示未知。
- **limits。** 结果默认只带 `limits_ref`；完整的职责和边界说明通过资源 `ue-itps://limits/v1` 读取，或传 `limits=true` 内联。
- **warnings。** `warnings` 可选 `grouped`（默认，按代码分组计数）、`all` 或 `none`。
- **`unavailable`。** 表示某项信息这次没能取得，并附原因和引擎版本（能取得时），例如 Editor 缺少 Blueprint 工具集而改用回退读取、DataAsset 或属性读取失败、GameplayTagsToolset 不可用。它不等于“工程里没有这项内容”，也不应被当作空列表。
- **错误。** 参数、输入或读取失败，以及找不到可用 Editor 时，结果为 `isError: true`，内容是 `{error: {kind, code, message}, hint?}`，例如 `editor-unavailable`。分析完成但有阻断问题的结果仍正常返回，`status` 为 `error`。

### 客户端配置示例

通用的 stdio 配置（`mcpServers` 格式），把占位路径换成实际路径，`command` 指向安装了 `requirements-mcp.txt` 的 Python 3.11+ 解释器：

```json
{
  "mcpServers": {
    "ue-itps": {
      "command": "<PYTHON_3_11_OR_NEWER>",
      "args": [
        "-m", "mcp_server",
        "--project", "<PROJECT_DIR>/<PROJECT>.uproject"
      ],
      "cwd": "<UE_ITPS_REPO_DIR>"
    }
  }
}
```

需要改缓存位置、关闭磁盘缓存或允许多个目录时，在 `args` 中追加 `--cache-dir`、`--no-disk-cache` 或 `--allow-root`。Windows 路径在 JSON 中要把反斜杠写成 `\\`，或改用 `/`。同一份示例另存为 [docs/mcp_client_config.example.json](docs/mcp_client_config.example.json)。

## 评估

定位检测问题集、M5 工具覆盖检查和三条件 AI 对照实验见 [docs/evaluation/](docs/evaluation/)。

三条件对照实验在 UE 5.8 Lyra 上执行，只评位置，不评解释。37 道离线题的得分（满分 37）如下：

| 条件 | 离线题得分（满分 37） |
| --- | ---: |
| A：grep 加读文件 | 36.5 |
| B：只用 MCP | 37 |
| C：两者结合 | 37 |
| D：MCP，不提供 `ue_symbol` | 36 |

Editor 题 EA01–EA07 中，A 和 C 均为 7/7；B 和 D 因 Editor 不可用没有得分。各条件的离线定位得分都接近满分，差别很小。实验没有记录 Token 用量，因此这些结果不能说明哪种方式更快或更省。逐题得分和偏差记录见[实验结果](docs/evaluation/m5_three_condition_experiment/README.md)。

当前测试与评估基于 UE 5.8。

## 仓库结构

| 路径 | 内容 |
| --- | --- |
| `sourcetools/` | 静态工程与源码分析入口 |
| `edittools/` | Editor/离线证据与知识图谱入口 |
| `information_pool/` | 文件图谱扫描与存储 |
| `show/` | 本地图谱浏览器 |
| `schemas/`、`edittools/schemas/` | CLI 输出契约 |
| `docs/` | 架构、开发和测试说明 |
| `mcp_server/`、`compact/` | MCP 服务与紧凑输出 |
| `tests/` | Python 回归测试 |
| `parsers/tree-sitter-ue-cpp/` | 独立维护的语法子模块 |
| `LyraStarterGame/`、`ExternalProjects/` | 本地参考工程，默认不纳入仓库分发 |

## 测试与验证

从仓库根目录执行：

```bash
python -m tests --suite core
python -m tests --suite components
python -m tests --suite lyra -v
```

`lyra` 套件需要本地 Lyra 工程和可解析的 Engine 环境；没有这些前提时，测试会明确报告环境问题。完整的套件范围和验证边界见[测试与验证](docs/TESTING.md)。

## 设计边界

- 源码工具只解析明确选择的文件或配置范围，不执行预处理、编译、UHT 或跨文件语义绑定。
- 候选调用、委托和有限 UE API 契约用于导航和复核，不代表编译可见性、重载决议或运行时派发已经确定。
- Editor 结果是现场证据；离线扫描结果不能替代真实 Editor、PIE、网络模式或资产行为验证。
- 文件图谱当前是文件级存储，没有 Git 提交绑定、不可变历史快照或增量更新。
- `LyraStarterGame/` 和 `ExternalProjects/` 是本地参考工程，不属于 UE ITPS 工具实现。

更细的入口说明见[工具清单](docs/TOOLS.md)，架构边界见[架构说明](docs/ARCHITECTURE.md)，开发约定见[开发说明](docs/DEVELOPMENT.md)。

## 参与贡献

欢迎提交问题、改进建议和经过验证的修复。开始前请阅读[贡献指南](CONTRIBUTING.md)，并确认改动没有把生成目录、Epic/Lyra 内容或本地环境文件带入提交。

## 许可证与第三方声明

UE ITPS 自有源码和文档采用 [Apache License 2.0](LICENSE)。

仓库中使用的 Tree-sitter、ast-outline、gdep 以及其他依赖保留各自的上游许可，详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 和 [`LICENSES/`](LICENSES/)。这些声明不会把第三方代码重新授权为 UE ITPS 自有内容。

`LyraStarterGame/`、`ExternalProjects/` 和 Unreal Engine 相关内容是本地参考工程，继续受各自上游许可和分发条件约束；本仓库的 Apache-2.0 许可证不授予 Epic Games、Unreal Engine 或这些参考工程的额外权利。
