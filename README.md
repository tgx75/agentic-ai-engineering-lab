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

  -----------------------------------------------------------------------------------------
  实验              模块              核心技术                       状态
  ----------------- ----------------- ------------------------------ ----------------------
  E1                Tool Calling      Function Calling、Tool         已完成
                                      Registry、Pydantic Validation

  E2                Planning &        Task Planning、Dependency      核心功能完成；78
                    Execution         Graph、Topological             项自动化测试全部通过
                                      Sorting、Result
                                      Resolver、Execution
                                      Engine、Execution Trace

  E3                State & Memory    Conversation State、Memory     待开发
                                      Management

  E4                RAG               Embedding、Vector              待开发
                                      Search、Retrieval-Augmented
                                      Generation

  E5                Workflow &        Workflow                       待开发
                    Multi-Agent       Orchestration、Multi-Agent
                                      Collaboration

  E6                Evaluation        Agent                          待开发
                                      Evaluation、Benchmark、Error
                                      Analysis
  -----------------------------------------------------------------------------------------

### E2 当前验收结果

E2 已完成核心模块开发，并通过完整项目自动化测试及真实 DeepSeek API
端到端验证。

-   完整自动化测试：**78 passed**
-   测试失败：**0**
-   端到端任务：**2 个任务全部完成**
-   Task 001：`calculate_sum`，结果为 `60.0`
-   Task 002：`calculate_average`，使用 Task 001 的实际结果 `60.0`
    和数值 `20`，结果为 `40.0`
-   Execution Summary：`success = true`
-   Result Resolver：成功将前序任务结果解析为后续任务输入。

以上结果仅代表当前代码版本和已执行测试场景，不代表系统已具备处理任意复杂工作流的能力。E2
当前采用顺序执行，尚未实现并发调度。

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
│   ├── e3_state_memory/
│   ├── e4_rag/
│   ├── e5_workflow_multi_agent/
│   └── e6_evaluation/
│
├── reports/
│   ├── traces/
│   ├── e1_experiment_report.md
│   ├── e2_planning_execution_report.md
│   ├── experiment_log.md
│   └── lessons_learned.md
│
├── tests/
│   ├── test_e1_tools.py
│   ├── test_e1_registry.py
│   ├── test_e2_task_schema.py
│   ├── test_e2_planner.py
│   ├── test_e2_dependency_manager.py
│   ├── test_e2_result_resolver.py
│   ├── test_e2_execution_engine.py
│   └── test_e2_execution_trace.py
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

**最近一次完整测试结果（2026-12-02）：**

``` text
78 passed in 1.98s
```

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

  `reports/e2_planning_execution_report.md`       E2 实验设计、方法、结果和讨论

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
