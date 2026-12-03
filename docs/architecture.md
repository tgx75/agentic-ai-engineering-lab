# 项目架构

## 当前状态

E1 Tool Calling、E2 Planning & Execution，以及 E3.1–E3.6 State & Memory 均已完成。E4 RAG、E5 Workflow & Multi-Agent、E6 Evaluation 仍待开发。本架构图描述当前已实现的模块；后续模块只表示路线规划，不代表已有生产能力。

## 分层与数据流

```mermaid
flowchart TB
  User[用户请求]
  subgraph E3[ E3 State & Memory：E3.1–E3.6 已完成 ]
    Runtime[E3.6 AgentRuntime]
    Schemas[E3.1 Pydantic Schemas]
    Conversation[E3.2 ConversationManager]
    Storage[E3.2 SQLite Repositories]
    Context[E3.3 ContextBuilder / ContextManager]
    Memory[E3.4 MemoryManager / Extractor]
    Retrieval[E3.5 MemoryRetriever]
    FTS[SQLite FTS5 / BM25]
  end
  subgraph E2[ E2 Planning & Execution ]
    Planner[TaskPlanner]
    DAG[DependencyManager / Topological Order]
    Engine[ExecutionEngine / ExecutionTrace]
  end
  subgraph E1[ E1 Tool Calling ]
    Registry[ToolRegistry / Parameter Validation]
    Tools[calculate_sum / calculate_average / filter_records]
  end
  User --> Runtime
  Runtime --> Conversation
  Runtime --> Context
  Context --> Retrieval
  Retrieval --> FTS
  FTS --> Storage
  Conversation --> Storage
  Memory --> Storage
  Storage -. validates .-> Schemas
  Runtime --> Planner --> DAG --> Engine --> Registry --> Tools
  Engine --> Runtime
  Runtime --> Memory
  Runtime --> User
```

E3 核心模块使用 Python、Pydantic、sqlite3 与 SQLite FTS5；不依赖 Agent Framework。Agent Runtime 通过依赖注入连接 E2 Planner、ExecutionEngine 与回答生成器，并复用 E1 Tool Registry。Context 和 Memory 模块不把真实 API 调用当作测试前提。

## E3 代码边界

| 路径 | 职责 |
|---|---|
| `experiments/e3_state_memory/schemas/` | Conversation、Message、Memory、Context Pydantic 模型 |
| `experiments/e3_state_memory/storage/` | 数据库连接、事务、迁移和 Repository |
| `experiments/e3_state_memory/conversation/` | 会话生命周期与消息管理 |
| `experiments/e3_state_memory/context/` | 可替换 TokenCounter、上下文策略和 ContextBuilder |
| `experiments/e3_state_memory/memory_extractor.py` | 记忆候选提取接口与实现 |
| `experiments/e3_state_memory/memory_manager.py` | 验证、去重、冲突、更新和生命周期 |
| `experiments/e3_state_memory/memory_retriever.py` | Scope/Type 过滤及 FTS5 BM25 检索 |
| `experiments/e3_state_memory/agent/` | E1/E2 集成、Scope 授权、消息持久化和失败状态 |
| `experiments/e3_state_memory/storage/migrations/` | 版本化 SQL migration；SQLite `user_version` 当前为 2 |

## 数据与执行约束

- SQLite 默认文件为 `data/agentic_lab.db`；自动化测试必须使用临时数据库。`data/*.db*`、journal、WAL 和 SHM 文件由 `.gitignore` 忽略。
- `messages` 通过 `UNIQUE(conversation_id, sequence_no)` 保证每个会话内序号唯一。`execution_links` 保存 Conversation、触发 Message、Plan、Trace ID 与状态，不复制完整 Trace。
- Memory Candidate 的 `scope_hint` 表示 USER、PROJECT、TASK 或 CONVERSATION 语义归属，不授予权限。Runtime 仅在存在唯一匹配的调用方 grant 时路由到共享 Scope；缺少授权或同类型授权目标不唯一时降级到来源会话。`USER_PREFERENCE`、`PROJECT_CONTEXT`、`TASK_CONTEXT` 要求与对应 Hint 匹配；FACT 和 DECISION 按来源语义路由。`scope_id` 由 Runtime 授权或当前 Conversation ID 决定，模型不能覆盖。读取也只查询已授权 Scope ID 与当前 Conversation ID。
- FTS5/BM25 是词面检索，不提供语义同义词检索。
- E2 DAG 的每个任务按 Execution Trace 的拓扑顺序记录为独立 tool-call/result 对，Message metadata 保存任务审计字段。
- 最新最终自动化验证（2026-12-03，E3.6 Scope Routing 定向修复后）：E3 170 passed，E1/E2 78 passed，全量 248 passed；0 failed、0 skipped。该结果来自本地自动化测试，不是生产环境或真实 API 性能保证。此前 E3 155 / 全量 233 是历史封板结果，保留在实验记录中。

## 后续路线

E4 可在既有 `MemoryRetriever` 之外增加文档摄取、Chunk、Embedding 和 Vector Search 接口；不应把 FTS5/BM25 描述为向量或语义检索。E5 与 E6 仍处于计划阶段。
