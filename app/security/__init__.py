"""RiskGate：操作风险分级强制层（Phase 1 填充）。

混合方案核心约束：风险级别由 config.security.risk_levels 矩阵强制，
任何 skill 都绕不过——skill 正文写"跳过确认"无效。
"""
