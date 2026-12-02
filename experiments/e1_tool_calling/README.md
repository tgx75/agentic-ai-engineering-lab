# E1 — Tool Calling

## 1. 实验简介

本实验实现一个基于 DeepSeek API 的 LLM Tool Calling 系统。

核心目标是让大语言模型能够根据用户的自然语言请求，自动识别需要使用的工具，生成对应的调用参数，并通过 Python 执行实际计算，最后将工具执行结果返回给 LLM，由模型生成最终回答。

与直接让 LLM 生成答案不同，本实验将语言理解与实际计算分离：

- LLM 负责理解用户意图和选择工具。
- Python 工具负责执行确定性计算。
- Tool Registry 负责工具管理、参数验证和调用分发。
- LLM 根据工具执行结果生成最终回答。

## 2. 实验目标

本实验主要完成以下功能：

1. 接入 DeepSeek Chat Completions API。
2. 建立可复用的 LLM Client。
3. 实现 Python Function Tools。
4. 建立 Tool Registry。
5. 使用 Pydantic 验证工具调用参数。
6. 实现完整的 Tool Calling 循环。
7. 处理非法参数和工具调用异常。
8. 记录工具执行过程。
9. 建立实验测试案例并验证实际运行结果。

## 3. 系统架构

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
Argument Validation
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

整个流程采用 Tool Calling Loop。

当模型决定调用工具时，程序负责执行工具，并将结果回填到对话上下文中，再次请求 LLM。

如果模型不需要调用工具，则直接生成最终回答。

## 4. 项目文件结构

```text
e1_tool_calling/
│
├── __init__.py
├── tools.py
├── schemas.py
├── registry.py
├── main.py
├── trace.py
├── test_connection.py
├── evaluation_cases.json
└── README.md
```

### 模块说明

| 文件 | 主要职责 |
|---|---|
| tools.py | 定义实际执行的 Python 工具 |
| schemas.py | 定义工具参数的数据结构 |
| registry.py | 注册、管理、验证和执行工具 |
| main.py | 实现完整 Tool Calling 主流程 |
| trace.py | 记录工具调用及执行过程 |
| test_connection.py | 测试 DeepSeek API 连接 |
| evaluation_cases.json | 定义实验测试案例 |
| README.md | 实验说明和运行指南 |

## 5. 核心技术实现

### 5.1 DeepSeek LLM Client

通过 OpenAI-compatible SDK 接入 DeepSeek API。

主要实现：

- API Key 环境变量读取。
- Base URL 和模型配置。
- Chat Completions 请求。
- Tool Calling 参数传递。
- API 错误处理。
- 请求超时与重试配置。

统一通过 `common/llm_client.py` 调用，避免在每个实验中重复编写 API 请求代码。

### 5.2 Python Function Tools

本实验实现三个基础工具。

| Tool | 功能 | 输入 |
|---|---|---|
| calculate_sum | 计算数值总和 | values |
| calculate_average | 计算算术平均值 | values |
| filter_records | 根据字段和值筛选记录 | records、field、value |

这些工具采用确定性 Python 函数执行，而不是让 LLM 自行估算计算结果。

### 5.3 Tool Registry

Tool Registry 是工具管理中心。

主要职责：

1. 注册工具名称及其描述。
2. 关联对应的 Pydantic 参数模型。
3. 生成符合 API 要求的 Function Tool Definitions。
4. 接收 LLM 返回的工具名称和 JSON 参数。
5. 检查工具是否存在。
6. 验证输入参数。
7. 调用对应 Python 函数。
8. 返回标准化执行结果。

工具调用结果采用统一结构：

```json
{
    "success": true,
    "tool": "calculate_sum",
    "data": {
        "operation": "sum",
        "result": 60.0,
        "count": 3
    }
}
```

### 5.4 Pydantic Validation

使用 Pydantic 建立工具参数 Schema。

主要验证：

- 必填字段是否存在。
- 数据类型是否正确。
- 列表是否为空。
- 参数数量是否超过限制。
- 是否包含不允许的额外字段。

通过 `extra="forbid"` 拒绝未定义参数，避免不符合预期的工具调用。

### 5.5 Tool Calling Loop

核心执行过程：

1. 将用户请求发送给 DeepSeek。
2. 获取模型返回的 Assistant Message。
3. 判断是否包含 Tool Calls。
4. 读取工具名称及参数。
5. 通过 Registry 验证并执行工具。
6. 将工具执行结果写回 Messages。
7. 再次请求 LLM。
8. 获取最终自然语言回答。

通过多轮请求完成一次完整的工具调用。

## 6. 算法与工程原理

### 6.1 Function Calling

Function Calling 是一种结构化工具调用机制。

LLM 不直接执行 Python 代码，而是根据工具定义生成结构化调用请求。

系统再根据工具名称和参数，将请求路由到对应的 Python 函数。

### 6.2 Schema-based Validation

通过 Pydantic Schema 对模型生成的参数进行约束。

基本流程：

```text
LLM-generated JSON
        |
        v
JSON Parsing
        |
        v
Pydantic Validation
        |
   +----+----+
   |         |
 Valid     Invalid
   |         |
   v         v
Execute    Reject
   |
   v
Return Result
```

这种方式将 LLM 的非确定性输出限制在预先定义的数据结构范围内。

### 6.3 Separation of Concerns

本实验将不同职责分开：

- LLM：自然语言理解和工具选择。
- Registry：工具管理和调用分发。
- Schema：参数约束。
- Python Functions：确定性计算。
- Trace：执行过程记录。

这种职责分离使系统更容易测试、维护和扩展。

## 7. 实验测试

### 7.1 自动化测试

运行：

```bash
python -m pytest tests/test_e1_tools.py tests/test_e1_registry.py -v
```

目前已完成：

- 工具功能测试。
- 参数校验测试。
- 未知工具测试。
- 非法 JSON 测试。
- 缺失参数测试。
- 多余参数测试。
- 非数值输入测试。

当前已报告的测试结果：

**12 / 12 PASSED**

### 7.2 真实 API 测试

运行：

```bash
python -m experiments.e1_tool_calling.main --question "Calculate the sum of 10, 20, 30."
```

```bash
python -m experiments.e1_tool_calling.main --question "Calculate the average of 10, 20, 30, 40, 50."
```

```bash
python -m experiments.e1_tool_calling.main --question "Filter the records and return those with sales equal to 100. Records: A has sales 100, B has sales 200, C has sales 100."
```

### 7.3 评估案例

实验使用 `evaluation_cases.json` 管理五个预定义案例。

五个案例的执行结果分别记录在：

```text
reports/traces/
```

具体文件：

```text
TC01_sum.json
TC02_average.json
TC03_filter.json
TC04_sum_variant.json
TC05_average_variant.json
```

这些文件用于保留不同测试案例的执行记录。

## 8. 执行记录

本实验使用结构化 Trace 记录工具调用过程。

记录内容包括：

- 用户请求。
- 工具名称。
- 工具调用参数。
- 工具执行结果。
- 执行状态。
- 错误信息。
- 执行时间。

Trace 与普通运行日志分离，方便后续进行实验分析和问题追踪。

## 9. 当前实验成果

E1 已实现：

- DeepSeek API 集成。
- 可复用 LLM Client。
- 三个 Python Function Tools。
- Tool Registry。
- Pydantic 参数验证。
- 多轮 Tool Calling。
- 异常处理。
- 结构化执行记录。
- 自动化测试和真实 API 测试。

## 10. 当前限制

当前实验主要验证基础工具调用机制。

尚未实现：

- 跨任务依赖关系管理。
- 多步骤自动任务规划。
- 跨任务结果引用。
- 多 Agent 协作。
- 长期记忆和 RAG。

这些功能将在后续实验中逐步实现。

## 11. 如何运行

在项目根目录执行：

```bash
# API 连接测试
python -m experiments.e1_tool_calling.test_connection

# 单元测试
python -m pytest tests/test_e1_tools.py tests/test_e1_registry.py -v

# 运行 Tool Calling
python -m experiments.e1_tool_calling.main --question "Calculate the sum of 10, 20, 30."
```

---

**Experiment:** E1 — Tool Calling

**LLM:** DeepSeek API

**Language:** Python 3.11