"""能良电商 AI 中台 — 类 Claude Code 架构（PocketFlow + Skill 混合方案）。

分层（见开发计划 §3）：
- app.skills    : Skill 加载器（业务可变层入口）
- app.llm       : 统一 LLM 客户端（mock fallback）
- app.nodes      : PocketFlow 节点（Phase 1: SkillRouter/SkillExec/RiskGate...）
- app.tools      : ToolRegistry（Phase 1）
- app.security   : RiskGate 风险矩阵（Phase 1，代码强制层）
- skills/        : skill markdown 文件（业务/运营自助迭代，热加载）
"""

__version__ = "0.1.0"
