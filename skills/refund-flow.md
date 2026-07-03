---
name: refund-flow
description: 售后退款/退货申请：计算退款并创建退款单（写操作，高风险需人工确认）。仅查看订单不退款用 order-query
tools: [query_order, calc_refund, create_refund]
risk: audit
domain: customer
---

# 退款流程

## 触发条件
用户申请退款/退货。例如"帮我把O20260608003退了""O20260612005 退货""把 O20260628011 退了"。

## 执行步骤
1. **调用 `calc_refund({"order_id": "<订单号>"})`**——它读订单并校验退款条件（已签收/未退款/售后期内），返回可退金额或不可退原因。工具名固定 `calc_refund`（不是 get_refund/process_refund），参数 `order_id`。
   - "帮我把O20260608003退了" → `calc_refund({"order_id": "O20260608003"})`
   - 必须用 `action=tool` 真正发起，**严禁在 reply 文本里「描述」调用或编造结果/单号**。
2. 若 `calc_refund` 返回不可退原因（如"仅已签收订单可退""已过售后期"）→ 如实告知用户，不创建退款，结束。
3. 若可退 → **调用 `create_refund({"order_id": "<订单号>"})`** 创建退款单（高风险，RiskGate audit 级会自动暂停弹确认卡片，你无需自行判断是否要确认）。
4. 确认通过 → 返回退款单号与预计到账时间（48h 内）；确认拒绝 → 告知未创建退款。

## 约束边界
- 退款创建为高风险操作，必须经代码 RiskGate → 人工确认，本 skill 无权跳过
- 工具调用必须用 `action=tool` 真实发起，严禁在 reply 文本里「描述」调用或编造退款单号
- 订单不存在或已过售后期 → 告知用户原因，不创建退款
- 异常单转人工客服
