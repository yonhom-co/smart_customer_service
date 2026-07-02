"""LLM-as-Judge：自动评估回答质量。

评估维度：
- relevance  相关性（是否切题）1-5
- accuracy   准确性（事实是否正确）1-5
- completeness 完整性（是否完整回答）1-5
- helpfulness 帮助性（是否对用户有用）1-5

输出结构化评分 + 理由。可对单条或多条评测。
与人工标注一致性：取样本让 LLM 与人工评分对比，算相关系数。
"""
from __future__ import annotations

from dataclasses import dataclass

from app.llm.client import LLMClient


@dataclass
class Judgment:
    relevance: int
    accuracy: int
    completeness: int
    helpfulness: int
    reason: str

    @property
    def score(self) -> float:
        """综合分（各维度均值）。"""
        return round((self.relevance + self.accuracy + self.completeness + self.helpfulness) / 4, 2)


JUDGE_SYSTEM = """你是能良电商AI中台的回答质量评估员。对 AI 回答打分（1-5 分）。

评估维度：
- relevance   相关性：回答是否切题、针对用户问题
- accuracy    准确性：事实/数据是否正确、有无编造
- completeness 完整性：是否完整回答了问题
- helpfulness 帮助性：对用户是否有用、是否可执行

返回 JSON: {"relevance":1-5,"accuracy":1-5,"completeness":1-5,"helpfulness":1-5,"reason":"简短理由"}
"""


def judge(llm: LLMClient, question: str, answer: str, context: str = "") -> Judgment:
    """评估单条回答。context 为参考知识（可选，提升准确性判断）。"""
    user = f"用户问题: {question}\n\nAI回答: {answer}"
    if context:
        user += f"\n\n参考知识: {context}"
    msgs = [{"role": "system", "content": JUDGE_SYSTEM},
            {"role": "user", "content": user}]
    result = llm.chat_json(msgs)
    return Judgment(
        relevance=int(result.get("relevance", 0)),
        accuracy=int(result.get("accuracy", 0)),
        completeness=int(result.get("completeness", 0)),
        helpfulness=int(result.get("helpfulness", 0)),
        reason=result.get("reason", ""),
    )


def judge_batch(llm: LLMClient, cases: list[dict]) -> list[dict]:
    """批量评估。cases: [{question, answer, context?}]。"""
    results = []
    for c in cases:
        j = judge(llm, c["question"], c["answer"], c.get("context", ""))
        results.append({
            "question": c["question"], "answer": c["answer"],
            "score": j.score, "judgment": j.__dict__ | {"score": j.score},
        })
    return results


def consistency_with_human(llm_judgments: list[float], human_scores: list[float]) -> float:
    """LLM 评分与人工评分一致性（皮尔逊相关系数）。

    高一致性（>0.7）说明 LLM Judge 可信，可替代部分人工标注。
    """
    n = len(llm_judgments)
    if n != len(human_scores) or n < 2:
        return 0.0
    mx, my = sum(llm_judgments) / n, sum(human_scores) / n
    num = sum((x - mx) * (y - my) for x, y in zip(llm_judgments, human_scores))
    dx = sum((x - mx) ** 2 for x in llm_judgments) ** 0.5
    dy = sum((y - my) ** 2 for y in human_scores) ** 0.5
    return round(num / (dx * dy), 3) if dx and dy else 0.0
