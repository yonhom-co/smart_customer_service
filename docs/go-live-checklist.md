# 上线 Checklist

> 能良电商 AI 中台 — 上线前检查清单

## 安全 ✅

- [ ] `config.yaml` 风险矩阵核对：所有写操作 confirm/audit，只读 auto
- [ ] `permission.py` 角色权限核对：越权调用被 denied
- [ ] SQL 安全校验：写操作/危险函数/非白名单表 100% 拦截
- [ ] Guardrail：敏感话题/非业务拦截转人工
- [ ] `.env` 不入库，密钥不泄露；`.env.example` 字段齐全
- [ ] LLM API Key 权限最小化（仅调用必需模型）
- [ ] 审计日志开启：`data/local/audit.log` 可写
- [ ] 风险边界文档 `docs/security-boundary.md` 与代码一致

## 功能 ✅

- [ ] `python -m pytest tests/` 全部通过
- [ ] `python -m app.eval.cli eval` 基线不回退（Guardrail/RAG/SQL/HITL 全 1.0）
- [ ] 知识库已入库：`python -m app.rag.admin ingest`，chunks 数合理
- [ ] 数据库初始化：`python -m app.sql.schema`
- [ ] 示例 skill 全部加载：`GET /skills` 返回预期数量
- [ ] 各能力域真实 LLM 验证通过（客服/数据/流程/报表）
- [ ] SSE 流式 `/chat` 端点正常

## 性能与容量 ✅

- [ ] LLM 离线模式开启（`HF_HUB_OFFLINE`），避免每次检索联网
- [ ] bge 模型已下载，无需运行时下载
- [ ] 数据库只读副本就绪（真实环境）
- [ ] 长对话上下文压缩生效（CompactHistory 阈值合理）
- [ ] 防 LLM 重复调用生效（不空转浪费 API）

## 可观测性 ✅

- [ ] `GET /health` 返回 LLM/知识库/DB 状态
- [ ] `GET /metrics` 在线指标可观测
- [ ] `GET /trace/{session_id}` 会话追溯可用
- [ ] 审计日志落盘，可 grep 查询
- [ ] 请求日志中间件记录耗时

## 回滚与灰度 ✅

- [ ] Feature flag 机制可用：紧急下线某 skill/工具
- [ ] 回滚预案文档 `docs/rollback-and-release.md` 团队已读
- [ ] 至少演练一次紧急下线（`skill_xxx: false` 验证生效）
- [ ] LLM 降级路径通畅（切 mock 模式）
- [ ] git 回滚点确认（`git revert` 路径）

## 文档与培训 ✅

- [ ] 业务方培训：如何用自然语言查询/生成报表
- [ ] 运营培训：如何编写/修改 skill（`skills/README.md`）
- [ ] 客服培训：何时转人工、HITL 确认流程
- [ ] 运维培训：feature flag / 回滚 / 监控告警
- [ ] 应急联系人 + 值班排期

## 上线后 ✅

- [ ] 灰度先开 supervisor，观察 1 天
- [ ] 看 `/metrics` 人工介入率/解决率在正常区间
- [ ] 抽查 `/trace` 异常会话，确认无系统性问题
- [ ] 逐步开放 operator → customer_service
- [ ] 收集反馈，迭代 skill 与知识库
