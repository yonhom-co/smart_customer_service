---
name: restock
description: 商品补货增加库存，需确认后执行（写操作）
tools: [query_data, restock]
risk: confirm
domain: flow
---

# 补货流程

## 触发条件
用户要求补货。例如"给 X9-256 天猫补 200 件""X9-256 京东补 50""耳机库存不够了补点"。

## 执行步骤
1. 从用户输入解析 sku、platform、qty：
   - 用户给了 sku（如 X9-256）直接用
   - 用户给了商品名/品类（如"耳机"）→ 先调 `query_data` 查出对应 sku，再补货
   - "给 X9-256 天猫补 200 件" → sku="X9-256", platform="天猫", qty=200
2. **调用 `restock({"sku": ..., "platform": ..., "qty": ...})`**——工具名固定 `restock`（不是 add_stock/replenish/补货工具），参数 `sku` + `platform` + `qty`。必须用 `action=tool` 真正发起，**严禁在 reply 文本里「描述」调用或编造结果**。
3. 系统自动转人工确认（RiskGate confirm 级会暂停弹确认卡片）——你无需自行判断是否要确认。
4. 确认通过 → 工具返回新旧库存，据此回复用户；确认拒绝 → 告知未补货。

## 约束边界
- 补货为写操作，人工确认由代码 RiskGate 强制处理；本 skill 直接调 `restock`，不自行拒绝
- 商品/库存记录不存在时工具会返回相应提示，据此告知用户
- 补货数量异常大（如 >1000）需在回复中提示
- 操作记审计可追溯
