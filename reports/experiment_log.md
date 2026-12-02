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

**阶段状态：待开发**

计划研究：

-   Conversation State。
-   Short-term Memory。
-   Long-term Memory。
-   Context Window Management。
-   Persistent Memory Storage。
-   Memory Retrieval and Update。

开始开发后，持续在本节追加设计、实现、测试和实验结果。

------------------------------------------------------------------------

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

1.  在 E2 通过最终验收后，完成 Git 提交和远程推送。
2.  开始 E3 State & Memory。
3.  为 E3 建立独立模块、测试和实验报告。
4.  每完成一个实验阶段，更新本日志、项目根 README 和对应实验报告。
5.  以实际代码、自动化测试和可复查实验记录作为阶段完成依据。
