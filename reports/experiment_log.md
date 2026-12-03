# Experiment Log --- Agentic AI Engineering Lab

本文档是整个 Agentic AI Engineering Lab 的持续开发日志，用于记录 E1--E6
各阶段的开发进度、关键实现、实验验证、问题修复和阶段验收结果。

它不同于项目根目录的 `README.md`：根目录 README
用于快速介绍项目、技术路线和当前状态；本文件则按实验阶段持续记录项目是如何推进的，以及每个阶段实际完成和验证了什么。

> 记录原则： - 只记录实际实现或实际运行验证过的内容。 -
> 区分模块开发完成、单元测试通过和真实 API 端到端验证。 -
> 每次阶段验收后更新对应状态和结果。 -
> 新阶段开始后继续追加，不删除此前阶段的历史记录。 -
> 不将计划中的功能写成已经实现的功能。

------------------------------------------------------------------------

# Project Initialization --- 基础环境与项目结构

**状态：已完成**

-   建立 `agentic-ai-engineering-lab` 项目。
-   创建独立 Conda 环境 `agentic_lab`。
-   使用 Python 3.11.18。
-   建立 `common/`、`configs/`、`experiments/`、`reports/` 和 `tests/`
    等基础目录。
-   配置 DeepSeek API 的 OpenAI-compatible 接口。
-   建立 `.env` 和 `.env.example` 的配置管理方式。
-   建立 Git 版本管理流程。

------------------------------------------------------------------------

# E1 --- Tool Calling

**阶段状态：已完成**

## E1.1 LLM Client

-   实现可复用的 DeepSeek Client。
-   支持 OpenAI-compatible Chat Completions。
-   从环境变量加载 API 配置。
-   支持消息请求、工具调用相关响应处理和异常处理。

## E1.2 Tool Implementation

实现三个基础工具：

-   `calculate_sum`
-   `calculate_average`
-   `filter_records`

工具负责具体计算或数据筛选逻辑，不将确定性计算交给 LLM 猜测。

## E1.3 Tool Registry

-   实现工具注册和查找。
-   提供工具定义供 LLM 使用。
-   验证工具参数。
-   执行指定工具。
-   处理未知工具、非法 JSON、缺失参数和多余参数等情况。

## E1.4 Tool Calling Integration

-   将工具定义传递给 DeepSeek。
-   解析模型生成的工具调用。
-   调用本地 Tool Registry。
-   将工具执行结果回填到对话流程。

## E1.5 E1 Testing

此前记录的 E1 专项测试为 12 项通过。

在 2026-12-02 的完整项目回归测试中，E1
相关测试也全部通过。具体全量测试结果见本日志 E2 最终验收记录。

------------------------------------------------------------------------

# E2 --- Planning & Execution

**阶段状态：核心功能完成；2026-12-02 完整项目验收通过**

## E2.1 Task Schema

-   定义 `Task`、`TaskPlan` 和 `TaskStatus`。
-   使用 Pydantic 约束任务数据结构。
-   验证任务 ID 唯一性。
-   拒绝任务自依赖和重复依赖。
-   验证依赖任务是否存在。

## E2.2 Task Planner

-   从 Tool Registry 获取已注册工具定义。
-   将可用工具信息加入系统提示词。
-   调用 DeepSeek 生成结构化任务计划。
-   提取并解析 JSON 响应。
-   使用 Pydantic 验证 TaskPlan。
-   检查计划中的工具名称是否真实存在。
-   将规划与执行分离，Planner 不直接执行工具。

### 问题记录：Prompt 中 JSON 大括号与 f-string 冲突

**现象：** 构造系统提示词时出现 `ValueError: Invalid format specifier`。

**原因：** Python f-string 将提示词 JSON
示例中的大括号识别为格式化表达式。

**处理：** 改用普通多行字符串，并通过明确的字符串替换注入工具定义。

## E2.3 Dependency Manager

-   验证任务依赖关系。
-   检测循环依赖。
-   使用拓扑排序生成执行顺序。
-   识别互相独立的任务。
-   检查依赖关系在验证后是否发生变化。

注意：识别出独立任务不等于已经实现并发执行；当前 Execution Engine
仍按拓扑顺序顺序执行。

## E2.4 Result Resolver

-   采用结构化 `$ref` 和 `path` 表示跨任务结果引用。
-   递归解析字典和列表中的引用。
-   支持多个结果引用。
-   检查引用任务是否为当前任务的直接依赖。
-   检查来源任务是否存在可用结果。
-   检查字段路径和列表索引是否合法。

### 问题记录：结果引用路径错误

**现象：** 一次失败 Trace 中，后续任务引用路径为
`result.result`，导致结果解析失败。

**原因：** Execution Engine 将 Tool Registry 返回对象中的 `data`
字段保存为 `Task.result`。因此，Result Resolver
的路径起点已经是工具数据对象，不是整个 Task，也不是外层工具返回包装。

**正确的数据结构：**

``` json
{
  "operation": "sum",
  "result": 60.0,
  "count": 3
}
```

**正确引用：**

``` json
{
  "$ref": "task_001",
  "path": "result"
}
```

**处理：** 修正 Planner Prompt 中的数据结构说明，并通过 Planner 和
Result Resolver 测试验证正确路径。

## E2.5 Execution Engine

-   按照拓扑顺序执行任务。
-   复用 E1 Tool Registry。
-   调用 Result Resolver 解析任务参数。
-   更新任务执行状态。
-   保存实际执行结果和错误信息。
-   前置任务未成功时，将依赖任务标记为 `skipped`。
-   允许不依赖失败任务的独立任务继续执行。
-   汇总计划执行结果。
-   集成 Execution Trace。

## E2.6 Execution Trace

-   为每次计划执行生成 Trace ID。
-   记录 Plan ID、用户请求和执行顺序。
-   记录每个任务的工具名称和原始参数。
-   记录 Resolver 解析后的实际参数。
-   记录执行结果、错误、状态和时间戳。
-   统计完成、失败和跳过的任务数量。
-   记录任务及计划执行耗时。
-   支持导出 JSON Trace 到 `reports/traces/`。

## E2.7 真实 API 端到端实验

**状态：成功**

使用真实 DeepSeek API 执行两任务依赖工作流。

### 用户请求

``` text
First, calculate the sum of 10, 20, and 30.
Then, take the result of the first calculation, add 20 to it,
and calculate the average of these two values.
```

### 生成的任务计划

  Task ID    Tool                  Dependency
  ---------- --------------------- ------------
  task_001   `calculate_sum`       None
  task_002   `calculate_average`   task_001

### 实际执行结果

Task 001：

\[ 10 + 20 + 30 = 60.0 \]

Task 002：

\[ (60.0 + 20) / 2 = 40.0 \]

  指标                实际结果
  ----------------- ----------
  Total Tasks                2
  Completed Tasks            2
  Failed Tasks               0
  Skipped Tasks              0
  Pending Tasks              0
  Running Tasks              0
  Success               `true`

### 跨任务结果传递验证

Task 002 的解析后参数：

``` json
{
  "values": [
    60.0,
    20
  ]
}
```

说明第二个任务使用了第一个任务实际执行得到的
`60.0`，而不是预先填写的固定结果。

### Trace 验证

成功运行后，已在 `reports/traces/` 中生成新的成功
Trace。验收时通过按修改时间排序读取最新 JSON，并确认：

-   `summary.success` 为 `true`。
-   两个任务状态均为 `completed`。
-   `failed_tasks` 为 0。
-   第二个任务的 `resolved_arguments.values` 为 `[60.0, 20]`。

Trace 文件名以本地实际生成的文件为准，不在此处预设文件名。

## E2.8 完整自动化测试与最终验收

**验收日期：2026-12-02**

**状态：通过**

执行命令：

``` bash
python -m pytest tests/ -v
```

实际输出：

``` text
collected 78 items

78 passed in 1.98s
```

验收统计：

  指标                        结果
  ----------------- --------------
  Collected Tests               78
  Passed                        78
  Failed                         0
  Pass Rate                   100%
  Runtime             1.98 seconds

本次全量测试覆盖 E1 和 E2：

-   E1 Tool Registry。
-   E1 Tools。
-   E2 Dependency Manager。
-   E2 Execution Engine。
-   E2 Execution Trace。
-   E2 Planner。
-   E2 Result Resolver。
-   E2 Task Schema。

### E2 最终验收结论

E2 核心功能已完成，并通过 78 项完整项目自动化测试及真实 DeepSeek API
两任务端到端验证。

当前版本已验证任务规划、依赖管理、拓扑执行、跨任务结果传递、失败与跳过状态处理以及
Trace 记录。

当前仍采用顺序执行，尚未实现独立任务并发调度、自动重试、动态重新规划和完整持久化恢复。

------------------------------------------------------------------------

# E3 --- State & Memory

**阶段状态：E3.1–E3.6 已完成；E3.6 Scope Routing 定向修复已通过回归（2026-12-03）**

## E3.1 Schema 定向审查与修复（2026-12-03）

- 确认 Schema 模块位于 `experiments/e3_state_memory/schemas/`，包导出位于该目录的 `__init__.py`；根 `experiments/__init__.py` 未包含错误导出，无需修改。
- `MemoryScope` 支持 USER、PROJECT、CONVERSATION、TASK；未加入 Agent Scope。
- ContextSnapshot 校验 `estimated_tokens <= token_budget`，token 估算仍由外部 TokenCounter 负责。
- Conversation、Message、Memory、ContextMessage 和 ContextMetadata 的元数据值使用 Pydantic `JsonValue` 限定为 JSON 可序列化类型。
- `agentic_lab` 环境原有 OpenAI SDK 为 3.61.0，超出 requirements.txt 的 `<3.0` 约束；只调整该 SDK 后版本为 2.54.0，未升级其他依赖。
- 回归结果：E3 为 54 passed（0 failed、0 skipped）；E1/E2 为 78 passed（0 failed、0 skipped）；全量 tests 为 132 passed（0 failed、0 skipped）。
- 上述回归均使用 `agentic_lab` Conda 环境执行。SQLite 尚未实现或测试。

## E3.2 SQLite Storage & Conversation Manager（2026-12-03）

- 使用 Python `sqlite3` 标准库，数据库默认路径 `data/agentic_lab.db`，通过 `PRAGMA user_version` 执行版本 1 初始迁移。
- 建立 conversations、messages、memories、memory_sources、execution_links 五表；连接均启用外键，消息序号由事务内分配并受 `(conversation_id, sequence_no)` 唯一约束保护。
- 写事务采用 `BEGIN IMMEDIATE`，异常回滚；连接按操作创建并关闭。JSON 采用标准库序列化并拒绝 NaN/Infinity 及不可序列化对象。
- Conversation Manager 支持会话 CRUD/归档/软删除/物理删除、消息插入及有序/最近消息查询；物理删除级联消息、来源和执行关联，保留独立长期记忆本体。
- 测试全部使用临时 SQLite 文件。E3：66 passed；E1/E2：78 passed；全量：144 passed；各组失败与跳过均为 0。
- 已完成锁等待超时、事务回滚、重开持久化、序号独立性、重复键和外键约束测试。未运行真实数据库文件或 LLM API。

### E3.2 最终代码审查修复

- Execution Links 使用 `(message_id, conversation_id)` 复合外键；错误会话组合被拒绝，物理删除会话时执行关联级联删除。
- `Database(":memory:")` 明确报错，避免每操作独立连接造成的伪支持。
- ACTIVE 可读写、ARCHIVED 只读并可恢复、DELETED 普通接口隐藏且拒写；软删除保留历史数据。
- 增加 Migration 失败原子回滚测试，确认表与 `user_version` 均未部分更新；重复初始化和未来版本拒绝均覆盖。
- 最终回归：E3 70 passed（0 failed、0 skipped，1.02 秒）；E1/E2 78 passed（0 failed、0 skipped，2.18 秒）；全量 148 passed（0 failed、0 skipped，2.78 秒）。

### E3.2 后续最终修复与验收

- `update_conversation()` 在写入事务内使用 Conversation Pydantic Schema 校验 metadata；`metadata=None` 保留现有值。
- `update_conversation()`、`archive_conversation()` 的状态检查和更新处于同一事务，处理并发更新/删除竞争，避免已删除会话被意外恢复。
- 非法 metadata（list、string、number）验证失败后事务回滚；测试确认原 metadata 完全不变，并验证更新后 Repository 可重新读取。
- 最终修复验收结果：E3 **82 passed**；全项目 **160 passed**；failed **0**；skipped **0**。该结果记录 E3.2 阶段验收，不覆盖上方早期回归记录。

计划研究：

-   Conversation State。
-   Long-term Memory。
-   Persistent Memory Storage。
-   Memory Retrieval and Update。

开始开发后，持续在本节追加设计、实现、测试和实验结果。

------------------------------------------------------------------------

## E3.3 Working Memory & Context Engineering（2026-12-03）

- 新增可替换 TokenCounter 与确定性近似计数器；没有加入专用 tokenizer 依赖。所有估算均明确标记为启发式，不视为模型精确 token 数。
- 实现 Last-N、Token Budget、Summary + Recent 策略、ContextManager、ContextBuilder 和可注入摘要器。摘要保存于会话 metadata，不改写原始消息。
- 工具调用组以 assistant metadata 中的 `tool_calls[].id` 和 tool metadata 中的 `tool_call_id` 配对；不完整调用组及孤立 tool 消息不放入上下文。
- 固定标注数据集使用临时 SQLite，每种策略重复 200 次。最终复跑的实际均值/p95 延迟（毫秒）：Last-N 4.214/5.847，Token Budget 4.285/6.070，Summary + Recent 4.200/5.737。历史事实保留率分别为 0/3、3/3、2/3；三者均保留当前请求及完整工具调用组，预算违规均为 0/200。
- 最终详细回归：E3 101 passed（0 failed、0 skipped，3.18 秒）；全量 179 passed（0 failed、0 skipped，6.25 秒）。策略比较仅适用于本次小型合成样本，不外推为普遍质量结论。

## E3.4–E3.5 长期记忆与检索（2026-12-03）

- 新增长期记忆提取 Protocol、显式规则提取器、候选/正式记忆分离、Schema/来源验证、重复/相似/潜在冲突/独立分类、显式冲突解决、来源保留、更新历史与生命周期服务。
- 保持 Migration 001 不变，新增 Migration 002：FTS5 trigram 虚拟表与事务触发器；数据库版本 1 可升级至版本 2，BM25 检索按分数升序，Scope/Type/生命周期过滤在 SQL 中完成。
- 检索实验使用 10 条人工标注合成记忆、4 条 Ground Truth 查询，每条重复 50 次。详情和实际指标见 `reports/e3_memory_retrieval_report.md`。
- 记忆管理方法、错误分析与限制见 `reports/e3_memory_management_report.md`。评估为小型合成样本，不能推广为真实用户检索质量。
- 迁移验证包括 v1→v2 升级、重复初始化、失败回滚和索引回填；FTS 同步验证覆盖新增、更新、软/物理删除和事务回滚。真实 SQLite FTS5 能力已在本机 SQLite 3.54.1 验证。
- Final regression: E3 **129 passed** (4.63s), E1/E2 **78 passed** (2.43s), full suite **207 passed** (6.15s); failed **0**, skipped **0**.
- 检索评估实际输出：P@3 0.333、Recall@3 1.000、MRR 1.000、NDCG@3 1.000、Scope Leakage 0/6；延迟 p50/p95/mean 为 6.699/9.310/6.709 ms（200 次）。数据集是 10 条合成记忆和 4 条人工标注查询，不代表真实用户语料。

## E3.6 Agent Memory Integration（2026-12-03）

- Runtime 集成 E1 Tool Registry、E2 Planner/Execution Engine 与 E3 Conversation、Context 和 Long-term Memory；支持跨会话的授权记忆检索、工具执行、完整消息持久化及 Plan/Trace 关联。
- USER、PROJECT、TASK Scope 只检索配置中显式授权的 Scope ID；CONVERSATION Scope 由当前会话确定。E2 DAG 执行历史按实际 Trace 顺序保存 call/result，并在 metadata 保留任务 ID、依赖、解析参数、状态和结果。
- E3.6 定向审查涵盖 Planner/provider 失败分类、Scope 隔离、事务回滚、工具失败和回答生成失败。早期 E3.6 初验为 E3 147 passed、全量 225 passed；封板审查回归为 E3 155 passed、指定 E1/E2 78 passed、全量 233 passed。均为历史阶段结果，完整数据见 E3.6 实验报告。
- `evaluate_agent` 使用 30 次/条件的固定合成场景、临时 SQLite 和确定性 Planner/Answerer；Long-term Memory 条件在 30/30 次检索到目标记忆，scope leakage 为 0/30。结果只说明该合成路径，不代表真实用户质量或生产表现。

### E3.6 Memory Extraction 与 Scope Routing 定向修复（2026-12-03）

- Memory Candidate 新增必需的 `scope_hint`：USER、PROJECT、TASK 或 CONVERSATION。提取器按来源语义提出归属意图；归属不清楚时使用 CONVERSATION。助手消息仍须用户明确确认，来源 Message ID 必须来自输入消息。
- Runtime 仅在存在唯一匹配授权时路由至 USER/PROJECT/TASK；缺少授权或同类型 grant 有多个目标时降级到来源 Conversation。CONVERSATION 绑定来源会话。`USER_PREFERENCE`、`PROJECT_CONTEXT`、`TASK_CONTEXT` 要求分别匹配对应 Hint；FACT 和 DECISION 按 Hint 与来源语义路由。候选及模型不能覆盖实际 `scope_id`。
- 检索只使用显式授权的 Scope Type/ID 和当前 Conversation ID；未授权的用户、项目、任务 Scope 不参与读取。授权 ID 的真实性由调用方负责，本项目没有独立身份认证服务。
- 最终回归：E3 **170 passed**（13.73s）；指定 E1/E2 **78 passed**（2.61s）；全量 **248 passed**（10.16s）；failed **0**、skipped **0**。`compileall` 与 `git diff --check` 通过。全部自动化测试使用临时 SQLite/Mock，不调用真实 DeepSeek API。

# E4 --- Retrieval-Augmented Generation (RAG)

**阶段状态：待开发**

计划研究：

-   Document Ingestion。
-   Text Chunking。
-   Embedding。
-   Vector Search。
-   Retrieval。
-   Context Grounding。
-   RAG Evaluation。

------------------------------------------------------------------------

# E5 --- Workflow & Multi-Agent

**阶段状态：待开发**

计划研究：

-   Workflow Orchestration。
-   Multi-Agent Collaboration。
-   Agent Role Design。
-   Inter-Agent Communication。
-   Shared State。
-   Failure Handling。

------------------------------------------------------------------------

# E6 --- Agent Evaluation

**阶段状态：待开发**

计划研究：

-   Task Success Rate。
-   Planning Accuracy。
-   Tool Selection Accuracy。
-   Execution Reliability。
-   Latency and Token Cost。
-   Benchmark Design。
-   Error Analysis。

------------------------------------------------------------------------

# 项目级后续计划

1.  E3.1–E3.6 已完成；Git 提交和 Push 等待人工授权。
2.  后续按项目路线开展 E4 RAG 设计与实现。
3.  E5 Workflow & Multi-Agent、E6 Agent Evaluation 仍待开发。
4.  后续实验继续以实际代码、自动化测试和可复查数据作为验收依据。
