# 回滚预案与灰度发布

> 能良电商 AI 中台 — 运维与发布策略

## 1. Feature Flag 机制（运行时开关）

所有能力都可通过 `config.yaml` 的 `feature_flags` 段运行时开关，**不改代码、不发版**：

### 紧急下线（回滚）

```yaml
feature_flags:
  tool_change_price: false      # 禁用改价工具（ToolExec 拒绝执行）
  skill_refund_flow: false      # 下线退款 skill（SkillRouter 不选）
```

- 改完 `config.yaml` 保存即生效（下次请求读取新配置）
- 禁用后用户请求该能力 → 友好提示"功能维护中"，不影响其他能力

### 按角色灰度

```yaml
feature_flags:
  skill_refund_flow:
    supervisor: true            # 主管可用
    operator: false             # 运营暂不开放
    customer_service: false
```

## 2. 回滚预案

### 场景 A：某 skill 出问题（回答错误/流程异常）

1. `config.yaml` 设 `skill_<name>: false` 下线该 skill
2. SkillRouter 不再选它，用户请求走其他 skill 或转人工
3. 排查 skill markdown，修复后重新启用
4. 启用前跑 `python -m app.eval.cli eval` 验证

### 场景 B：某工具出问题（如改价逻辑错误）

1. `config.yaml` 设 `tool_<name>: false` 禁用工具
2. ToolExec 拒绝执行，返回"已禁用"
3. 修复工具代码 + 测试后启用

### 场景 C：LLM 决策质量下降

1. `.env` 临时切 `LLM_PROVIDER=mock`（降级到 mock 模式，仅查询类可用）
2. 或切换 LLM_MODEL 到备用模型
3. 排查 prompt/skill，调优后切回

### 场景 D：数据库/知识库问题

1. SQL 执行失败 → Text2SQL 自愈循环兜底；持续失败转人工
2. 知识库错误 → `python -m app.rag.admin reset` 清空 + 重新 ingest 正确语料
3. 业务库 → 切只读副本（不影响线上写操作）

### 场景 E：整体回滚（最严重）

1. `git revert` 到上一稳定 commit
2. 重启服务
3. 通知业务方，已执行操作看审计日志追溯

## 3. 灰度发布策略

### 按角色灰度（推荐）

新功能先给 supervisor → operator → customer_service 逐步开放：

```yaml
feature_flags:
  skill_new_feature:
    supervisor: true      # 第1批：主管
    operator: false       # 第2批：观察后开放
    customer_service: false
```

### 按比例灰度（后续扩展）

通过 API 网关按 user_id hash 分流（当前未实现，预留）。

## 4. 发布流程

1. **开发** → feature 分支 / main 提交
2. **测试** → `python -m pytest tests/` 全过 + `python -m app.eval.cli eval` 基线不回退
3. **灰度** → feature flag 按角色开放
4. **观察** → `/metrics` 看在线指标，`/trace/{session_id}` 查异常会话
5. **全量** → 全开 feature flag
6. **回滚准备** → 确认 feature flag 关闭路径通畅

## 5. 监控告警（可观测性）

- **审计日志**：`data/local/audit.log`（全量 trace，每行一条 JSON，可 grep/jq）
- **在线指标**：`GET /metrics`（使用率/解决率/人工介入率）
- **会话追溯**：`GET /trace/{session_id}`（单会话全链路事件）
- **健康检查**：`GET /health`（LLM/知识库/DB 状态）

告警阈值建议：
- 人工介入率突增 > 30% → 可能 skill/工具出问题
- 问题解决率 < 70% → 决策质量下降
- Guardrail 拦截率突增 → 流量异常或攻击

## 6. 版本与回滚点

- 每次 main 提交是一个回滚点（`git revert <commit>`）
- 重大发布打 tag：`git tag v0.2.0`
- config.yaml 与代码同提交，保证配置可追溯
