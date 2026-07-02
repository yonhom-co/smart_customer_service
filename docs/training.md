# 培训文档 — 业务/运营/客服

> 能良电商 AI 中台 — 各角色使用指南

## 业务方：怎么用 AI 中台

直接用自然语言对话，AI 自动路由到对应能力：

- **查数据**："本月手机销量多少""各平台库存""退款率"
- **出报表**："出一份经营日报""品类分析报告"
- **查知识**："手机激活能退货吗""耳机续航多久""改价规则"
- **改价/补货**："把 X9-256 改成 3799""给天猫补 200 件 X9-256"

> 写操作（改价/补货/退款）会要求你确认，确认后才执行。

## 运营：怎么加/改 skill

skill 是 markdown 文件，放 `skills/` 目录即生效，**零代码**。

### 加新 skill

1. 复制 `skills/_template.md`
2. 填 frontmatter（name/description/tools/risk/domain）+ 编号步骤
3. 保存到 `skills/`，重启或热加载即生效

```markdown
---
name: my-new-skill
description: 何时触发本 skill
tools: [query_data]          # 引用的代码工具
risk: auto                    # auto/confirm/audit
domain: data                  # customer/data/flow
---
# 流程标题
1. 步骤一
2. 步骤二
```

### 改 skill

直接编辑 `.md` 文件，下次对话即用新版。

### skill 级别（risk）

- `auto`：只读，自动执行（查询/检索/报表）
- `confirm`：写操作，需用户确认（改价/补货）
- `audit`：高风险，需审核（退款/报活动）

> **注意**：risk 只能声明，真正生效的是 `config.yaml` 的风险矩阵。skill 写"跳过确认"无效。

### 紧急下线 skill

`config.yaml` 加 `feature_flags: skill_<name>: false`，立即下线。

## 客服：HITL 与转人工

### 何时 AI 会转人工给你

- Guardrail 拦截：敏感话题/非业务问题 → 直接转人工
- 高风险确认：改价/退款等写操作 → 推送给你确认（approve/reject）
- 查询失败：SQL 错误/知识库无答案 → 转人工

### 确认操作

收到确认请求时：
- 看工具名 + 参数（如 `change_price(sku=X9-256, new_price=3799)`）
- 核对业务合理性
- 批准（approved）→ 执行
- 拒绝（rejected）→ 不执行

### 权限

| 角色 | 能做 | 不能做 |
|---|---|---|
| customer_service | 查询/知识问答 | 改价/补货/退款 |
| operator | + 改价/补货/上下架/报活动 | 创建退款 |
| supervisor | 全部（含退款审核） | - |

## 运维：监控与回滚

### 看指标

- `GET /metrics` — 使用率/解决率/人工介入率
- `GET /health` — 系统健康
- `GET /trace/{session_id}` — 查异常会话

### 告警

- 人工介入率 > 30% → 排查 skill/工具
- 解决率 < 70% → 决策质量下降
- Guardrail 拦截率突增 → 流量异常

### 回滚

改 `config.yaml` 的 `feature_flags`：
- 下线 skill：`skill_<name>: false`
- 禁用工具：`tool_<name>: false`
- 整体回滚：`git revert <commit>`

详见 `docs/rollback-and-release.md`。
