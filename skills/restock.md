---
name: restock
description: 商品补货增加库存，需确认后执行（写操作）
tools: [query_data, restock]
risk: confirm
domain: flow
---

# 补货流程

## 触发条件
用户要求补货。例如"给 X9-256 天猫补 200 件""耳机库存不够了补点"。

## 执行步骤
1. 先查当前库存（query_data 或确认 sku/platform/现库存）
2. 调用 `restock`（sku + platform + qty）
3. 高风险：等待 RiskGate → 人工确认
4. 确认通过 → 执行补货，返回新旧库存
5. 拒绝 → 告知未补货

## 约束边界
- 补货为写操作，必须经 RiskGate 确认
- 库存为 0 或缺记录时需先确认商品存在
- 补货数量异常大（如 >1000）需提示
- 操作记审计可追溯
