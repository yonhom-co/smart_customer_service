"""报表测试：取数正确性 + 格式 + 工具只读。

mock LLM 解读（省 API），只验取数与格式逻辑。
"""
from app.llm.client import MockLLM
from app.nodes.report import _category_metrics, _daily_metrics, _build_data_text, generate_report


def test_daily_metrics_correct():
    """日报取数与口径一致（销量=已签收订单 qty 之和）。"""
    m = _daily_metrics()
    # 8单已签收，含 qty=2 的单 → SUM(qty)=12
    assert m["销量"] == 12
    assert "退款率" in m
    assert m["毛利"] > 0


def test_daily_metrics_has_low_stock_warning():
    m = _daily_metrics()
    assert isinstance(m["低库存预警"], list)
    # 示例数据中 X9-256@拼多多=90 < 100
    skus = [r[0] for r in m["低库存预警"]]
    assert "X9-256" in skus


def test_category_metrics():
    m = _category_metrics()
    cats = [r[0] for r in m["品类汇总"]]
    assert "手机" in cats
    assert len(m["TOP商品"]) > 0


def test_build_daily_text():
    m = _daily_metrics()
    text = _build_data_text("daily", m)
    assert "销量" in text and "退款率" in text and "毛利" in text


def test_generate_report_daily_with_mock_llm():
    """报表含数据概览 + LLM 解读 + 口径说明。"""
    llm = MockLLM(["经营概览：本月销量稳定，退款率偏高，建议关注。"])
    report = generate_report({"type": "daily"}, llm=llm)
    assert "经营日报" in report
    assert "数据概览" in report
    assert "分析解读" in report
    assert "经营概览" in report       # LLM 解读
    assert "口径说明" in report


def test_generate_report_category():
    llm = MockLLM(["手机品类贡献最大。"])
    report = generate_report({"type": "category"}, llm=llm)
    assert "品类分析报告" in report
    assert "手机" in report


def test_generate_report_unknown_type():
    llm = MockLLM([])
    report = generate_report({"type": "weekly"}, llm=llm)
    assert "未知报表类型" in report


def test_report_tool_registered_readonly():
    """generate_report 注册为 auto（只读免确认）。"""
    from app.security.risk import risk_level_of
    assert risk_level_of("generate_report") == "auto"
