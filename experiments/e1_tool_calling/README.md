
# E1 — Basic Tool Calling

**项目状态：已实现并通过初始测试**

## 1. 项目简介

E1 是 Project 08（Agentic AI Engineering Lab）的第一个实验。

本实验使用 DeepSeek API 构建一个基础的 LLM-powered Agent，使其能够理解用户的自然语言请求，自主选择合适的 Python 工具，生成工具调用参数，并通过 Python 函数完成实际操作。

系统不仅依赖 LLM 生成回答，还将工具执行结果重新传递给 LLM，最终生成基于实际执行结果的回答。

本实验主要验证 LLM Tool Calling 的基本工作机制，为后续的任务规划、记忆管理和多步骤 Agent Workflow 提供基础。

## 2. 核心功能

目前实现了以下功能：

- DeepSeek API 接入
- OpenAI-compatible Tool Calling
- 自然语言任务理解
- 工具自动选择
- 工具参数生成
- Pydantic Schema Validation
- Python Function Execution
- Centralized Tool Registry
- Tool Result Feedback
- Structured Error Handling
- Execution Trace Recording

## 3. 系统架构

系统执行流程：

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
Python Function Execution
     |
     v
Tool Result
     |
     v
DeepSeek LLM
     |
     v
Final Response
```

其中：

- LLM 负责理解任务、选择工具和生成参数。
- Tool Registry 负责管理工具及其调用。
- Pydantic 负责验证输入参数。
- Python 负责执行确定性的计算和数据处理。
- Execution Trace 负责记录工具执行过程。

## 4. 已实现的 Python Tools

| 工具名称 | 功能 | 输入 |
|---|---|---|
| calculate_sum | 计算数值总和 | values |
| calculate_average | 计算算术平均值 | values |
| filter_records | 根据字段和值筛选记录 | records, field, value |

### 4.1 Calculate Sum

计算数值列表的总和。

示例：

```python
calculate_sum([10, 20, 30])
```

结果：

```text
60
```

### 4.2 Calculate Average

计算数值列表的算术平均值。

示例：

```python
calculate_average([10, 20, 30, 40, 50])
```

结果：

```text
30
```

### 4.3 Filter Records

根据指定字段和值筛选结构化记录。

示例：

```python
records = [
    {"name": "A", "sales": 100},
    {"name": "B", "sales": 200},
    {"name": "C", "sales": 100}
]
```

筛选条件：

```text
sales = 100
```

返回记录：

```text
A
C
```

## 5. 技术栈

| 技术 | 用途 |
|---|---|
| Python 3.11 | 核心开发语言 |
| DeepSeek API | LLM 服务 |
| OpenAI Python SDK | API 调用 |
| Pydantic | 参数结构与数据验证 |
| Pytest | 自动化测试 |
| python-dotenv | 环境变量管理 |
| JSON | 工具定义及执行记录 |
| Git / GitHub | 版本控制 |

## 6. 项目目录

```text
e1_tool_calling/
│
├── __init__.py
├── README.md
├── schemas.py
├── tools.py
├── registry.py
├── main.py
├── trace.py
├── test_connection.py
└── evaluation_cases.json
```

## 7. 运行方式

在项目根目录执行。

### 7.1 测试 DeepSeek API

```bash
python -m experiments.e1_tool_calling.test_connection
```

### 7.2 运行求和任务

```bash
python -m experiments.e1_tool_calling.main --question "Calculate the sum of 10, 20, 30."
```

### 7.3 运行平均值任务

```bash
python -m experiments.e1_tool_calling.main --question "Calculate the average of 10, 20, 30, 40, 50."
```

### 7.4 运行数据筛选任务

```bash
python -m experiments.e1_tool_calling.main --question "Filter the records and return those with sales equal to 100. Records: A has sales 100, B has sales 200, C has sales 100."
```

## 8. 测试结果

### 8.1 Unit Testing

使用 Pytest 执行了 12 项单元测试。

```text
12 passed
0 failed
```

测试内容包括：

- 数值求和
- 数值平均值
- 空列表处理
- 数据记录筛选
- 工具注册
- 工具执行
- 非法 JSON
- 多余参数
- 缺失参数
- 非数字输入
- 未知工具处理

### 8.2 End-to-End Evaluation

使用 DeepSeek API 实际执行了 5 个初始测试案例。

| ID | 测试任务 | 预期工具 | 实际结果 |
|---|---|---|---|
| TC01 | 基础求和 | calculate_sum | 60 |
| TC02 | 基础平均值 | calculate_average | 30 |
| TC03 | 结构化数据筛选 | filter_records | 2 records |
| TC04 | 不同表达方式的求和 | calculate_sum | 100 |
| TC05 | 不同表达方式的平均值 | calculate_average | 10 |

本次测试结果：

- Tool Selection Accuracy: 5/5
- Execution Success Rate: 5/5
- Result Accuracy: 5/5

以上结果仅代表当前五个初始测试案例。

### 8.3 Execution Trace

系统会将工具调用信息保存为 JSON，包括：

- 工具名称
- 输入参数
- 执行状态
- 执行结果
- 时间戳

五个独立案例的执行记录保存在：

```text
reports/traces/
```

具体测试方法和结果见：

```text
reports/e1_experiment_report.md
```

## 9. 当前局限性

本实验目前仍然是一个基础 Tool Calling Agent，存在以下限制：

1. 仅支持三个预定义工具。
2. 尚不支持自主拆解复杂任务。
3. 尚未实现多步骤任务规划。
4. 尚未实现持久化记忆。
5. Evaluation Dataset 规模较小。
6. 尚未进行系统性的 API 成本和延迟 Benchmark。

## 10. 后续扩展方向

后续实验将逐步增加：

- E2：Planning & Execution
- E3：State & Memory
- E4：Retrieval-Augmented Generation
- E5：Workflow & Multi-Agent
- E6：Agent Evaluation

## 11. 总结

E1 成功实现了一个基于 DeepSeek API 的基础 Tool Calling Agent。

系统能够根据自然语言请求选择合适的 Python 工具，完成参数验证、工具执行、结果回传和最终回答生成。

本实验建立的 Tool Registry、Schema Validation 和 Execution Trace 模块，将作为后续 Agent 系统开发的基础组件。
