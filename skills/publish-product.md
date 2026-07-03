---
name: publish-product
description: 商品上架或下架，需确认后执行（写操作）
tools: [query_data, publish_product]
risk: confirm
domain: flow
---

# 上架/下架流程

## 触发条件
用户要求上架或下架商品。例如"下架 X9-256""把 X9-256 重新上架""耳机下架"。

## 执行步骤
1. 从用户输入解析 sku 与 action（`publish`=上架 / `unpublish`=下架）：
   - 用户给了 sku（如 X9-256）直接用
   - 用户给了商品名/品类（如"耳机"）→ 先调 `query_data` 查出对应 sku，再操作
   - "下架 X9-256" → sku="X9-256", action="unpublish"
   - "把 X9-256 重新上架" → sku="X9-256", action="publish"
2. **调用 `publish_product({"sku": ..., "action": ...})`**——工具名固定 `publish_product`（不是 update_stock/list_product/下架工具），参数 `sku` + `action`。必须用 `action=tool` 真正发起，**严禁在 reply 文本里「描述」调用或编造结果**。
3. 系统自动转人工确认（RiskGate confirm 级会暂停弹确认卡片）——你无需自行判断是否要确认。
4. 确认通过 → 工具返回"已上架/已下架 X9-256"，据此回复用户；确认拒绝 → 告知未操作。

## 约束边界
- 上下架为写操作，人工确认由代码 RiskGate 强制处理；本 skill 直接调 `publish_product`，不自行拒绝
- 带电品类下架需在回复中提示确认 CCC 认证问题
- 违规下架商品需先整改
- 操作记审计可追溯
