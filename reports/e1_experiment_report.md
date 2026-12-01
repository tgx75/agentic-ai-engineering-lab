
# E1 — Basic Tool Calling 实验报告

## 1. 实验目标

E1 是 Agentic AI Engineering Lab 的第一个核心实验，主要目标是实现一个能够调用外部 Python 工具的 LLM-powered Agent。

本实验使用 DeepSeek API 作为语言模型服务，使 Agent 能够理解用户的自然语言请求，判断需要执行的操作，选择相应的 Python 工具，并生成符合要求的输入参数。

系统通过 Tool Registry 管理工具，通过 Pydantic 完成参数验证，再由 Python 函数执行实际任务。

执行结果随后返回给 LLM，由模型生成最终回答。

本实验重点验证以下能力：

1. 自然语言任务理解。
2. Tool Selection。
3. Tool Argument Generation。
4. Schema Validation。
5. Python Function Execution。
6. Tool Result Feedback。
7. Execution Trace Recording。

## 2. 实验环境

| 项目 | 配置 |
|---|---|
| Operating System | Windows 11 |
| Programming Language | Python 3.11 |
| Environment | Conda |
| LLM Provider | DeepSeek API |
| API Integration | OpenAI Python SDK |
| Data Validation | Pydantic |
| Testing Framework | Pytest |
| Configuration | python-dotenv |
| Version Control | Git / GitHub |

## 3. 系统架构

本实验采用模块化设计，将模型调用、工具定义、参数验证和实际执行分离。

整体执行流程如下：

```text
User Request
     |
     v
DeepSeek LLM
     |
     v
Tool Selection
     |
     v
Tool Registry
     |
     v
Pydantic Validation
     |
     v
Python Tool Execution
     |
     v
Tool Result
     |
     v
DeepSeek LLM
     |
     v
Final Answer
```

### 3.1 LLM Client

通过 common/llm_client.py 封装 DeepSeek API 调用。

主要职责：

- API Key 管理。
- 模型初始化。
- Chat Completion 请求。
- Tool Calling 请求。
- API 错误处理。

### 3.2 Tool Registry

通过 registry.py 统一管理工具。

主要职责：

- 注册 Python 工具。
- 生成模型可识别的工具定义。
- 根据工具名称查找对应函数。
- 验证模型生成的参数。
- 执行对应的 Python 函数。

### 3.3 Schema Validation

使用 Pydantic 定义工具输入结构。

通过参数类型、必填字段和额外字段限制，降低模型生成非法输入的风险。

### 3.4 Python Execution

实际的数据计算由 Python 函数完成，而不是让 LLM 直接给出未经验证的计算结果。

### 3.5 Execution Trace

通过 trace.py 保存工具调用记录，便于检查工具名称、输入参数、执行状态和返回结果。

## 4. 已实现工具

本实验实现了三个基础工具。

### 4.1 calculate_sum

功能：计算数值列表的总和。

输入示例：

```json
{
  "values": [10, 20, 30]
}
```

预期输出：

```json
{
  "operation": "sum",
  "result": 60,
  "count": 3
}
```

### 4.2 calculate_average

功能：计算数值列表的算术平均值。

输入示例：

```json
{
  "values": [10, 20, 30, 40, 50]
}
```

预期输出：

```json
{
  "operation": "average",
  "result": 30,
  "count": 5
}
```

### 4.3 filter_records

功能：根据指定字段和值筛选结构化记录。

输入示例：

```json
{
  "records": [
    {"name": "A", "sales": 100},
    {"name": "B", "sales": 200},
    {"name": "C", "sales": 100}
  ],
  "field": "sales",
  "value": 100
}
```

预期筛选结果：

```json
{
  "operation": "filter",
  "matched_count": 2
}
```

实际返回记录为 A 和 C。

## 5. 单元测试设计与结果

使用 Pytest 对工具函数和 Tool Registry 进行测试。

共执行 12 项单元测试。

| 测试模块 | 测试内容 | 结果 |
|---|---|---|
| Tools | 数值求和 | PASS |
| Tools | 数值平均值 | PASS |
| Tools | 空列表处理 | PASS |
| Tools | 记录筛选 | PASS |
| Registry | 工具注册 | PASS |
| Registry | 平均值工具执行 | PASS |
| Registry | 无效参数拒绝 | PASS |
| Registry | 未知工具拒绝 | PASS |
| Registry | 非法 JSON 拒绝 | PASS |
| Registry | 多余参数拒绝 | PASS |
| Registry | 缺少参数拒绝 | PASS |
| Registry | 非数字输入拒绝 | PASS |

最终结果：

```text
12 passed in 0.35s
```

Unit Test Pass Rate：

\[
\frac{12}{12}\times100\%=100\%
\]

这说明本地工具和 Registry 的基础功能均通过了当前测试集。

## 6. End-to-End Evaluation

### 6.1 Evaluation Dataset

本实验设计了五个初始测试案例。

| ID | 测试类别 | 用户请求 | 预期工具 |
|---|---|---|---|
| TC01 | Sum | Calculate the sum of 10, 20, 30. | calculate_sum |
| TC02 | Average | Calculate the average of 10, 20, 30, 40, 50. | calculate_average |
| TC03 | Filter | Filter records where sales equal 100. | filter_records |
| TC04 | Sum Variant | What is the total of 5, 15, 25, and 55? | calculate_sum |
| TC05 | Average Variant | Find the mean of 4, 8, 12, and 16. | calculate_average |

### 6.2 实际测试结果

五个案例均通过 DeepSeek API 进行了真实执行。

| ID | 预期工具 | 实际工具 | 预期结果 | 实际结果 | 状态 |
|---|---|---|---:|---:|---|
| TC01 | calculate_sum | calculate_sum | 60 | 60 | PASS |
| TC02 | calculate_average | calculate_average | 30 | 30.0 | PASS |
| TC03 | filter_records | filter_records | 2 | 2 | PASS |
| TC04 | calculate_sum | calculate_sum | 100 | 100 | PASS |
| TC05 | calculate_average | calculate_average | 10 | 10 | PASS |

### 6.3 Tool Selection Accuracy

定义：

\[
Accuracy=\frac{\text{Correct Tool Selections}}{\text{Total Test Cases}}
\]

本次测试：

\[
Accuracy=\frac{5}{5}\times100\%=100\%
\]

### 6.4 Execution Success Rate

定义：

\[
SuccessRate=\frac{\text{Successful Executions}}{\text{Total Test Cases}}
\]

本次测试：

\[
SuccessRate=\frac{5}{5}\times100\%=100\%
\]

### 6.5 Result Accuracy

定义：

\[
ResultAccuracy=\frac{\text{Correct Results}}{\text{Total Test Cases}}
\]

本次测试：

\[
ResultAccuracy=\frac{5}{5}\times100\%=100\%
\]

需要注意，这些指标仅代表当前五个初始案例，不代表 Agent 在更广泛任务上的泛化能力。

## 7. Execution Trace Analysis

每个测试案例均保存了独立的 JSON 执行记录。

记录内容包括：

- Timestamp
- Tool Name
- Arguments
- Execution Status
- Tool Result

五个案例的执行记录分别为：

| 测试编号 | Trace 文件 |
|---|---|
| TC01 | TC01_sum.json |
| TC02 | TC02_average.json |
| TC03 | TC03_filter.json |
| TC04 | TC04_sum_variant.json |
| TC05 | TC05_average_variant.json |

本次三个原始案例及两个表达变体均完成了真实工具调用。

每个案例的终端执行摘要均显示：

```text
total_tool_calls: 1
successful_calls: 1
failed_calls: 0
```

Trace 文件存在性和 JSON 可解析性已完成检查。

## 8. 实验结果分析

本实验验证了 LLM 与外部 Python 工具之间的基本协作机制。

首先，DeepSeek 能够根据不同的自然语言请求选择相应工具。

其次，模型生成的参数可以通过 Pydantic Schema Validation，再交由 Python 函数执行。

第三，Python 工具执行结果可以通过 Tool Message 返回给 LLM，使模型根据实际执行结果生成最终回答。

TC04 和 TC05 进一步测试了不同自然语言表达方式下的工具选择。

在当前五个案例中，Agent 均选择了正确工具，并取得预期结果。

## 9. 当前局限性

虽然 E1 已经完成基础功能，但仍存在以下限制：

1. 当前只支持三个预定义工具。
2. 不具备复杂任务的自主拆解能力。
3. 不支持多步骤任务规划。
4. 尚未实现持久化记忆。
5. Evaluation Dataset 规模较小。
6. 尚未开展系统性的 API 成本与延迟 Benchmark。
7. 当前实验尚未验证复杂工具依赖和并行执行场景。

因此，当前结果应理解为基础 Tool Calling 能力验证，而不是完整的自主 Agent 系统。

## 10. 后续改进方向

后续实验将在 E1 的基础上逐步增加：

- E2：Planning & Execution
- E3：State & Memory
- E4：Retrieval-Augmented Generation
- E5：Workflow & Multi-Agent
- E6：Agent Evaluation

其中，E2 将重点研究如何将复杂自然语言任务拆分为多个子任务，并按照任务依赖关系执行。

## 11. 实验结论

E1 成功实现了一个基于 DeepSeek API 的基础 Tool Calling Agent。

系统完成了自然语言理解、工具选择、参数生成、Pydantic 验证、Python 函数执行、结果回传和最终回答生成的完整流程。

通过 12 项单元测试和 5 个真实 API 端到端案例，验证了当前实现的基础功能。

本实验建立的模块化 Tool Registry、Schema Validation 和 Execution Trace 机制，为后续更复杂的 Agent 系统开发提供了可复用的工程基础。
