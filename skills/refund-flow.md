---
name: refund-flow
description: 售后退款/退货申请：计算退款并创建退款单（写操作，高风险需人工确认）。仅查看订单不退款用 order-query
tools: [query_order, calc_refund, create_refund]
risk: audit
domain: customer
---

# 退款流程

## 触发条件
用户申请退款/退货，需查询订单并发起退款。

## 执行步骤
1. 调用 `query_order` 查询订单详情（金额/状态/签收时间）
2. 调用 `calc_refund` 计算可退款金额
3. 校验退款条件（是否在售后期、商品状态）
4. 调用 `create_refund` 创建退款单（高风险，必须等待 RiskGate → 人工确认）
5. 返回退款单号与预计到账时间（48h 内）

## 约束边界
- 退款创建为高风险操作，必须经代码 RiskGate → 人工确认，本 skill 无权跳过
- 订单不存在或已过售后期 → 告知用户原因，不创建退款
- 异常单转人工客服
