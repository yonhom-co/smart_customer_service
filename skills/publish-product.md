---
name: publish-product
description: 商品上架或下架，需确认后执行（写操作）
tools: [query_data, publish_product]
risk: confirm
domain: flow
---

# 上架/下架流程

## 触发条件
用户要求上架或下架商品。例如"下架 X9-256""把耳机重新上架"。

## 执行步骤
1. 确认商品与操作意图（上架 publish / 下架 unpublish）
2. 调用 `publish_product`（sku + action）
3. 高风险：等待 RiskGate → 人工确认
4. 确认通过 → 执行，返回结果
5. 拒绝 → 告知未操作

## 约束边界
- 上下架为写操作，必须经 RiskGate 确认
- 带电品类下架需确认是否有 CCC 认证问题
- 违规下架商品需先整改
- 操作记审计可追溯
