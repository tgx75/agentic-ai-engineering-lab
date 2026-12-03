# E3 状态与记忆

**阶段状态：E3.1–E3.6 已完成。** 本目录包含 Pydantic State Schema、SQLite Conversation/Memory 存储、Working Memory 与 Context Engineering、Long-term Memory 生命周期、FTS5/BM25 检索，以及连接 E1/E2 的 Agent Runtime。

最新最终回归（2026-12-03，E3.6 Scope Routing 定向修复后）：E3 **170 passed**；E1/E2 **78 passed**；全项目 **248 passed**；failed **0**；skipped **0**。自动化测试和评估脚本使用临时 SQLite、Mock 或确定性替代组件；本次回归没有调用真实 DeepSeek API。真实 API 仅由手动 Demo 在用户显式配置后调用。

```mermaid
flowchart LR
  E1[E1 Tool Registry] --> RT[E3.6 AgentRuntime]
  E2P[E2 Planner] --> RT
  RT --> E2X[E2 ExecutionEngine]
  E2X --> E1
  RT --> CM[ConversationManager]
  RT --> CB[ContextBuilder]
  RT --> MM[MemoryManager]
  RT --> MR[MemoryRetriever]
  CM --> DB[(SQLite)]
  MM --> DB
  MR --> FTS[FTS5 / BM25]
  FTS --> DB
```

## 初始化与使用

默认数据库路径为项目根目录下的 `data/agentic_lab.db`。实例化 `Database()` 会创建父目录、应用数据库迁移并设置 `PRAGMA user_version`。每个新连接都会启用外键。测试使用 pytest 临时目录，不访问默认数据库。

`:memory:` 不受支持，因为数据库操作各自创建连接，内存数据库无法在这些连接间共享。ACTIVE 会话允许读写；ARCHIVED 会话只读，可通过 `restore_conversation()` 恢复为 ACTIVE；DELETED 会话在普通查询中隐藏并禁止写入。逻辑删除保留历史数据。显式物理删除会级联删除消息、记忆来源和执行关联，但保留记忆记录本身。

```python
from experiments.e3_state_memory.storage import Database
from experiments.e3_state_memory.conversation import ConversationManager
from experiments.e3_state_memory.schemas.message_schema import MessageRole

database = Database()  # data/agentic_lab.db
manager = ConversationManager(database)
conversation = manager.create_conversation("销售分析")
manager.add_message(conversation.conversation_id, MessageRole.USER, "分析销售数据")
```

运行测试：

```bash
conda run -n agentic_lab python -m pytest tests/e3_state_memory/ -v
conda run -n agentic_lab python -m pytest tests/ -v
conda run -n agentic_lab python -m compileall -q experiments/e3_state_memory
```

## 数据库关系

```mermaid
erDiagram
  conversations ||--o{ messages : contains
  conversations ||--o{ memory_sources : source_scope
  messages ||--o{ memory_sources : supports
  memories ||--o{ memory_sources : sourced_by
  memories ||--o{ memories_fts : indexed_by
  conversations ||--o{ execution_links : tracks
  messages ||--o{ execution_links : triggers
```

业务表 DDL 位于 `storage/migrations/001_initial_schema.sql`；只读历史迁移不会改写。版本 2 的 `002_memory_fts.sql` 创建 FTS5 trigram 虚拟表与同步触发器。数据库版本由 SQLite `user_version` 管理，当前版本为 2。关键约束包括 `UNIQUE(conversation_id, sequence_no)`、Memory Scope 检查（user/project/conversation/task）、记忆来源和执行关联的消息/会话复合外键，以及 Plan/Trace 唯一约束。

## Repository 与事务

- `ConversationRepository`：创建、读取、列表、更新及逻辑或物理删除会话。
- `MessageRepository`：添加、读取和按序列号读取消息。
- `MemoryRepository`：创建、读取、按 Scope 查询记忆并关联来源。
- `ExecutionRepository`：关联会话、消息、Plan、Trace ID 与执行状态，不复制 Trace 内容。

Repository 在 Pydantic 模型与 SQLite 记录间转换，并安全序列化 JSON。SQL 值使用参数绑定。读取采用短生命周期连接；写入通过 `Database.transaction()` 开启 `BEGIN IMMEDIATE`，正常退出时提交，异常时回滚，并关闭连接。SQLite busy timeout 可通过 `Database(timeout=...)` 配置。

`ConversationManager.add_message()` 在同一写事务中读取下一个序号、插入消息并更新会话时间。`UNIQUE(conversation_id, sequence_no)` 是并发写入时的最终约束。最近消息按原始顺序返回。

## Working Memory 与 Context Engineering

`context/` 提供可替换的 `TokenCounter`、Last-N、Token Budget、Summary + Recent 三类策略，以及 `ContextManager` 和从 SQLite 会话历史构建快照的 `ContextBuilder`。默认 `ApproximateTokenCounter` 是确定性的启发式估算（拉丁字符约每 4 字符折算一个 token，常用 CJK 字符按字符计数），不是模型 Tokenizer；方法名写入 `ContextSnapshot.metadata.attributes.token_count_method`。当前未添加 tokenizer 依赖。

Context Snapshot 的 `recent_messages` 按时间顺序保存系统指令和所选历史，`current_message` 单独保留且不截断。系统指令、当前请求和摘要先占预算，预算策略再从最近历史向前选择完整消息组。无法容纳必需内容时明确抛出 `ValueError`。Last-N 的消息数限制按完整工具组原子扩展，因此返回消息数可能超过 N。

工具完整性通过消息 metadata 分组：assistant 消息的 `tool_calls` 列表包含调用 ID；每条 tool 消息用 `tool_call_id` 对应。只有调用及其所有连续工具结果齐全时才会被加入候选历史。不完整调用组和孤立 tool 消息会被跳过。此机制兼容 E1 的 OpenAI 格式消息，但 E1 本身不存储到 E3，因此调用方需把这些字段放入 Message metadata。

摘要由可注入 `Summarizer` 提供；`LLMSummarizer` 适配现有 `chat_completion(messages, ...)` 接口，测试使用 Mock。摘要存放于会话 metadata 的 `e3_summary` 键，不覆盖 SQLite 原始消息。构建 Summary + Recent 快照时，只有该策略使用已保存摘要。

运行可复现实验：

```bash
conda run -n agentic_lab python -m experiments.e3_state_memory.evaluate_context
```

脚本创建临时数据库，对固定的中文标注对话分别测量三种策略，每种默认重复 200 次；输出近似 token 数、重要事实保留率、当前请求保留、工具组完整性、预算违规、平均延迟与 p95。运行结果和限制记录在 `reports/e3_context_engineering_report.md`。

## Long-term Memory 与 FTS5 Retrieval

`MemoryManager` 统一管理候选提取、Schema 与来源验证、重复/相似/冲突分类、来源保留、更新历史、冲突显式解决、归档/恢复和逻辑/物理删除。`RuleBasedMemoryExtractor` 只提取明确表达的偏好、事实、项目/任务背景和决策；助手消息只有带有 `user_confirmed_memory=true` 才能成为候选。`LLMMemoryExtractor` 接受任意兼容 `chat_completion()` 的注入客户端，仅返回候选，并验证来源 ID/结构；不会自动持久化。本地自动化测试使用 Mock，不调用真实 API。

SQLite 版本 2 创建 `memories_fts` trigram 全文索引，BM25 分数按升序（更负值优先）排列，不是相似度百分比。插入、内容/状态更新和物理删除由同事务触发器同步索引。Scope Type 与 Scope ID 作为业务表过滤条件，默认排除 ARCHIVED、DELETED 和 EXPIRED；可通过 `include_archived=True` 检索归档记忆。来源 ID 和创建时间随结果返回。

三元组 tokenizer 支持中英文连续子串；不足三个字符的查询使用字面子串匹配，不产生 BM25 分数。运行固定检索评估：

```bash
conda run -n agentic_lab python -m experiments.e3_state_memory.evaluate_retrieval
```

评估数据为人工标注的合成样本，不是真实用户数据。指标、结果及限制见 `reports/e3_memory_retrieval_report.md`；记忆提取、冲突与生命周期设计见 `reports/e3_memory_management_report.md`。

## E3.6 Memory-aware Agent Runtime

候选记忆包含 `scope_hint`（`USER`、`PROJECT`、`TASK` 或 `CONVERSATION`），表示从来源消息判断的语义归属，不授予存储或检索权限。Runtime 只使用 `AgentRuntimeConfig.memory_scopes` 中唯一匹配的显式授权；无授权或同类型授权目标不唯一时，将共享范围候选降级到来源会话。`USER_PREFERENCE`、`PROJECT_CONTEXT`、`TASK_CONTEXT` 分别要求对应的 USER、PROJECT、TASK hint；`FACT` 与 `DECISION` 则依来源语义路由。实际 `scope_id` 始终由 Runtime 授权或当前 Conversation ID 决定，候选/LLM 不能指定覆盖。检索只查询获授权的 Scope ID 和当前会话 ID。

E2 DAG 历史按 Execution Trace 的拓扑执行顺序逐个保存 assistant tool call 与 tool result。Message metadata 保留 Task ID、依赖、输入和解析参数、状态及结果；每个任务单独成组，避免把依赖任务呈现为并行调用。

`agent.AgentRuntime` 组合现有 Conversation、Context、Memory、E2 Planner/Execution Engine 和 E1 Tool Registry。它接收注入的 Planner、ExecutionEngine 与回答生成器；`AgentRuntime.from_deepseek()` 提供手动 DeepSeek 运行入口，不在测试中实例化或调用真实 API。

```python
from experiments.e3_state_memory.agent import AgentRuntime, AgentRuntimeConfig, MemoryScopeGrant
from experiments.e3_state_memory.schemas.memory_schema import MemoryScope

runtime = AgentRuntime.from_deepseek(
    config=AgentRuntimeConfig(
        memory_scopes=(MemoryScopeGrant(scope_type=MemoryScope.PROJECT, scope_id="sales-forecasting"),),
        token_budget=4096,
    )
)
conversation = runtime.create_conversation("Sales forecasting")
result = runtime.run_turn("Analyze the latest sales data.", conversation_id=conversation.conversation_id)
print(result.response)
```

USER、PROJECT、TASK Scope 只有在 `memory_scopes` 明确授予 ID 后才参与检索；当前 CONVERSATION Scope 从会话 ID 自动确定。Conversation Scope 不跨会话检索。记忆先由提取器提出候选，再由 MemoryManager 验证、冲突分类和持久化。显式的 “I now prefer …” 可在仅存在一个相关冲突时更新原记忆，并将旧值和新来源保留在审计历史；其他冲突返回 `memory_conflicts` 等待上层处理。明确撤回语句会记录撤回消息来源并软删除匹配偏好。

E2 Planner 目前只接受 `plan(user_request)`。`PlannerContextAdapter` 将已裁剪的历史和记忆加入规划输入，并把 TaskPlan 的 `user_request` 恢复为原始用户请求。E2 通过 E1 Registry 执行工具。工具调用与工具结果按完整组写入 Conversation；执行关联只记录 Conversation、用户 Message、Plan ID、Trace ID 和状态，不复制完整 Trace。

手动交互 Demo（需要本机已配置的 DeepSeek 环境变量，不要把密钥写入命令或仓库）：

```bash
conda run -n agentic_lab python -m experiments.e3_state_memory.agent.demo --project-scope-id sales-forecasting
```

传入 `--conversation-id` 可继续一个 ACTIVE 会话；`--user-scope-id` 和 `--task-scope-id` 可显式授予相应范围。默认数据库路径为 `data/agentic_lab.db`。自动化集成测试全部使用临时数据库和确定性 Planner/回答器；运行 `python -m experiments.e3_state_memory.evaluate_agent` 可复现三种记忆条件对比。
