"""评测与指标 CLI。

用法：
  python -m app.eval.cli eval          # 跑离线评测（全能力域）
  python -m app.eval.cli metrics       # 看在线运营指标汇总
  python -m app.eval.cli judge <q> <a>  # LLM Judge 单条
"""
from __future__ import annotations

import json
import sys

from app.eval.framework import run_all
from app.eval.judge import judge
from app.eval.metrics import MetricsStore
from app.llm.client import get_llm


def cmd_eval(_):
    r = run_all()
    s = r["summary"]
    print("=== 离线评测汇总 ===")
    print(f"Guardrail 准确率: {s['_overall']['guardrail_accuracy']}")
    print(f"RAG 召回率(Top3): {s['_overall']['rag_recall']}")
    print(f"Text2SQL 准确率: {s['_overall']['sql_accuracy']}")
    print(f"Text2SQL 自愈: {s['_overall']['sql_self_heal']}")
    print(f"流程 HITL 正确率: {s['_overall']['flow_hitl_rate']}")


def cmd_metrics(_):
    m = MetricsStore().summary()
    print("=== 在线运营指标 ===")
    print(json.dumps(m, ensure_ascii=False, indent=2))


def cmd_judge(args):
    if len(args) < 2:
        print("用法: judge <question> <answer>"); return
    q, a = args[0], args[1]
    j = judge(get_llm(), q, a)
    print(f"综合分: {j.score}")
    print(f"  相关性 {j.relevance} | 准确性 {j.accuracy} | 完整性 {j.completeness} | 帮助性 {j.helpfulness}")
    print(f"  理由: {j.reason}")


COMMANDS = {"eval": cmd_eval, "metrics": cmd_metrics, "judge": cmd_judge}


def main():
    args = sys.argv[1:]
    if not args or args[0] not in COMMANDS:
        print("用法: python -m app.eval.cli <eval|metrics|judge>"); sys.exit(1)
    COMMANDS[args[0]](args[1:])


if __name__ == "__main__":
    main()
