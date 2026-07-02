"""Feature Flag：运行时开关，支持灰度发布与紧急回滚。

用途：
- 紧急下线某 skill/工具（不改代码，改配置即生效）
- 灰度：按比例/角色启用新功能
- 回滚：禁用出问题的能力

配置在 config.yaml 的 feature_flags 段；get_flag() 运行时读取（支持热更新）。
"""
from __future__ import annotations

from app.config import load_config


def get_flag(name: str, default: bool = True) -> bool:
    """读 feature flag。默认 True（启用），可显式关闭。"""
    flags = load_config().get("feature_flags") or {}
    val = flags.get(name, default)
    if isinstance(val, bool):
        return val
    return bool(val)


def flag_for_role(name: str, role: str, default: bool = True) -> bool:
    """按角色灰度：flag 值可为 bool 或 {role: bool}。

    config 示例：
      feature_flags:
        new_refund_flow:
          supervisor: true
          operator: false      # 仅主管灰度
    """
    flags = load_config().get("feature_flags", {})
    val = flags.get(name, default)
    if isinstance(val, dict):
        return val.get(role, default)
    return bool(val) if isinstance(val, bool) else default


def is_tool_enabled(tool: str) -> bool:
    """工具级开关：tool_<name> 关闭即禁用。RiskGate/ToolExec 可调用此判断。"""
    return get_flag(f"tool_{tool}", default=True)


def is_skill_enabled(skill: str) -> bool:
    """skill 级开关：关闭即从索引排除（SkillRouter 不选）。"""
    return get_flag(f"skill_{skill}", default=True)
