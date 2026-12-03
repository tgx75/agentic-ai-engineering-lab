# Agentic AI Engineering Lab

**一个面向 Agentic AI Engineering
的系统化实践项目，探索如何构建具备工具调用、任务规划、状态管理、知识检索和多
Agent 协作能力的 AI Agent 系统。**

## 1. 项目简介

Agentic AI Engineering Lab
是一个以工程实践和算法实验为核心的个人研究项目。

本项目并非简单地调用大语言模型（LLM）生成文本，而是围绕 AI Agent
的核心运行机制，逐步实现一个能够理解用户意图、制定执行计划、调用外部工具、管理任务依赖、处理执行结果并记录运行过程的
Agent 系统。

项目采用模块化设计，将不同的 Agent 能力拆分为独立实验，逐步构建完整的
Agent Engineering 技术体系。

**核心目标：**

-   理解 LLM-based Agent 的基本架构与运行机制。
-   掌握 Function Calling / Tool Calling 的工程实现。
-   实现基于任务依赖关系的自动化规划与执行。
-   探索 Agent State、Memory 和 RAG 技术。
-   实践 Workflow Orchestration 与 Multi-Agent Collaboration。
-   建立可测试、可追踪、可扩展的 Agent 工程架构。

## 2. 技术路线与当前进度

本项目采用渐进式开发方式，从基础工具调用开始，逐步扩展至复杂 Agent
系统。

| 实验 | 模块 | 核心技术 | 状态 |
|---|---|---|---|
| E1 | Tool Calling | Function Calling、Tool Registry、Pydantic Validation | 已完成 |
| E2 | Planning & Execution | DAG、Topological Sorting、Result Resolver、Execution Trace | 已完成；78 项回归通过 |
| E3 | State & Memory | Schema、SQLite、Context、Long-term Memory、FTS5/BM25、Agent Runtime | **E3.1–E3.6 已完成** |
| E4 | RAG | Embedding、Vector Search、Retrieval-Augmented Generation | 待开发 |
| E5 | Workflow & Multi-Agent | Workflow Orchestration、Multi-Agent Collaboration | 待开发 |
| E6 | Evaluation | Agent Evaluation、Benchmark、Error Analysis | 待开发 |

### 当前回归结果（2026-12-03）

E3.6 Scope Routing 定向修复后，在 `agentic_lab` Conda 环境完成 E3、E1/E2 与全项目回归。E2 的真实 DeepSeek API 验证是历史阶段结果；本次最终回归未调用真实 API。

- E3：**170 passed**，0 failed，0 skipped。
- E1/E2：**78 passed**，0 failed，0 skipped。
- 全量测试：**248 passed**，0 failed，0 skipped。

本次 E3 测试使用临时 SQLite 数据库和 Mock/确定性替代组件，不代表生产环境性能或真实 API 行为。

## 3. 技术栈

### Programming Language

-   Python 3.11

### LLM

-   DeepSeek API
-   OpenAI-compatible Chat Completions API

### Core Libraries

-   OpenAI Python SDK
-   Pydantic
-   python-dotenv
-   PyYAML

### Testing & Development

-   pytest
-   Git
-   GitHub

### Planned Technologies

-   Embedding Models
-   Vector Databases
-   Streamlit
-   Plotly
-   DuckDB

实际依赖版本以项目 `requirements.txt`
为准；计划技术不代表已经集成到当前版本。

## 4. 项目架构

``` text
agentic-ai-engineering-lab/
│
├── common/
│   ├── llm_client.py
│   ├── errors.py
│   ├── logging_config.py
│   └── schemas.py
│
├── configs/
│   └── model.yaml
│
├── experiments/
│   │
│   ├── e1_tool_calling/
│   │   ├── tools.py
│   │   ├── schemas.py
│   │   ├── registry.py
│   │   ├── main.py
│   │   ├── trace.py
│   │   ├── evaluation_cases.json
│   │   └── README.md
│   │
│   ├── e2_planning_execution/
│   │   ├── task_schema.py
│   │   ├── planner.py
│   │   ├── dependency_manager.py
│   │   ├── result_resolver.py
│   │   ├── execution_engine.py
│   │   ├── execution_trace.py
│   │   ├── main.py
│   │   └── README.md
│   │
│   └── e3_state_memory/
│       ├── schemas/                 # Conversation、Message、Memory、Context
│       ├── storage/                 # SQLite、Repository、SQL migrations
│       ├── conversation/            # ConversationManager
│       ├── context/                 # TokenCounter、strategies、ContextBuilder
│       ├── agent/                   # E1/E2 AgentRuntime adapter
│       ├── memory_extractor.py
│       ├── memory_manager.py
│       ├── memory_retriever.py
│       ├── evaluate_context.py
│       ├── evaluate_retrieval.py
│       ├── evaluate_agent.py
│       └── README.md
│
├── docs/
│   └── architecture.md
│
├── reports/
│   ├── e3_context_engineering_report.md
│   ├── e3_memory_management_report.md
│   ├── e3_memory_retrieval_report.md
│   ├── e3_agent_integration_report.md
│   ├── experiment_log.md
│   └── lessons_learned.md
│
├── tests/
│   ├── test_e1_*.py
│   ├── test_e2_*.py
│   └── e3_state_memory/             # E3.1–E3.6 unit/integration tests
│
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

目录树用于说明主要模块组织。实际文件以当前 Git
仓库为准；随着实验推进，目录和测试文件可能继续扩展。

## 5. 开发环境配置

### 5.1 创建环境

``` bash
conda create -n agentic_lab python=3.11 -y
conda activate agentic_lab
```

### 5.2 安装依赖

``` bash
pip install -r requirements.txt
```

### 5.3 配置 DeepSeek API

在项目根目录创建 `.env`：

``` env
LLM_PROVIDER=openai_compatible
LLM_API_KEY=your_deepseek_api_key
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-flash
```

注意：`.env` 仅用于本地配置，不应上传至 GitHub。实际变量名称和模型配置以
`common/llm_client.py` 与 `.env.example` 为准。

## 6. 运行项目

### 运行 E1 Tool Calling

``` bash
python -m experiments.e1_tool_calling.main --question "Calculate the sum of 10, 20, 30."
```

### 运行 E2 Planning & Execution

``` bash
python -m experiments.e2_planning_execution.main --question "First, calculate the sum of 10, 20, and 30. Then, take the result of the first calculation, add 20 to it, and calculate the average of these two values."
```

E2 运行需要有效的 DeepSeek API Key 和网络连接。真实 API
调用可能产生费用。

## 7. 测试

运行全部自动化测试：

``` bash
python -m pytest tests/ -v
```

**最近一次完整测试结果（2026-12-03）：**

``` text
E3: 170 passed
E1/E2: 78 passed
Full suite: 248 passed
Failed: 0; Skipped: 0
```

E3.6 的记忆候选通过 `scope_hint` 表达 USER、PROJECT、TASK 或 CONVERSATION 归属意图；Hint 不授予权限。Runtime 只将候选写入唯一匹配的显式授权 Scope，否则降级到来源会话；`scope_id` 由 Runtime 授权或当前会话决定。FACT 和 DECISION 按来源语义路由，提取器或模型不能覆盖 Scope ID。检索也仅限于获授权 Scope 与当前会话。

测试覆盖范围包括：

-   Tool argument validation
-   Tool execution
-   Task schema validation
-   Task planning
-   Dependency validation
-   Topological sorting
-   Result reference resolution
-   Execution state management
-   Execution trace generation
-   E3 Conversation/Memory schema and SQLite persistence
-   Context strategies, token budgets, and tool-call integrity
-   Memory lifecycle, scope isolation, and FTS5/BM25 retrieval
-   E1/E2 Agent Runtime integration and failure recovery

每个实验均采用独立测试文件，便于定位问题和验证模块行为。后续代码发生变化后，应重新运行完整测试；本
README 中的测试结果代表本次记录的验收结果。

## 8. 工程设计原则

本项目遵循以下设计原则：

1.  **Modularity**：不同 Agent 能力采用独立模块实现。
2.  **Reusability**：公共 LLM Client 和 Tool Registry 在不同实验中复用。
3.  **Validation**：使用 Pydantic
    对输入、任务计划和工具参数进行结构化验证。
4.  **Reliability**：对非法参数、未知工具、任务失败和依赖异常进行处理。
5.  **Observability**：通过 Logging 和 Execution Trace 记录运行过程。
6.  **Testability**：通过单元测试和集成测试验证系统行为。
7.  **Extensibility**：为后续 Memory、RAG 和 Multi-Agent
    模块预留扩展空间。

## 9. 项目文档与实验记录

  --------------------------------------------------------------------------------------
  文件                                            用途
  ----------------------------------------------- --------------------------------------
  `experiments/e2_planning_execution/README.md`   E2 模块说明、架构、运行方式和限制

  `experiments/e3_state_memory/README.md`          E3.1–E3.6 模块说明、运行方式和限制

  `reports/e2_planning_execution_report.md`       E2 实验设计、方法、结果和讨论

  `reports/e3_*_report.md`                        E3.3–E3.6 实验设计、实际结果和限制

  `reports/experiment_log.md`                     跨 E1--E6 的项目开发进度与实验记录

  `reports/lessons_learned.md`                    开发中遇到的问题、解决方式和工程经验

  `reports/traces/`                               每次执行生成的结构化 Trace JSON
  --------------------------------------------------------------------------------------

## 10. 项目预期成果

最终形成一个模块化、可测试、可追踪的 Agent Engineering 实验平台。

通过这一项目，系统性实践：

-   LLM Application Engineering
-   Agent Tool Integration
-   Automated Task Planning
-   Dependency-aware Execution
-   State and Memory Management
-   Retrieval-Augmented Generation
-   Multi-Agent Orchestration
-   Agent Evaluation

本项目重点在于理解和实现 Agent 的底层工程机制，而不是仅仅展示一个基于
LLM 的聊天应用。

------------------------------------------------------------------------

**Project Type:** Agent Engineering / AI Systems Research

**Language:** Python

**LLM Provider:** DeepSeek API
