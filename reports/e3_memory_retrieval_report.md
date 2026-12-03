# E3.5 记忆检索实验报告

本报告记录 E3.5 已完成阶段的检索实验；E3.1–E3.6 现均已完成。检索指标来自固定人工标注合成数据，不代表生产检索质量；最终封板回归为 E3 155 passed、全量 233 passed。

## 问题背景与方案

E3.5 在现有 SQLite 数据库增加版本 2 migration，创建 FTS5 trigram 虚拟表 `memories_fts` 和事务触发器。migration 001 未修改。触发器同步新增、内容/状态更新和物理删除；版本 1 数据库在升级时回填现有非删除记忆。FTS 虚拟表仅作索引，元数据与生命周期过滤始终读取业务表 `memories`。

## BM25 与检索接口

`MemoryRetriever.retrieve()` 使用 FTS5 `bm25()` 相关性排名。SQLite BM25 返回值通常为负，排序越靠前（数值越小/越负）越相关；它不是 0–1 相似度百分比。结果提供 Memory ID、内容、Scope、类型、置信度、BM25 分数、来源和创建时间，并报告本地检索耗时。

用户查询文本被提取并引用为 FTS phrase，避免查询文本被解释为 FTS 运算符。词项通过 OR 组合。少于三字符的查询无法形成 trigram，退回字面 `instr()` 检索，分数为 `None`。空查询返回空结果；负 Top-K 和缺少 Scope ID 均拒绝。

Scope Type/ID 和 Memory Type 由参数化 SQL 过滤。默认只返回 ACTIVE 且未过期记忆；`include_archived=True` 显式纳入归档项，DELETED 始终排除。Scope 类型指定时必须同时给出 Scope ID。

## 评估数据集与指标

可复现实验命令：`python -m experiments.e3_state_memory.evaluate_retrieval`。固定合成数据集有 10 条记忆，覆盖用户偏好、项目背景、任务事实、决策、相似干扰项、冲突决策、跨 Scope 相同内容、归档和过期记忆；4 条标注查询分别对应用户、项目、任务和决策 Scope。每条查询限定 Scope，top K=3，每条查询重复 50 次测量延迟。数据库是临时文件，不是真实用户数据。

- **Precision@K**：前 K 位相关记忆数 / K；即使结果少于 K 仍以 K 为分母。
- **Recall@K**：前 K 位找回的 Ground Truth 数 / Ground Truth 总数。
- **MRR**：第一个相关结果排名倒数。
- **NDCG@K**：按排名折扣的相关性增益与理想排序增益之比。
- **Scope Leakage Rate**：限定 Scope 查询结果中，落到其他 Scope 的条目比例。
- **Latency**：单次检索耗时；报告 p50、p95 与均值。

## 实际运行结果

| 指标 | 本次结果 |
|---|---:|
| 数据条目 / 标注查询 | 10 / 4 |
| Precision@3（宏平均） | 0.333 |
| Recall@3（宏平均） | 1.000 |
| MRR（宏平均） | 1.000 |
| NDCG@3（宏平均） | 1.000 |
| Scope Leakage Rate | 0 / 6 = 0% |
| 检索延迟 p50 / p95 | 6.699 / 9.310 ms |
| 均值 / 延迟样本数 | 6.709 ms / 200 |

数值来自实际运行的 benchmark 脚本。P@3 偏低的原因是返回数少于 K，而定义仍以 3 为分母；查询返回的相关条目排名第一。Scope Leakage 为零说明本样本的 SQL 过滤行为符合预期，并不证明任意生产数据或所有身份配置均无泄漏。

## 错误分析与局限

trigram 适合中文连续片段与英文子串，但不是中文分词器或语义检索。OR 关键词召回可带来相似干扰项；本数据集刻意包含此类项。只有 4 条查询，宏平均指标方差很大，Ground Truth 手工制定，不能泛化到真实用户语料。短查询退化为大小写不敏感字面子串，无法计算 BM25。FTS5 BM25 对语义同义表达没有理解能力；Embedding/Vector Search 留待 E4 RAG。

## 后续改进

扩展真实脱敏语料和标注查询，分开评估 Scope 过滤与相关性质量；研究中文 tokenizer/FTS 自定义分词方案；E4 可增加向量召回并比较混合检索，而不改变本阶段 BM25 分数语义。
