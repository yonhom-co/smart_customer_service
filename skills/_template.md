---
name: <skill-kebab-name>
description: <一句话说明何时触发本 skill，供 Agent 选择时匹配>
tools: [tool_a, tool_b]   # 引用的代码工具名（ToolRegistry 注册名）
risk: auto                # auto | confirm | audit，与 config.security.risk_levels 对齐
---

# <Skill 标题>

## 触发条件
<什么场景下 Agent 应选本 skill>

## 执行步骤
1. <第一步：调用某工具 / 校验某条件>
2. <第二步>
3. <第 N 步：若为高风险动作，等待 RiskGate → AskHuman 确认>

## 约束边界
- <可做什么>
- <不可做什么；高风险操作必须经人工确认，本 skill 无权跳过>
- <异常情况转人工的兜底>
