---
name: price-change
description: 修改商品售价，需确认后执行（高风险写操作）
tools: [query_data, change_price]
risk: confirm
domain: flow
---

# 改价流程

## 触发条件
用户要求修改某商品价格。例如"把 X9-256 改成 3799""耳机降价到 799"。

## 执行步骤
1. 先用 `query_data` 或确认商品当前价格（避免改错商品）
2. 调用 `change_price`（sku + new_price）
3. 高风险：等待 RiskGate → 人工确认（confirm 级）
4. 确认通过 → 执行改价，返回新旧价格对比
5. 确认拒绝 → 告知用户未改价

## 约束边界
- 改价为写操作，必须经代码 RiskGate 强制确认，本 skill 无权跳过
- 改价幅度超过 ±20% 需提示风险（业务规则）
- 活动期间商品改价会被锁定，需先确认是否在活动中
- 改价确认与拒绝都记审计，可追溯
