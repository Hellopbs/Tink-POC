"""字段审计器测试 + UK Lloyds mock 实测。"""
import json
from pathlib import Path

from src.field_audit import (
    _walk, audit_transactions, audit_income_check, render_markdown,
)


ROOT = Path(__file__).resolve().parents[1]


def test_walk_simple():
    obj = {"a": {"b": "c"}}
    assert _walk(obj, "a.b") == "c"
    assert _walk(obj, "a.x") is None


def test_walk_array_index():
    obj = {"arr": [{"x": 1}, {"x": 2}]}
    assert _walk(obj, "arr[0].x") == 1
    assert _walk(obj, "arr[1].x") == 2
    assert _walk(obj, "arr[5].x") is None


def test_audit_uk_mock_meets_thresholds():
    """UK Lloyds mock 字段覆盖率应能让大部分关键字段达标。"""
    txns = json.loads((ROOT / "mock" / "transactions_uk_lloyds.json").read_text())["transactions"]
    thresholds = json.loads((ROOT / "config" / "audit_thresholds.json").read_text())["UK"]
    summary = audit_transactions(txns, thresholds)
    # dates.booked 与 amount.value 必须 100%
    assert summary["results"]["dates.booked"]["pass"] is True
    assert summary["results"]["amount.value"]["pass"] is True
    # descriptions.original 阈值 0.9，mock 中有 1 条空，12/13 = 0.923 应通过
    assert summary["results"]["descriptions.original"]["rate"] >= 0.9


def test_income_check_audit_salary_identified():
    rep = json.loads((ROOT / "mock" / "income_check_report.json").read_text())
    out = audit_income_check(rep)
    assert out["salary_streams"] >= 1
    assert out["salary_with_stability"] >= 1


def test_emit_audit_report():
    """额外把审计报告写入 results/。"""
    txns = json.loads((ROOT / "mock" / "transactions_uk_lloyds.json").read_text())["transactions"]
    thresholds = json.loads((ROOT / "config" / "audit_thresholds.json").read_text())["UK"]
    summary = audit_transactions(txns, thresholds)
    md = render_markdown("UK", summary)
    (ROOT / "results" / "field_audit_UK_mock.md").write_text(md, encoding="utf-8")

    txns_de = json.loads((ROOT / "mock" / "transactions_de_sparkasse.json").read_text())["transactions"]
    thresholds_de = json.loads((ROOT / "config" / "audit_thresholds.json").read_text())["DE"]
    summary_de = audit_transactions(txns_de, thresholds_de)
    md_de = render_markdown("DE", summary_de)
    (ROOT / "results" / "field_audit_DE_mock.md").write_text(md_de, encoding="utf-8")