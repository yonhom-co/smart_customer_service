"""CompactHistory 测试：超阈值自动压缩。"""
from app.nodes.compact import CompactHistory, estimate_tokens


def test_compact_triggers_when_over_threshold():
    c = CompactHistory(max_tokens=10, keep_recent=2)
    history = [{"role": "assistant", "content": "x" * 100} for _ in range(10)]
    shared = {"history": history}
    before = len(history)
    c._run(shared)
    assert len(shared["history"]) < before
    assert "上下文已压缩" in shared["history"][1]["content"]


def test_compact_noop_under_threshold():
    c = CompactHistory(max_tokens=100_000, keep_recent=2)
    history = [{"role": "user", "content": "hi"}]
    shared = {"history": history}
    c._run(shared)
    assert len(shared["history"]) == 1            # 未压缩


def test_compact_keeps_recent_tail():
    c = CompactHistory(max_tokens=1, keep_recent=2)
    # 用较长的消息体，使中段被压缩后真正变小（模拟真实长对话）
    history = [{"role": "user", "content": "first"}] + [
        {"role": "assistant", "content": f"step-{i} " + "x" * 200} for i in range(6)
    ]
    shared = {"history": history}
    c._run(shared)
    # 保留 head + summary + 最近 2 条
    assert shared["history"][0]["content"] == "first"
    assert shared["history"][-1]["content"].startswith("step-5")
    assert shared["history"][-2]["content"].startswith("step-4")
    assert estimate_tokens(shared["history"]) < estimate_tokens(history)
