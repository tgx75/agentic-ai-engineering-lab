# E2 实验报告：Planning & Execution

## 摘要

本实验在 E1 Tool Calling 的基础上，设计并实现一个多步骤 Agent
任务规划与执行框架。系统使用 DeepSeek
将自然语言请求转换为结构化任务计划，并通过任务依赖管理、拓扑排序、跨任务结果解析和执行状态管理完成多步骤工具调用。

实验实现了 Task Schema、Task Planner、Dependency Manager、Result
Resolver、Execution Engine 和 Execution Trace 等模块，并复用 E1 的 Tool
Registry。

真实 API
端到端实验使用两个存在先后依赖关系的数值计算任务。第一个任务计算
10、20、30 的总和，第二个任务引用第一个任务的实际结果并计算其与 20
的平均值。两项任务均成功完成，最终结果分别为 60.0 和
40.0，未出现失败或跳过任务。

该实验验证了当前系统在指定两任务场景下的规划、依赖执行、结果传递和 Trace
导出能力。

------------------------------------------------------------------------

## 1. 实验背景与目标

### 1.1 实验背景

E1 实现了基于 LLM 的 Tool Calling，使 Agent
能够根据用户请求选择并调用已注册的 Python 工具。

但是，单次工具调用不足以覆盖需要多个步骤、具有先后依赖关系的任务。例如，用户可能要求系统先执行一次计算，再将计算结果作为下一步任务的输入。

为处理这类请求，Agent
需要具备任务拆解、依赖关系管理、结果传递和执行状态控制能力。

E2 因此将重点从单次工具调用扩展到多步骤任务规划与执行。

### 1.2 实验目标

本实验目标包括：

1.  将自然语言请求转换为结构化 TaskPlan。
2.  验证任务数据结构和工具调用参数。
3.  识别任务之间的依赖关系。
4.  使用拓扑排序生成合法执行顺序。
5.  支持后续任务引用前序任务的真实执行结果。
6.  管理任务执行状态及失败情况。
7.  记录完整执行过程并导出 JSON Trace。

------------------------------------------------------------------------

## 2. 系统设计与方法

### 2.1 总体架构

E2 的执行流程为：

``` text
Natural Language Request
          |
          v
      Task Planner
          |
          v
     TaskPlan Validation
          |
          v
   Dependency Manager
          |
          v
   Topological Sorting
          |
          v
    Execution Engine
          |
          +------> Result Resolver
          |                |
          v                v
       Tool Registry < Resolved Arguments
          |
          v
     Task Execution
          |
          v
    Execution Trace
          |
          v
       JSON Export
```

### 2.2 Task Schema

使用 Pydantic 定义任务数据结构。

Task 包含：

  字段             说明
  ---------------- --------------
  `task_id`        任务唯一 ID
  `description`    任务描述
  `tool_name`      调用工具名称
  `arguments`      工具参数
  `dependencies`   前置任务 ID
  `status`         执行状态
  `result`         实际执行结果
  `error`          错误信息

任务状态包括 `pending`、`running`、`completed`、`failed` 和 `skipped`。

TaskPlan 负责保存用户请求及任务列表，并检查任务 ID
唯一性和依赖任务是否存在。

### 2.3 Task Planner

Task Planner 从 Tool Registry
获取已注册工具的定义，并将工具名称、描述和参数 Schema 提供给 DeepSeek。

模型返回 JSON 计划后，Planner 依次执行：

1.  JSON 内容提取。
2.  JSON 格式解析。
3.  Pydantic TaskPlan 验证。
4.  工具名称检查。

Planner 不直接执行工具，从而将规划职责与执行职责分离。

### 2.4 Dependency Manager

任务之间通过 `dependencies` 表示依赖关系。

Dependency Manager 负责：

-   验证依赖任务是否存在。
-   检查非法依赖关系。
-   检测循环依赖。
-   生成拓扑执行顺序。
-   识别独立任务。

当前 Execution Engine 按拓扑顺序顺序执行，尚未实现并行调度。

### 2.5 Result Resolver

当后续任务需要使用前序任务结果时，Planner 生成结构化引用：

``` json
{
  "$ref": "task_001",
  "path": "result"
}
```

Result Resolver 递归检查参数中的字典和列表，并根据来源任务 ID
和字段路径提取结果。

当前执行引擎将 Tool Registry 返回值中的 `data` 字段保存为
`Task.result`。因此，`path` 相对于 `Task.result`
的内容解析，而不是相对于整个 Task 对象解析。

例如：

``` json
{
  "operation": "sum",
  "result": 60.0,
  "count": 3
}
```

引用其中的计算结果时，路径应为 `result`，而不是 `result.result`。

此外，Resolver
检查来源任务是否属于当前任务声明的直接依赖，并拒绝不存在、未完成或路径无效的引用。

### 2.6 Execution Engine

Execution Engine 负责：

1.  验证 TaskPlan。
2.  获取拓扑执行顺序。
3.  检查任务状态。
4.  检查前置任务是否全部成功。
5.  调用 Result Resolver。
6.  调用 E1 Tool Registry。
7.  保存任务结果并更新状态。
8.  汇总执行结果。

如果某个任务失败，其依赖任务会被跳过；不依赖失败任务的任务仍可继续执行。

### 2.7 Execution Trace

Execution Trace 记录计划和任务的结构化执行信息，包括：

-   Trace ID 和 Plan ID。
-   用户请求。
-   执行顺序。
-   原始参数和解析后的参数。
-   任务结果与错误。
-   任务时间戳和耗时。
-   执行统计。

Trace 支持导出为 JSON 文件，用于调试、检查和后续实验分析。

------------------------------------------------------------------------

## 3. 实验环境

  项目                配置
  ------------------- ------------------------------
  Operating System    Windows 11
  Python              3.11.18
  Environment         Conda: `agentic_lab`
  LLM Provider        DeepSeek
  SDK                 OpenAI-compatible Python SDK
  Data Validation     Pydantic
  Testing Framework   pytest

实际运行依赖有效的 DeepSeek API Key、网络连接和项目依赖包。

------------------------------------------------------------------------

## 4. 实验设计

### 4.1 实验场景

使用一个具有明确先后依赖关系的两任务数值计算请求。

用户输入：

``` text
First, calculate the sum of 10, 20, and 30.
Then, take the result of the first calculation, add 20 to it,
and calculate the average of these two values.
```

预期任务：

-   Task 001：计算 10、20、30 的总和。
-   Task 002：使用 Task 001 的实际结果和 20 计算平均值。

### 4.2 预期计算结果

第一个任务：

\[ 10 + 20 + 30 = 60 \]

第二个任务：

\[ `\frac{60 + 20}{2}`{=tex} = 40 \]

### 4.3 任务依赖关系

``` text
Task 001: calculate_sum
          |
          v
Task 002: calculate_average
```

Task 002 必须等待 Task 001 成功完成后才能执行。

### 4.4 结果引用机制

Task 002 的原始参数包含：

``` json
{
  "values": [
    {
      "$ref": "task_001",
      "path": "result"
    },
    20
  ]
}
```

执行时，Resolver 从 Task 001 的结果中提取 `result`
字段，将引用解析为实际数值 60.0。

------------------------------------------------------------------------

## 5. 自动化测试

### 5.1 测试策略

使用 pytest 对 E2 的独立模块和集成行为进行测试。

主要覆盖：

  模块                 测试内容
  -------------------- -----------------------------------------
  Task Schema          字段验证、状态和依赖约束
  Planner              JSON 解析、计划验证、工具检查和异常处理
  Dependency Manager   依赖合法性、拓扑排序和循环检测
  Result Resolver      结构化引用、嵌套引用、路径和依赖检查
  Execution Engine     单任务、多任务、失败处理和结果传递
  Execution Trace      状态记录、统计、耗时和 JSON 导出

单元测试通过 Mock 响应控制 LLM 输入，以降低测试对网络和实时 API
的依赖。真实 API 实验则单独验证实际集成流程。

### 5.2 测试执行命令

``` bash
python -m pytest tests/ -v
```

### 5.3 最终测试结果

在完成 E1 和 E2 全部模块的开发后，
执行完整自动化回归测试：

```text
python -m pytest tests/ -v
```
最终测试结果：
Metric	Result
Total Tests	78
Passed	78
Failed	0
Skipped	0
Pass Rate	100%

所有自动化测试均通过。

测试覆盖 E1 Tool Calling 和 E2 Planning & Execution，
包括任务结构验证、任务规划、依赖管理、结果解析、
执行状态管理和 Execution Trace。

此外，通过真实 DeepSeek API 完成端到端实验，
验证了任务规划、跨任务结果传递和工具执行能力。
------------------------------------------------------------------------

## 6. 端到端实验结果

### 6.1 Task Planning

真实 DeepSeek API 成功生成两个任务。

  Task ID    Tool                  Dependency
  ---------- --------------------- ------------
  task_001   `calculate_sum`       None
  task_002   `calculate_average`   task_001

Planner 正确生成了结构化
`$ref`，而不是将任务结果写成预先猜测的固定数值。

### 6.2 Task Execution

  Task       Tool                实际输入       实际输出 状态
  ---------- ------------------- ------------ ---------- -----------
  task_001   calculate_sum       10, 20, 30         60.0 COMPLETED
  task_002   calculate_average   60.0, 20           40.0 COMPLETED

### 6.3 Execution Summary

本次真实 API 运行的统计结果：

  指标                实际结果
  ----------------- ----------
  Total Tasks                2
  Completed Tasks            2
  Failed Tasks               0
  Skipped Tasks              0
  Pending Tasks              0
  Running Tasks              0
  Success                 True

### 6.4 Result Propagation Verification

Task 001 的结果为：

``` json
{
  "operation": "sum",
  "result": 60.0,
  "count": 3
}
```

Task 002 的解析后参数为：

``` json
{
  "values": [
    60.0,
    20
  ]
}
```

这说明 Task 002 使用的是 Task 001 实际执行得到的 60.0。

### 6.5 Execution Trace

本次成功实验的 Trace 文件：

``` text
reports/traces/trace_a63a57dc896f.json
```

Trace
包含任务执行顺序、原始参数、解析参数、任务结果、状态、时间戳及整体统计。

该记录为本次成功端到端实验提供了可检查的结构化证据。

------------------------------------------------------------------------

## 7. 问题分析与工程改进

### 7.1 Python f-string 与 JSON 大括号冲突

在构造 Planner 系统提示词时，JSON 示例中的大括号被 Python f-string
当作表达式处理，导致运行时 `ValueError`。

改进方式：将提示词改为普通多行字符串，通过明确的字符串替换注入工具定义，避免
JSON 示例与 Python 格式化语法冲突。

### 7.2 结果引用路径错误

一次失败 Trace 显示，Planner 生成了：

``` json
{
  "$ref": "task_001",
  "path": "result.result"
}
```

但 Execution Engine 保存的是 Tool Registry 返回的 `data`
字段，路径解析的起点已经是该数据对象。

因此，正确路径是：

``` json
{
  "$ref": "task_001",
  "path": "result"
}
```

改进方式：明确 Task.result 的数据契约，并在 Planner Prompt、Result
Resolver 和测试中保持一致。

### 7.3 Trace 与运行日志的区别

普通日志主要用于记录程序运行事件，而 Execution Trace
保存结构化任务信息、解析参数、结果、状态和耗时。

两者承担不同职责，不应相互替代。

------------------------------------------------------------------------

## 8. 结果讨论

本实验在指定的两任务场景下验证了多步骤 Agent 的核心执行闭环。

首先，Planner
能够将自然语言请求转换为两个结构化任务，并识别出第二个任务对第一个任务的依赖关系。

其次，Dependency Manager 生成了符合依赖约束的执行顺序。Execution Engine
在执行第二个任务前，使用 Result Resolver 获取第一个任务的真实结果。

最后，两个任务均成功执行，系统生成了完整 JSON Trace。

需要注意，本次实验只有两个数值计算任务，任务规模较小，工具能力也比较有限。因此，实验结果只能支持当前场景下的功能可行性，不能证明系统对复杂工作流具有普遍可靠性。

------------------------------------------------------------------------

## 9. 当前限制与未来工作

### 9.1 当前限制

1.  当前执行方式为顺序执行，尚未实现并发调度。
2.  当前工具集合较小，复杂任务覆盖能力有限。
3.  LLM 生成的计划仍可能存在语义或参数层面的错误。
4.  已实现失败处理和依赖阻断，但尚未实现完整的自动重试与恢复机制。
5.  已支持 Trace JSON 导出，但尚未实现完整的任务状态持久化恢复。

### 9.2 后续方向

-   E3：State & Memory。
-   E4：Retrieval-Augmented Generation。
-   E5：Workflow & Multi-Agent。
-   E6：Agent Evaluation。

后续将进一步研究上下文管理、持久化记忆、知识检索、多 Agent
协作和系统化评估。

------------------------------------------------------------------------

## 10. 结论

E2 完成了从单次 Tool Calling 向多步骤任务规划与执行的扩展。

系统实现了结构化任务定义、LLM
任务规划、依赖管理、拓扑排序、跨任务结果解析、状态管理和执行 Trace
导出。

真实 DeepSeek API 实验中，两个具有依赖关系的计算任务均成功执行，得到
60.0 和 40.0 的正确计算结果，整体执行状态为成功。

因此，本实验验证了 E2 核心模块在指定场景下的集成可行性，并为后续 State &
Memory、RAG 和 Multi-Agent 实验提供了基础。
