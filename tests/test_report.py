from hwagent.report.html import render_report


def test_report_contains_required_sections(tmp_path):
    html = render_report(
        title="测试板",
        verify={"passed": True, "complete": False, "rounds": 1,
                "checks": [{"name": "schema", "status": "pass", "details": []}],
                "findings": [], "repairs": [],
                "metrics": {"cost_cny": 3.0, "area_mm2": 600},
                "unverified": ["ERC (嘉立创EDA)"]},
        board={"board": {"name": "test", "outline": {"width_mm": 30, "height_mm": 20}},
               "instances": {"U1": {"lcsc": "C7707", "mpn": "TLC555QDRG4"}},
               "nets": {"+5V": ["U1.8", "J1.A4B9"]}},
        ledger={"constraints": []},
        bom=[{"ref": "U1", "lcsc": "C7707", "mpn": "TLC555QDRG4",
              "qty": 1, "price_cny": 1.6, "price_source": "estimate"}],
        assumptions=[{"id": "A1", "text": "<script>alert(1)</script>",
                      "impact": "x", "needs_user": True}],
    )
    assert "验证结果矩阵" in html
    assert "假设清单" in html
    assert "未验证项" in html
    assert "C7707" in html
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html
    assert "未执行" in html
