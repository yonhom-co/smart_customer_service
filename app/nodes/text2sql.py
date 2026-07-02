"""Text2SQL 节点：自然语言 → SQL（仅 SELECT）+ 自愈循环。

自愈循环：生成 SQL → 校验+执行 → 若失败，把错误信息反馈给 LLM 修正 → 重试（最多 max_rounds 轮）。
省 API 流量：校验在本地（不调 LLM），仅生成/修正环节调 LLM。
"""
from __future__ import annotations

import re

from pocketflow import Node

from app.audit import audit
from app.llm.client import LLMClient
from app.sql.catalog import schema_prompt
from app.sql.executor import QueryResult, execute_query


def _extract_sql(text: str) -> str:
    """从 LLM 输出提取 SQL（兼容 ```sql 代码块）。"""
    t = text.strip()
    if "```" in t:
        m = re.search(r"```(?:sql)?\s*(.*?)```", t, re.S)
        if m:
            t = m.group(1).strip()
    # 取第一个 SELECT/WITH 到末尾或分号
    m = re.search(r"((?:SELECT|WITH)\b.*)", t, re.I | re.S)
    return (m.group(1) if m else t).rstrip(";").strip()


def generate_sql(llm: LLMClient, question: str, history: list | None = None) -> str:
    """让 LLM 生成 SQL（单次调用）。history 含历史错误用于修正。"""
    system = schema_prompt() + "\n\n只输出 SQL 语句，不要解释，不要 markdown 代码块。"
    msgs = [{"role": "system", "content": system}]
    if history:
        for h in history:
            msgs.append({"role": "assistant", "content": h["sql"]})
            msgs.append({"role": "user", "content": h["feedback"]})
    msgs.append({"role": "user", "content": question})
    return _extract_sql(llm.chat(msgs))


def text2sql(llm: LLMClient, question: str, max_rounds: int = 2) -> QueryResult:
    """完整自愈循环：生成→执行→失败则修正→重试。返回最终结果。"""
    history: list[dict] = []
    result: QueryResult | None = None
    for round_i in range(max_rounds + 1):
        sql = generate_sql(llm, question, history)
        result = execute_query(sql)
        if result.ok:
            audit({"event": "text2sql"}, "text2sql_success", question=question[:50],
                  round=round_i, rows=result.row_count)
            return result
        # 失败：记录反馈，进入修正轮
        history.append({"sql": sql, "feedback": f"该 SQL 执行失败：{result.error}。请修正后重新输出 SQL。"})
        audit({"event": "text2sql"}, "text2sql_retry", question=question[:50],
              round=round_i, error=result.error, sql=sql[:80])
    return result  # 最后一轮仍失败


class Text2SQLNode(Node):
    """PocketFlow 节点：shared['data_query'] → SQL → 执行 → shared['data_result']。"""

    def __init__(self, llm: LLMClient, max_rounds: int = 2, max_retries: int = 1, wait: int = 0):
        super().__init__(max_retries, wait)
        self.llm = llm
        self.max_rounds = max_rounds

    def prep(self, shared):
        return shared.get("data_query") or shared.get("user_input", "")

    def exec(self, question):
        return text2sql(self.llm, question, max_rounds=self.max_rounds)

    def post(self, shared, question, result: QueryResult):
        shared["data_result"] = result.to_text()
        shared["data_sql"] = result.sql
        shared["data_ok"] = result.ok
        audit(shared, "data_query", question=question[:50], ok=result.ok, rows=result.row_count)
        return "default"
