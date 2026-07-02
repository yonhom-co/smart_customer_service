"""PocketFlow 节点（Phase 1 填充）。

预期节点（混合方案）：
- SkillRouter / SkillExec : skill 双节点（业务可变层）
- DecideAction / CompactHistory : Agent Loop 引擎（稳定层）
- RiskGate / AskHuman : 安全强制层
- 各业务工具节点（query_order / create_refund ...）
"""
