# E3.4 长期记忆管理实验报告

本报告记录 E3.4 已完成阶段的实验设计和阶段性结果；E3.1–E3.6 现均已完成。阶段测试数字是历史快照，最终封板回归为 E3 155 passed、全量 233 passed。

## 问题背景

会话历史适合保存原文，但跨会话使用需要抽取稳定偏好、项目背景、任务事实与决策。抽取结果可能重复、冲突或缺少来源，因此必须将候选与正式记忆区分，并由 Python Schema、来源校验和数据库事务决定是否持久化。

## 设计与架构

```mermaid
flowchart LR
  MSG[Conversation Messages] --> EX[MemoryExtractor]
  EX --> CAND[MemoryCandidate + Source]
  CAND --> VAL[Schema / Scope / Source / Expiry Validation]
  VAL --> DEDUP[Duplicate / Similar / Conflict Classification]
  DEDUP -->|Exact duplicate| SRC[Append provenance]
  DEDUP -->|Independent or similar| SAVE[Transactional save]
  DEDUP -->|Potential conflict| REVIEW[Explicit review resolution]
  SAVE --> DB[(memories + memory_sources)]
  REVIEW --> DB
```

`MemoryExtractor` 是可注入 Protocol。内置规则提取器只接受用户明确表述；助手消息必须有 `user_confirmed_memory=true` 标记。它识别偏好、事实、项目背景、任务背景和决策，不把一般聊天或推断自动写入数据库。另提供依赖注入式 `LLMMemoryExtractor` 适配器，要求结构化 JSON 和原消息 ID 引用；候选结构同时携带 `Memory` 和 `MemorySource`，提取器都不会自动写库。自动测试采用 Mock，未调用真实 API。

`MemoryManager.validate_memory()` 重新验证 Pydantic 模型、非空内容、Scope ID、置信度/元数据、过期时间和来源 Message。来源必须真实存在且属于声明的 Conversation；Conversation Scope ID 必须与来源 Conversation 一致。失败抛出 `MemoryValidationError`，不写入。

## 去重、冲突与更新

- **Duplicate**：同 Scope、同 Type，经 NFKC、casefold 和空白归一后内容完全相同。复用原 Memory，并在事务中幂等追加来源。
- **Similar**：同 Scope/Type 的词项 Jaccard 达阈值。不会覆盖原记忆，候选独立保存并返回相似匹配信息。
- **Potential Conflict**：显式 `conflict_key` 相同，或同 Scope 的已有 USER_PREFERENCE。默认返回 `needs_review`，不持久化候选；调用方显式选择 `update_existing` 或 `keep_both`。
- **Independent**：没有上述匹配时作为独立 Memory 保存。

更新保留既有来源，并把先前内容及时间写入 `metadata.previous_values`；新来源与新置信度在同一事务提交。相同文本处于不同 Scope 时不会合并。SQLite `BEGIN IMMEDIATE` 序列化更新写入。

## 数据结构与生命周期

E3.2 的 `memories` 与 `memory_sources` 表继续保存正式内容与来源；本阶段没有新增业务表。ACTIVE、ARCHIVED、DELETED 使用现有状态。归档可恢复；过期 Memory 不可新保存或恢复，且检索默认排除过期项。逻辑删除保留记忆和来源用于审计，物理删除通过外键级联清除来源。

## 测试设置与实际验证

自动化测试使用 pytest 临时 SQLite 文件、确定性规则提取和 Mock/构造候选，不调用真实 LLM API。覆盖候选分类、来源校验、重复来源合并、相似项独立保存、冲突人工解决与来源保留、并发重复保存、并发更新、更新历史、过期拒绝、归档恢复、逻辑删除及失败事务回滚。Batch 2 最终 E3 测试为 **129 passed**，全项目 **207 passed**，失败与跳过均为 0。

## 错误案例与局限

规则提取只识别有限的中文/英文显式短语，召回率有限。相似度是词项 Jaccard，不能理解语义同义词。冲突需要稳定的 `conflict_key` 或用户偏好类型线索；系统不会推测并静默合并。项目和任务 Scope ID 目前做非空校验，没有外部 Project/Task 主表可供外键验证。摘要抽取和真实 LLM 提取未在本报告做线上评估。

## 后续方向

E3.6 已将 MemoryManager 接入 Agent Runtime，并由调用方显式授予 USER、PROJECT、TASK Scope；本项目尚无用户身份认证服务或冲突审核 UI。后续可研究置信度校准与记忆保留策略。向量语义检索留给 E4 RAG。
