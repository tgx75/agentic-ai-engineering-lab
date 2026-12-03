# E3.3 Working Memory 与 Context Engineering 实验报告

本报告对应的 E3.3 阶段已完成，E3.1–E3.6 现均已完成。报告中的策略对比来自固定合成数据；当前最终回归为 E3 155 passed、全量 233 passed，不改变本报告实验数据的适用范围。

## 1. 背景

上下文窗口有限。构建上下文时需要权衡近期对话、当前请求、系统约束与历史事实；历史消息仍完整保存在 E3.2 SQLite 中，快照只控制发给模型的内容。

## 2. Token 计数

本实验使用 `ApproximateTokenCounter`，方法标签为 `approximate_character_heuristic`：拉丁字符约每 4 字符折算一个 token，CJK 字符按字符计数，再为消息角色和格式加固定估算开销。它只用于策略比较和预算保护，**不是任何模型的精确 tokenizer**。项目当前未安装 tokenizer 依赖。

## 3–5. 三种策略

- **Last-N**：选择最近 N 条 eligible 消息；工具调用组作为原子单元，若跨过 N 边界会整体保留，因此结果数可能超过 N。系统指令与当前请求单独注入。
- **Token Budget**：先预留系统指令、当前请求和摘要 token，再从最近历史向前装入完整消息组；当前请求无法放入时明确报错。
- **Summary + Recent**：把会话 metadata 中 `e3_summary` 与最近消息及当前请求组合。摘要由注入式 `Summarizer` 生成，不替换数据库中的原始消息。

## 6. 工具调用完整性

assistant 消息 metadata 的 `tool_calls[].id` 与 tool 消息 metadata 的 `tool_call_id` 构成分组依据。只有所有调用结果连续且齐全的组才能选入；孤立 tool 消息或缺结果的调用组会被排除。E1 消息结构确认使用 OpenAI Chat Completions 的 assistant `tool_calls` 和 tool `tool_call_id` 字段；E1 核心代码未修改。E3 持久化时由适配层将这些结构放入 Message metadata。

## 7. Context Builder 架构

```mermaid
flowchart LR
  DB[(SQLite Conversation History)] --> CB[ContextBuilder]
  CB --> CM[ContextManager]
  TC[TokenCounter] --> CM
  STR[Last-N / Token Budget / Summary + Recent] --> CM
  SUM[Injected Summarizer] --> SM[Conversation metadata summary]
  SM --> CB
  CM --> SNAP[Validated ContextSnapshot]
  SNAP --> LLM[LLM-ready messages]
```

ContextSnapshot 复用 E3.1 Schema；token 计数不进入 Schema。摘要写入 conversation metadata，原消息不变。Context Snapshot 的 token 估值、策略、遗漏消息数和计数方法均可检查。

## 8. 实验设置

运行 `python -m experiments.e3_state_memory.evaluate_context`。程序使用临时 SQLite 数据库和固定的中文合成对话，包含 3 个已标注事实、一个工具调用组和当前请求。每种策略重复 200 次，延迟测量包含会话/消息加载和快照构建；p95 使用最近秩索引近似（排序后第 ceil(0.95N) 个观测）。实验在本机 `agentic_lab`、Python 3.11.18 执行，无真实 LLM API 调用。

## 9. 指标定义

- **估算 Token Usage**：近似计数器对最终快照的估算值。
- **Context Retention Rate**：3 个标注事实中，在摘要或所选历史文本中可见的事实比例，不将当前请求本身重复提及的事实算作历史保留。
- **Current Request Preservation**：当前用户请求原文是否完整保留。
- **Tool Sequence Integrity**：选中历史中每个 assistant 调用组是否拥有全部连续 tool 结果。
- **Budget Violation Rate**：估算 token 超过预算的运行比例。
- **Latency**：200 次构建的平均值及最近秩 p95（排序后第 ceil(0.95N) 个观测），单位毫秒。

## 10. 实际结果

| 策略 | 估算 Tokens | 事实保留 | 保留率 | 当前请求 | 工具组完整 | 预算违规 | 平均 ms | p95 ms |
|---|---:|---:|---:|---|---|---:|---:|---:|
| Last-N (N=4) | 65 | 0/3 | 0% | 是 | 是 | 0/200 | 4.214 | 5.847 |
| Token Budget | 135 | 3/3 | 100% | 是 | 是 | 0/200 | 4.285 | 6.070 |
| Summary + Recent (N=4) | 79 | 2/3 | 66.7% | 是 | 是 | 0/200 | 4.200 | 5.737 |

这些数字是该次固定样本的实际程序输出。不同平台、数据库状态、Python 运行时和历史长度会影响延迟；近似 Token 估算不代表实际模型计费 Token。

## 11. 错误分析

Last-N 在本样本中保留了 0/3 项历史事实：当前最近消息由工具调用过程构成，较早的事实超出 N 窗口。Summary + Recent 通过预置摘要保留 2/3 项事实，遗漏预算金额。Token Budget 使用 135/160 估算额度，保留了样本全部事实。摘要是固定输入，不测量摘要模型的事实抽取质量或调用延迟。所有策略均保留当前请求与完整工具组，预算违规为零。

## 12. 局限

- 字符启发式对代码、标点、模型专属分词和混合文本有误差。
- 事实保留采用简单子串匹配，数据集小且人工标注，不是语义理解评测。
- 合成对话和单机微型 SQLite 不代表生产规模；延迟差异很小，不能据此断言策略性能优劣。
- 工具组要求 tool 结果连续出现；复杂交错工具流、拒绝消息和多轮嵌套调用尚未验证。
- Summary + Recent 当前消费已存摘要；真实 LLM 摘要只通过可注入接口支持，未执行 API 测试。

## 13. 后续改进

后续可加入经许可的模型 tokenizer 适配器、更多人工标注历史和事实级摘要评测。E3.4–E3.6 已在后续阶段完成；本报告所述上下文策略结果仍只针对本报告的合成样本，不代表真实 API 或生产表现。语义检索与 Embedding/Vector Search 属于后续 E4 范围。
