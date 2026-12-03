# E3.6 Agent Memory Integration 实验报告

E3.1–E3.6 均已完成。本报告早期的 147/225 是 E3.6 初验历史记录，第 9 节记录 E3.6 首次封板审查结果（E3 155、全量 233 passed）；Scope Routing 定向修复后的最新回归见第 10 节（E3 170、E1/E2 78、全量 248 passed）。

## 1. 背景与目标

E3.1–E3.5 已提供 State Schema、SQLite Conversation/Memory 存储、Context Engineering、长期记忆生命周期和 FTS5/BM25 检索。本阶段新增 Agent Runtime，将这些 E3 服务与 E2 Planner/Execution Engine、E1 Tool Registry 串接，支持多轮对话、显式授权 Scope 检索、工具执行、消息持久化和记忆提取。

开发前重新检查仓库接口并运行全量基线：`python -m pytest tests/ -q` 得到 **210 passed in 6.65s**。工作区起始为干净状态，分支 `main`，HEAD `e912aaf`。未调用真实 DeepSeek API。

## 2. 接口审计

| 模块 | 实际接口与约束 | E3.6 集成方式 |
|---|---|---|
| E2 `TaskPlanner` | `plan(user_request: str) -> TaskPlan`；没有 Context 参数 | `PlannerContextAdapter` 把已选历史/记忆格式化为规划请求前缀，再将返回计划的 `user_request` 还原成原始当前请求 |
| E2 `ExecutionEngine` | `execute(plan, save_trace=False) -> dict`；Trace 位于 `last_trace` | Runtime 用 E2 的同一 Registry 执行，并从完成的 `last_trace` 提取任务记录和关联 ID |
| E1 `ToolRegistry` | `execute(name, arguments_json) -> dict`；校验参数并调用 Python 工具 | 由原有 ExecutionEngine 调用，不复刻或修改 E1 工具逻辑 |
| E3 `ContextBuilder` | 加载历史、单/多 Scope 检索、ContextManager 预算裁剪 | 新增多个显式 Scope 输入和当前消息 ID 排除能力；保存记忆来源 ID 到 Context metadata |
| E3 `MemoryManager` | Candidate 验证、来源检查、去重/冲突、保存/更新/删除 | Runtime 仅把提取结果作为候选交给它；偏好撤回通过原子软删除并增加撤回来源 |
| E3 `MemoryRetriever` | `retrieve(query, top_k, scope_type, scope_id, ...)` | 每个授权 Scope 单独检索，再按 BM25 排序、记忆 ID 去重并全局截取 Top-K |
| `DeepSeekClient` | `chat_completion(messages, ...)` 返回 assistant message 对象 | 注入到 Planner、`LLMMemoryExtractor` 和 `LLMAnswerGenerator`；自动化测试用确定性替代物 |

## 3. 架构与执行流程

```mermaid
flowchart LR
  U[User Request] --> CM[ConversationManager: save user message]
  CM --> WD[Explicit withdrawal handling]
  WD --> CB[ContextBuilder: history + granted memory scopes]
  CB --> PA[PlannerContextAdapter]
  PA --> P[E2 TaskPlanner]
  P --> EE[E2 ExecutionEngine]
  EE --> TR[E1 ToolRegistry]
  TR --> EE
  EE --> TG[Complete tool call/result group]
  TG --> RC[Response context budget check]
  RC --> AG[AnswerGenerator]
  AG --> TX[Atomic persistence: tool messages + answer + ExecutionLink]
  TX --> ME[Memory extraction candidates]
  ME --> MM[MemoryManager validation/conflict/save]
  MM --> DB[(SQLite)]
```

主要模块：

- `experiments/e3_state_memory/agent/models.py`：显式 Scope grant、Runtime 配置和 `AgentTurnResult` Pydantic 响应模型。
- `agent/adapters.py`：E2 单字符串 Planner 的 Context 适配、DeepSeek 回答适配、Chat Completions 消息转换。
- `agent/runtime.py`：一轮对话编排、错误阶段标记、工具结果预算、记忆更新/撤回和事务持久化。
- `agent/demo.py`：手动 DeepSeek 交互入口；运行需要用户本机已配置的 API 环境变量。
- `evaluate_agent.py`：固定合成场景下的三组独立评估。

核心接口：

```python
runtime = AgentRuntime.from_deepseek(
    config=AgentRuntimeConfig(
        memory_scopes=(MemoryScopeGrant(scope_type=MemoryScope.PROJECT,
                                        scope_id="sales-forecasting"),),
        token_budget=4096,
    )
)
conversation = runtime.create_conversation("Sales forecasting")
result = runtime.run_turn("Analyze the latest sales data.",
                          conversation_id=conversation.conversation_id)
```

响应含 `conversation_id`、用户/助手 Message ID、Response、Plan/Trace ID、执行结果、上下文 Token 估算、检索/新建/更新/撤回记忆 ID、冲突 ID、E2 执行汇总、状态及失败阶段。

## 4. Memory Scope 与数据追溯

USER、PROJECT、TASK Scope 的 ID 必须通过 `AgentRuntimeConfig.memory_scopes` 显式授予；CONVERSATION Scope 由当前 Conversation ID 自动确定。Runtime 不猜测用户、项目或任务 ID。不同 Scope 以 `(scope_type, scope_id)` 单独过滤；跨会话可以共享被授权 USER/PROJECT/TASK 记忆，CONVERSATION 记忆不会进入其他会话。

记忆在本轮回答和执行记录持久化后才提取，避免把本轮用户消息重复注入为先前记忆。默认规则提取器识别显式英文项目背景和偏好表达；可替换为现有 `LLMMemoryExtractor`。Candidate 仍由 MemoryManager 检查 Schema、来源消息和 Scope，再写 SQLite。

对于明确的 `I now prefer ...` 更新表达，只有在一个潜在偏好冲突且词项重合分数至少 0.2 时才自动调用现有 `update_existing` 冲突解决；更新历史和新来源随 MemoryManager 保留。其他冲突返回 `memory_conflicts`，不静默覆盖。`Please forget that I prefer ...`、`forget my preference for ...` 和 `I no longer prefer ...` 会先在已授权 Scope 中定位精确偏好，事务内追加撤回 Message 来源并软删除；FTS5 状态触发器同步排除已删记录。

从检索结果到 Context 会保留 Memory ID、Scope、类型和来源 Message ID。ContextBuilder 按 TokenCounter 估算裁剪记忆/历史；回答生成前再把完整工具调用与结果组纳入预算，不够时不调用回答模型，仍把执行结果和 `response_context_overflow` 状态持久化。

E2 Trace 不复制到业务数据库。工具调用及结果作为一组 E1 兼容 assistant/tool Message 持久化；同一事务同时保存工具组、最终回答和 `execution_links`，关联用户 Message、Plan ID、Trace ID、状态。数据库失败会回滚整组，不留下半组工具消息或成功关联。

## 5. 多轮、跨会话与工具实验

自动化 E2E 使用临时 SQLite 文件、RuleBased/Mock Extractor、确定性 Planner/Answerer 和真实 E1 Registry/E2 ExecutionEngine：

1. 会话 A 输入项目背景和季度数据，项目 Candidate 保存到显式授予的 PROJECT Scope。
2. 会话 B 请求计算平均销售额。B 的原始会话历史没有 A 的消息；Planner 输入从 SQLite 检索到 PROJECT 记忆及来源 Message ID。
3. 确定性 Planner 生成 `calculate_average` Task；E2 Engine 调用 E1 Registry，实际结果为 `120.0`。
4. Conversation B 顺序保存用户消息、assistant tool-call、tool result、最终 assistant 答复。`execution_links` 保存 Plan/Trace ID 和 `succeeded` 状态。
5. 关闭并重新创建 Database、Repository 和 Runtime 后，第三个会话仍从磁盘数据库检索到同一 PROJECT Memory。

测试还覆盖同一会话多轮、不同 PROJECT/TASK ID 隔离、USER Scope 授权、CONVERSATION Scope 隔离、偏好更新与旧值来源保留、默认冲突待处理、用户撤回、工具失败、依赖任务失败/跳过、规划失败、答案模型失败、记忆提取失败、Context 溢出和工具组不能放入预算的情况。

## 6. 评估设计与结果

复现命令：`python -m experiments.e3_state_memory.evaluate_agent`。评估使用单一固定合成业务情景、30 次/条件和 SQLite 临时文件；测试 Planner/Answerer 为确定性替代物。标注目标为：季度销售 100、120、140；期望答案 `Average quarterly sales: 120.0`。

| 条件 | Memory Recall | 跨会话 Recall | Context 注入 | 规划成功 | 工具成功 | 最终答案准确 | 平均 Context Token 估算 | 延迟 mean / p50 / p95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| No Memory | 0/30 | 0/30 | 0/30 | 0/30 | 0/30 | 0/30 | 78 | 19.457 / 18.349 / 26.870 |
| Conversation History Only | 0/30 | 0/30 | 30/30 | 30/30 | 30/30 | 30/30 | 180 | 28.632 / 27.518 / 35.680 |
| Long-term Memory | 30/30 | 30/30 | 30/30 | 30/30 | 30/30 | 30/30 | 178 | 35.812 / 34.788 / 46.495 |

Long-term Memory 返回正确授权 Scope 的 30 条记忆，**scope leakage 为 0/30**。No Memory 与 History Only 没有返回记忆，因此其泄漏率分母为 0（不可定义），不是有 30 条安全检索结果。History Only 的查询留在含背景原文的同一会话；Long-term Memory 查询在独立新会话执行。

Context Token 使用 `approximate_character_heuristic`，不是模型 Tokenizer 精确值。延迟测量覆盖本地 Context/SQLite/确定性 Planner/工具/Answerer，排除网络和 Provider 延迟。三十次、单一合成场景只验证集成线路与受控边界，不代表通用 LLM 质量或生产检索效果。

## 7. 测试策略与实测

- E3 单元、集成和 E2E：**147 passed in 9.03s**。
- E1/E2 回归：**78 passed in 2.72s**。
- 全量 `tests/`：**225 passed in 9.90s**。
- Failed：**0**；Skipped：**0**。
- `python -m compileall -q experiments/e3_state_memory`：通过。

集成测试故意制造工具消息写入失败，确认 tool-call/result 和 Execution Link 整体回滚，只保留此前已提交的用户 Message；不会产生虚假执行成功记录。FTS5 插入、更新、归档/恢复状态变化、逻辑删除和物理删除同步由既有 E3.5 回归测试覆盖。

## 8. 局限与后续工作

- Planner 当前仍只收一个字符串；Adapter 的文本 Context 能改善输入，但不等价于 Planner 原生结构化 Context 接口。
- Scope grant 由应用调用方提供；当前项目没有用户认证/授权服务来验证 grant 的真实性。
- BM25 是词面检索；同义表达覆盖有限。跨语言或复杂语义检索仍留给 E4 RAG。
- 规则提取仅识别有限明确表达；LLM 提取会产生额外 Provider 调用，需由调用方选择和控制。自动偏好更新为保守词项启发式，复杂冲突保持待审。
- 摘要服务可注入，但 Runtime 不会在每轮自动重写摘要；原始历史仍保留。
- 近似 Token Counter 对真实模型消息模板和工具结构的估计不精确；过长工具结果可能无法同时纳入最终答复预算，此时 Runtime 明确返回 `response_context_overflow`。
- 评估规模和指标仅覆盖一个合成业务项目，不能外推到真实用户分布、LLM 规划质量或网络延迟。

## 9. E3 首次封板复审历史结果（2026-12-03）

E3.1–E3.6 当前均已完成。此前本报告的 147 E3 / 225 全量通过结果是 E3.6 初验的历史数据；本次定向复审后重新运行得到 E3 **155 passed**、指定 E1/E2 **78 passed**、全量 **233 passed**，failed **0**、skipped **0**。`compileall` 与 `git diff --check` 均通过。自动化测试未调用真实 DeepSeek API。

复审将 DAG 执行记录调整为按 Trace 拓扑顺序逐个持久化 assistant tool call 与 tool result，Message metadata 保留任务 ID、依赖、输入/解析参数、状态和结果；额外审计字段只存数据库，不发送给 Chat Completions。Planner Provider、JSON 与 Schema 错误被标记为 planning failure。Scope 检索限定于显式 grant 和当前会话 ID；同类型授权存在歧义时不会猜测 Scope ID。

原有失败恢复边界仍适用：User Message 在规划/执行前单独持久化；工具结果组、最终响应和 Execution Link 在单个 SQLite 事务中保存；写入失败回滚该组，Memory Extraction 失败或冲突不会伪造记忆成功。所有 E3 自动化测试和合成评估使用临时 SQLite 与 Mock/确定性替代 Planner、Answerer 或 Extractor。`evaluate_agent` 的 30 次/条件结果只验证固定合成场景的集成路径；手动 DeepSeek Demo 是独立可选入口，本次封板未调用。

## 10. Memory Extraction 与 Scope Routing 定向修复

每个 `MemoryCandidate` 携带 `scope_hint`，取值为 USER、PROJECT、TASK 或 CONVERSATION。提取器依据来源语义提出归属意图；不明确的临时事实使用 CONVERSATION。LLM 输出需通过 Pydantic 验证，额外字段（包括 `scope_id`）会被拒绝；候选来源仍须对应输入消息。未经用户明确确认的 Assistant 消息不会进入规则或 LLM 提取。

Runtime 将 Hint 与授权分开处理。USER、PROJECT、TASK 只有在配置中存在唯一同类型 grant 时才允许写入对应的授权 ID；缺少授权或目标不唯一时降级至来源 Conversation。CONVERSATION 的 ID 由来源 Message 所属会话确定。`USER_PREFERENCE`、`PROJECT_CONTEXT`、`TASK_CONTEXT` 要求分别匹配 USER、PROJECT、TASK Hint；FACT 和 DECISION 不固定映射，由 Hint 与来源语义决定。任何候选内的 `scope_id` 都由 Runtime 覆盖。检索逐个限定到显式授权的 Scope Type/ID 与当前 Conversation ID，不能跨越调用方 grant 的边界。

定向集成测试覆盖 Alex 的跨会话 USER 记忆及无授权拒绝、同/异 PROJECT 与 TASK ID 隔离、Conversation 临时事实隔离、多个同类型 grant 降级、伪造来源拒绝、非法 Hint 和 `scope_id` 字段拒绝，以及中文姓名和偏好表达。修复后的本轮新回归数据见 Experiment Log 对应日期记录；所有自动化场景使用临时 SQLite，不调用真实 API。授权 ID 的身份真实性由 Runtime 调用方提供，本项目没有独立认证服务。

本轮最终回归（`agentic_lab`）：E3 **170 passed**（13.73s）；指定 E1/E2 **78 passed**（2.61s）；全量 **248 passed**（10.16s）；failed **0**、skipped **0**。`compileall` 与 `git diff --check` 通过。早期调试中新增中文身份匹配用例揭示提取器缺少中文身份模式；补充后该参数组 6 项及最终全套通过。
