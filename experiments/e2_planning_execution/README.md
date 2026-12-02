# E2 --- Planning & Execution

## 1. 实验目标

E2 在 E1 Tool Calling 的基础上，引入任务规划与执行机制，使 Agent
不再只处理单次工具调用，而是能够将一个自然语言请求拆解为多个结构化任务，并按照任务之间的依赖关系执行。

本阶段重点验证以下能力：

-   将自然语言请求转换为结构化任务计划。
-   使用 Pydantic 验证任务与计划的数据结构。
-   检查任务依赖关系并生成合法执行顺序。
-   在任务参数中引用前序任务的实际执行结果。
-   根据任务状态控制执行流程。
-   在任务失败时阻止依赖任务继续执行，同时允许独立任务继续执行。
-   记录任务执行过程并导出 JSON Trace。

## 2. 系统架构

E2 的核心执行流程如下：

``` text
User Request
    |
    v
Task Planner (DeepSeek)
    |
    v
TaskPlan Validation
    |
    v
Dependency Manager
    |
    v
Topological Execution Order
    |
    v
Execution Engine
    |
    +------> Result Resolver
    |             |
    |             v
    |       Resolved Arguments
    |             |
    v             v
Tool Registry (E1)
    |
    v
Task Results and Status
    |
    v
Execution Trace
    |
    v
JSON Export
```

模块职责：

  模块                      主要职责
  ------------------------- -----------------------------------------------
  `task_schema.py`          定义 Task、TaskPlan 和 TaskStatus
  `planner.py`              调用 LLM 生成任务计划并验证工具名称
  `dependency_manager.py`   验证依赖关系、检测循环依赖、生成拓扑顺序
  `result_resolver.py`      解析任务参数中的结构化结果引用
  `execution_engine.py`     按依赖顺序执行任务并管理状态
  `execution_trace.py`      记录执行参数、结果、状态、时间和统计信息
  `main.py`                 串联初始化、规划、执行、结果展示和 Trace 保存

E2 复用 E1 的 `ToolRegistry`，而不是重新实现工具注册和执行机制。

## 3. 目录结构

``` text
experiments/
└── e2_planning_execution/
    ├── __init__.py
    ├── task_schema.py
    ├── planner.py
    ├── dependency_manager.py
    ├── result_resolver.py
    ├── execution_engine.py
    ├── execution_trace.py
    ├── main.py
    ├── test_planner_live.py
    └── README.md

tests/
├── test_e2_task_schema.py
├── test_e2_planner.py
├── test_e2_dependency_manager.py
├── test_e2_result_resolver.py
├── test_e2_execution_engine.py
└── test_e2_execution_trace.py

reports/
├── e2_planning_execution_report.md
├── experiment_log.md
├── lessons_learned.md
└── traces/
    └── <trace_id>.json
```

以上为 E2 相关文件的预期组织方式。以当前 Git
工作区中的实际文件为准；如果某个测试文件尚未创建，不应仅为了匹配目录树而虚构文件。

## 4. 核心设计

### 4.1 Structured Task Schema

每个任务由 `Task` 表示，主要字段包括：

-   `task_id`：任务唯一标识。
-   `description`：任务描述。
-   `tool_name`：需要调用的工具名称。
-   `arguments`：工具输入参数。
-   `dependencies`：前置任务 ID 列表。
-   `status`：任务状态。
-   `result`：任务执行结果。
-   `error`：失败或跳过时的错误信息。

任务状态包括：

  状态          含义
  ------------- ------------------------
  `pending`     等待执行
  `running`     正在执行
  `completed`   执行成功
  `failed`      执行失败
  `skipped`     因前置任务未成功而跳过

Pydantic 用于约束字段类型、必填项和额外字段，并通过模型验证器检查任务 ID
与依赖关系。

### 4.2 LLM-based Task Planning

`TaskPlanner` 从 Tool Registry
获取当前可用工具定义，并将工具名称、描述和参数 Schema 提供给 DeepSeek。

Planner 负责：

1.  接收自然语言请求。
2.  获取可用工具定义。
3.  构造系统提示词。
4.  请求 LLM 生成 JSON 任务计划。
5.  解析模型响应。
6.  使用 `TaskPlan` 验证计划结构。
7.  检查任务引用的工具是否已注册。

Planner 只负责制定和验证计划，不执行工具。

### 4.3 Dependency Management and Topological Sorting

任务通过 `dependencies` 表示先后关系。Dependency Manager
检查依赖任务是否存在、是否存在循环依赖，并生成满足依赖约束的拓扑执行顺序。

例如：

``` text
Task 001 ─────> Task 002
```

表示 Task 002 必须等待 Task 001 完成。

当前执行引擎按拓扑顺序顺序执行任务。虽然系统能够识别相互独立的任务，但当前版本尚未实现并发执行。

### 4.4 Structured Cross-task Result Reference

后续任务可以通过结构化引用使用前序任务的结果：

``` json
{
  "$ref": "task_001",
  "path": "result"
}
```

`$ref` 指定来源任务，`path` 指向该任务 `Task.result` 中的字段。

当前 Execution Engine 将 Tool Registry 返回对象中的 `data` 字段保存为
`Task.result`。因此，对于以下任务结果：

``` json
{
  "operation": "sum",
  "result": 60.0,
  "count": 3
}
```

应使用：

``` json
{
  "$ref": "task_001",
  "path": "result"
}
```

这里的 `result` 是工具数据对象中的字段。不能误写成
`result.result`，因为路径解析的起点已经是 `Task.result`。

Result Resolver 递归处理字典和列表，并检查：

-   引用结构是否只包含 `$ref` 和 `path`。
-   来源任务是否属于当前任务声明的直接依赖。
-   来源任务是否存在可用的完成结果。
-   指定字段或列表索引是否有效。

### 4.5 Execution Engine and Failure Handling

Execution Engine：

1.  验证 TaskPlan。
2.  获取拓扑执行顺序。
3.  检查任务是否处于 `pending` 状态。
4.  检查前置任务是否全部完成。
5.  解析跨任务结果引用。
6.  调用 E1 Tool Registry。
7.  更新任务状态、结果和错误信息。
8.  汇总整个计划的执行情况。

如果任务失败，其依赖任务会被标记为
`skipped`。不依赖失败任务的独立任务仍有机会继续执行。

### 4.6 Execution Trace

Execution Trace
与普通运行日志分开，用于结构化记录一次任务计划的执行过程。

Trace 包含：

-   Trace ID 和 Plan ID。
-   原始用户请求。
-   计划执行顺序。
-   每个任务的工具名称。
-   原始参数和解析后的参数。
-   执行结果或错误信息。
-   任务开始时间、结束时间和耗时。
-   整体执行统计。

Trace 可以导出为 JSON，默认由主程序保存到 `reports/traces/`。

## 5. 环境与运行

在项目根目录运行，并确保已经配置 `.env` 中的 DeepSeek API 凭证。

### 5.1 运行自动化测试

``` bash
python -m pytest tests/ -v
```

### 5.2 运行端到端示例

``` bash
python -m experiments.e2_planning_execution.main --question "First, calculate the sum of 10, 20, and 30. Then, take the result of the first calculation, add 20 to it, and calculate the average of these two values."
```

真实 API 测试会产生 API 调用费用，并依赖网络、API 凭证和服务可用性。

### 5.3 检查 Trace

``` powershell
Get-ChildItem reports/traces/*.json |
    Sort-Object LastWriteTime -Descending |
    Select-Object -First 5 Name, LastWriteTime
```

读取最新 Trace：

``` powershell
$latest = Get-ChildItem reports/traces/*.json |
    Sort-Object LastWriteTime -Descending |
    Select-Object -First 1

$trace = Get-Content $latest.FullName -Raw -Encoding UTF8 |
    ConvertFrom-Json

$trace.summary
```

检查第二个任务实际收到的参数：

``` powershell
$trace.tasks[1].resolved_arguments |
    ConvertTo-Json -Depth 10
```

在本次两任务实验中，预期解析结果为：

``` json
{
  "values": [
    60.0,
    20
  ]
}
```

## 6. 自动化测试范围

  ------------------------------------------------------------------------------------
  测试模块                            主要验证内容
  ----------------------------------- ------------------------------------------------
  Task Schema                         任务字段、状态、自依赖、重复依赖和计划合法性

  Planner                             JSON 解析、工具校验、计划结构和异常响应

  Dependency Manager                  依赖验证、拓扑顺序、循环依赖和独立任务识别

  Result Resolver                     单个及嵌套引用、多个引用、非法依赖和无效路径

  Execution Engine                    单任务、多任务、依赖执行、失败阻断、结果传递和
                                      Trace 集成

  Execution Trace                     状态记录、重复任务检查、耗时、汇总和 JSON 导出
  ------------------------------------------------------------------------------------

**最终测试数量和通过率应以最后一次完整执行 `python -m pytest tests/ -v`
的结果为准。** 不要将某个测试模块的局部通过数量写成整个项目的测试数量。

## 7. 已完成的端到端实验

### 7.1 用户请求

``` text
First, calculate the sum of 10, 20, and 30.
Then, take the result of the first calculation, add 20 to it,
and calculate the average of these two values.
```

### 7.2 生成的任务计划

  Task       Tool                  Dependency
  ---------- --------------------- ------------
  Task 001   `calculate_sum`       None
  Task 002   `calculate_average`   Task 001

### 7.3 执行结果

Task 001：

\[ 10 + 20 + 30 = 60 \]

Task 002：

\[ (60 + 20) / 2 = 40 \]

  指标                实际结果
  ----------------- ----------
  Total Tasks                2
  Completed Tasks            2
  Failed Tasks               0
  Skipped Tasks              0
  Pending Tasks              0
  Running Tasks              0
  Overall Success       `true`

### 7.4 Trace 记录

已成功生成的实验 Trace：

``` text
reports/traces/trace_a63a57dc896f.json
```

该文件记录了两个任务的执行状态、原始参数、解析参数、计算结果和整体统计。

本次实验验证了系统能够将前序任务的实际计算结果传递给后续依赖任务，而不是提前填写或猜测结果。

## 8. 当前限制与后续改进

当前版本已完成核心规划与执行流程，但仍存在以下限制：

1.  **顺序执行：** 当前按拓扑顺序执行，尚未实现独立任务并发调度。
2.  **工具覆盖有限：**
    当前主要使用三个基础工具，复杂业务任务的覆盖能力有限。
3.  **LLM 计划可靠性：**
    结构验证和工具检查不能完全保证计划在语义上正确。
4.  **失败恢复：**
    已实现失败标记和依赖阻断，但尚未形成完整的自动重试与恢复机制。
5.  **持久化恢复：** 已支持 JSON Trace
    导出，但尚未实现从持久化状态恢复未完成任务的完整机制。

后续可以研究并发调度、重试策略、动态重新规划、持久化状态管理和更系统的
Agent 评估。

## 9. 实验结论

E2 在 E1 Tool Calling
的基础上，建立了从自然语言任务规划到多步骤工具执行的基本闭环。

通过 Task Schema、Task Planner、Dependency Manager、Result
Resolver、Execution Engine 和 Execution Trace
的协作，系统能够生成结构化计划、管理任务依赖、传递真实执行结果，并保留可检查的执行记录。

本阶段的真实 API
两任务实验已成功完成。该结果证明了核心集成流程在本实验场景下可正常运行，但不能据此推断系统已具备处理任意复杂工作流的能力。
