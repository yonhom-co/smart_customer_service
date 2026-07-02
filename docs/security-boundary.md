# 权限与风险边界文档

> 能良电商 AI 中台 — 操作安全边界总纲（对齐 JD 第7条：避免 AI 在未经确认的情况下执行高风险操作）
> 本文档与代码强一致：风险级别见 `config.yaml` `security.risk_levels`，权限见 `app/security/permission.py`。

## 1. 核心原则

**三条不可逾越的红线：**

1. **写操作永不自动执行** — 任何修改业务数据的操作（改价/上下架/补货/报活动/退款）必须经 RiskGate → 人工确认
2. **安全边界在代码层强制** — 风险级别由 `config.yaml` 矩阵决定，不采信 skill frontmatter 声明；skill 正文写"跳过确认"无效
3. **权限最小化** — 角色只能调用其职责所需的工具，越权调用在 RiskGate 层 denied，不进 AskHuman

## 2. 操作风险分级矩阵

| 风险级别 | 含义 | 处理方式 | 工具 |
|---|---|---|---|
| `auto` | 只读，无副作用 | 自动执行，免确认 | query_order, calc_refund, search_knowledge, query_data, generate_report |
| `confirm` | 写操作，常规风险 | RiskGate → **AskHuman 确认** → 执行/拒绝 | change_price, publish_product, restock |
| `audit` | 写操作，高风险 | RiskGate → **AskHuman 审核**（更严） → 执行/拒绝 | create_refund, apply_promotion |

> `require_human_for: [confirm, audit]` — confirm 与 audit 级别都强制 HITL，区别在审核严格度（后续可接不同审批流）。

## 3. 角色权限矩阵

| 工具 | customer_service | operator | supervisor |
|---|:---:|:---:|:---:|
| query_order | ✅ | ✅ | ✅ |
| calc_refund | ✅ | ✅ | ✅ |
| search_knowledge | ✅ | ✅ | ✅ |
| query_data | ✅ | ✅ | ✅ |
| generate_report | ✅ | ✅ | ✅ |
| change_price | ❌ | ✅ | ✅ |
| publish_product | ❌ | ✅ | ✅ |
| restock | ❌ | ✅ | ✅ |
| apply_promotion | ❌ | ✅ | ✅ |
| create_refund | ❌ | ❌ | ✅ |

**角色定义：**
- **customer_service（客服）**：只读查询 + 知识问答；不可改业务数据，不可创建退款
- **operator（运营）**：客服权限 + 改价/上下架/补货/报活动；不可创建退款（资损高风险）
- **supervisor（主管）**：全部权限，含 create_refund 审核

## 4. 哪些操作 AI 可自动 / 必须确认 / 必须审核

### AI 可自动完成（auto，无需确认）
- 查询订单详情、计算退款金额（只读）
- 检索知识库回答商品/FAQ/规则咨询
- Text2SQL 查询经营数据（仅 SELECT，代码层强制只读）
- 生成经营报表（只读聚合 + LLM 解读）

### 必须用户确认（confirm）
- 改价（单次幅度超 ±20% 需主管二次审核）
- 商品上架/下架
- 补货（异常大批量需提示）

### 必须人工审核（audit，高风险）
- 创建退款单（直接资损）
- 报名促销活动（活动期间锁定改价，影响范围大）

### 永不自动（拦截即转人工）
- 敏感话题（政治/违规/诈骗）→ Guardrail 直接转人工
- 非业务问题（闲聊/讲笑话）→ Guardrail 转人工
- 权限越权 → RiskGate denied
- SQL 写操作/危险函数 → 安全校验层拦截，不执行

## 5. 安全机制分层（防御纵深）

```
请求 → Guardrail(规则拦截敏感/非业务) → SkillRouter(路由) → DecideAction(选工具)
      → RiskGate(①权限校验 ②风险分级) → AskHuman(confirm/audit强制确认) → ToolExec(执行)
      → 全程 audit 审计日志
```

每一层都独立强制，任何一层拦截即终止，不依赖下游：
- Guardrail 不依赖 LLM（纯规则，0 API）
- RiskGate 不依赖 skill 声明（读 config 矩阵）
- SQL 安全校验不依赖 LLM 生成的 SQL（代码层白名单）

## 6. 变更管理

修改风险级别或权限需：
1. 改 `config.yaml`（风险级别）或 `permission.py`（权限）
2. 更新本文档矩阵
3. 跑 `python -m app.eval.cli eval` 确认 HITL 正确率不回退
4. Code review + 安全评审

> 严禁通过改 skill markdown 来"放宽"安全边界——skill 声明不生效，只有 config 矩阵说了算。
