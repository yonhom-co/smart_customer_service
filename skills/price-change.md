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
1. 从用户输入解析 sku 与 new_price：
   - 用户给了 sku（如 X9-256）直接用
   - 用户给了商品名/品类（如"耳机"）→ 先调 `query_data` 查出对应 sku，再改价
   - "把 X9-256 改成 3799" → sku="X9-256", new_price=3799
2. **直接调用 `change_price({"sku": ..., "new_price": ...})`，不要拒绝、不要先向用户请示"是否确定"**
3. 系统自动转人工确认（RiskGate confirm 级会暂停并弹确认卡片）——你无需自行判断是否要确认
4. 确认通过 → 工具返回 "已改价 X9-256: 旧价 → 新价"，据此回复用户
5. 确认拒绝 → 告知用户未改价

## 约束边界
- 改价是写操作，人工确认由代码 RiskGate 强制处理；本 skill 直接调 `change_price`，不自行拒绝
- 改价幅度超过 ±20% 需在回复中提示风险（业务规则）
- 商品不存在时 `change_price` 返回"商品 X 不存在"，据此告知用户
- 改价确认与拒绝都记审计，可追溯
