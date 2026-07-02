---
name: report
description: 生成经营报表（日报/品类分析），多指标聚合 + LLM 解读
tools: [generate_report]
risk: auto
domain: data
---

# 报表生成流程

## 触发条件
用户要经营报表：日报（今日经营概览）、品类分析（各品类占比/TOP商品）。
例如"出一份经营日报""分析下各品类表现""品类分析报告"。

## 执行步骤
1. 识别报表类型：
   - 日报 → `generate_report` type=daily（销量/销售额/退款率/毛利/库存预警）
   - 品类分析 → `generate_report` type=category（各品类销量/销售额/毛利、TOP商品）
2. 调用 `generate_report`，返回 Markdown 报表（含数据概览 + LLM 分析解读 + 口径说明）
3. 将报表呈现给用户，必要时补充说明

## 约束边界
- 只读聚合，无写操作，无需人工确认
- 报表基于确定取数（不走 Text2SQL，口径固定），结果含数据来源与口径说明
- 涉及具体单据操作（退款/改价）转对应流程 skill
