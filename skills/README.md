# Skills 目录 — 业务可变层

本目录承载**业务可变能力**：客服流程、退款规则、改价规则、活动话术等，以 **markdown 文件**落地。

## 混合方案定位

- **业务/运营可自助迭代**：在 `skills/` 丢一个 `.md` 即新增能力，零代码改动。
- **加功能 = 加文件**：重启或热加载后，`SkillRouter` 自动纳入新 skill。
- **安全边界不在此层**：`risk` 字段仅供参考，真实风险级别由 `app/security/RiskGate` 代码强制，skill 无权跳过。

## 编写规范

### 文件命名
- `<name>.md`，name 用 kebab-case，与 frontmatter `name` 一致。
- `_` 前缀文件（如 `_template.md`）视为模板，**不纳入** skill 索引。

### Frontmatter（必须）

| 字段 | 类型 | 说明 |
|---|---|---|
| `name` | string | skill 唯一标识（kebab-case） |
| `description` | string | 一句话说明何时触发，供 Agent 选择匹配 |
| `tools` | list | 引用的代码工具名（`ToolRegistry` 注册名） |
| `risk` | string | `auto` / `confirm` / `audit`，与 `config.security` 对齐 |

### 正文
- 用编号步骤（1. 2. 3.），清晰可执行。
- 高风险动作显式标注"等待人工确认"。
- 命中时正文才加载进上下文（按需加载，省 token）。

## 示例

```markdown
---
name: refund-flow
description: 处理售后退款申请，金额>500需主管审核
tools: [query_order, calc_refund, create_refund]
risk: audit
---

# 退款流程
1. 调 query_order 取订单详情
2. 校验退款条件（售后期、商品状态）
3. 金额 > 500 → 等待 RiskGate → AskHuman 请主管确认
4. 确认通过 → create_refund，否则告知原因
5. 返回退款单号 + 预计到账时间

## 约束
- 退款一律走代码 RiskGate，本 skill 无权跳过确认
- 异常单转人工客服
```

> 真实示例 skill（`refund-flow.md` / `customer-service-greet.md`）在 **Phase 1** 内核阶段落地。
