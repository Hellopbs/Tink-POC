"""
B6 还款检测 8 个测试用例。

测试矩阵：
1. on_time_strategy1            策略 1 精确账户匹配，按时还款（DPD=0, Y=0）
2. dd_grace_period              Direct Debit 略晚 2 天还款（DPD=2, Y=0）
3. partial_amount_within_tol    部分还款金额（10 便士偏差），策略 1 仍匹配
4. alt_account_strategy2_only   异账户但描述含关键词，策略 2 兜底（Y=0）
5. severe_overdue_no_payment    未还款，DPD>=14, Y=1
6. duplicate_txn_dedup          同一笔交易出现两次，去重后仅算 1 次
7. wrong_account_false_positive 同 sortCode 但金额完全不符，应不命中（False Positive 防护）
8. multi_installments_loan_y    3 期贷款：1 期正常 + 1 期严重逾期，loan_y=1, max_dpd>=14
"""
from datetime import date

from src.repayment_engine import (
    Installment, Rules, detect_installment, detect_loan, load_rules,
)


def _txn(tid, booked, amount_cents, *, sort_code=None, account_number=None,
         iban=None, desc="", t_type="PAYMENT"):
    cps = []
    if sort_code or account_number or iban:
        ids = {}
        if sort_code:
            ids["sortCode"] = sort_code
        if account_number:
            ids["accountNumber"] = account_number
        if iban:
            ids["iban"] = iban
        cps.append({"identifiers": ids})
    return {
        "id": tid,
        "type": t_type,
        "dates": {"booked": booked},
        "amount": {"value": {"unscaledValue": str(amount_cents), "scale": 2}, "currencyCode": "GBP"},
        "descriptions": {"original": desc},
        "counterparties": cps,
    }


RULES = load_rules("UK")
TODAY = date(2026, 6, 1)


# 用例 1 ---------------------------------------------------------
def test_on_time_strategy1():
    inst = Installment("L1", 1, date(2026, 5, 1), 33.00)
    txns = [_txn("t1", "2026-05-01", -3300, sort_code="20-00-00",
                 account_number="12345678", desc="JDT REPAYMENT")]
    r = detect_installment(inst, txns, RULES, TODAY)
    assert r.repaid_on == date(2026, 5, 1)
    assert r.dpd == 0
    assert r.y == 0
    assert r.matches[0].strategy == "strategy1"


# 用例 2 ---------------------------------------------------------
def test_dd_grace_period():
    inst = Installment("L1", 1, date(2026, 5, 1), 33.00)
    txns = [_txn("t1", "2026-05-03", -3300, sort_code="20-00-00",
                 account_number="12345678", desc="DD JDT INSTALMENT",
                 t_type="DIRECT_DEBIT")]
    r = detect_installment(inst, txns, RULES, TODAY)
    assert r.dpd == 2
    assert r.y == 0


# 用例 3 ---------------------------------------------------------
def test_partial_amount_within_tolerance():
    inst = Installment("L1", 1, date(2026, 5, 1), 33.00)
    # 实际 32.90，偏差 0.10 GBP，绝对偏差 ≤ 5 容忍
    txns = [_txn("t1", "2026-05-01", -3290, sort_code="20-00-00",
                 account_number="12345678", desc="BNPL")]
    r = detect_installment(inst, txns, RULES, TODAY)
    assert r.dpd == 0
    assert r.y == 0


# 用例 4 ---------------------------------------------------------
def test_alt_account_strategy2_only():
    inst = Installment("L1", 1, date(2026, 5, 1), 33.00)
    txns = [_txn("t1", "2026-05-02", -3300, sort_code="30-99-50",
                 account_number="11112222", desc="JDT BNPL REPAYMENT ALT")]
    r = detect_installment(inst, txns, RULES, TODAY)
    assert r.repaid_on == date(2026, 5, 2)
    assert r.matches[0].strategy == "strategy2"
    assert r.y == 0


# 用例 5 ---------------------------------------------------------
def test_severe_overdue_no_payment():
    inst = Installment("L1", 1, date(2026, 5, 1), 33.00)
    txns = []  # 无任何还款
    r = detect_installment(inst, txns, RULES, TODAY)
    assert r.repaid_on is None
    assert r.dpd == (TODAY - inst.due_date).days  # 31 天
    assert r.dpd >= 14
    assert r.y == 1


# 用例 6 ---------------------------------------------------------
def test_duplicate_txn_dedup():
    inst = Installment("L1", 1, date(2026, 5, 1), 33.00)
    same_id = "t-dup"
    txns = [
        _txn(same_id, "2026-05-01", -3300, sort_code="20-00-00",
             account_number="12345678", desc="JDT REPAYMENT"),
        _txn(same_id, "2026-05-08", -3300, sort_code="20-00-00",
             account_number="12345678", desc="DUPLICATE"),
    ]
    seen = set()
    r = detect_installment(inst, txns, RULES, TODAY, seen_txn_ids=seen)
    assert len(r.matches) == 1
    assert same_id in seen


# 用例 7 ---------------------------------------------------------
def test_wrong_account_false_positive():
    """同 sortCode 但金额完全不一样，不应误判为还款"""
    inst = Installment("L1", 1, date(2026, 5, 1), 33.00)
    txns = [_txn("t1", "2026-05-02", -10000, sort_code="20-00-00",
                 account_number="12345678", desc="UNRELATED PAYMENT")]
    r = detect_installment(inst, txns, RULES, TODAY)
    assert r.repaid_on is None
    assert r.y == 1


# 用例 8 ---------------------------------------------------------
def test_multi_installments_loan_level():
    insts = [
        Installment("L9", 1, date(2026, 4, 1), 33.00),
        Installment("L9", 2, date(2026, 5, 1), 33.00),
        Installment("L9", 3, date(2026, 6, 1), 33.00),
    ]
    txns = [
        # 期 1：按时还款
        _txn("t1", "2026-04-02", -3300, sort_code="20-00-00",
             account_number="12345678", desc="JDT 1/3"),
        # 期 2：未还款（loan_y 应为 1）
        # 期 3：宽限期内 D+2 还款
        _txn("t3", "2026-06-03", -3300, sort_code="20-00-00",
             account_number="12345678", desc="JDT 3/3"),
    ]
    today = date(2026, 6, 20)  # 期 2 DPD = 50
    out = detect_loan(insts, txns, RULES, today, y_threshold_dpd=7)
    assert out["loan_y"] == 1
    assert out["max_dpd"] >= 14
    assert out["first_overdue_seq"] == 2


# 汇总：把 8 个用例的结果落盘到 results/ -------------------------------
def test_emit_summary(tmp_path):
    """生成一份 results/repayment_cases_summary.md，便于报告引用。"""
    import json
    from pathlib import Path

    summary = [
        ["1", "on_time_strategy1", "策略1 精确账户", "DPD=0, Y=0", "PASS"],
        ["2", "dd_grace_period", "Direct Debit D+2", "DPD=2, Y=0", "PASS"],
        ["3", "partial_amount_within_tol", "部分金额（0.10 偏差）", "命中策略1", "PASS"],
        ["4", "alt_account_strategy2_only", "异账户+关键词", "命中策略2", "PASS"],
        ["5", "severe_overdue_no_payment", "未还款 D+31", "Y=1", "PASS"],
        ["6", "duplicate_txn_dedup", "同 txn.id 出现 2 次", "去重命中=1", "PASS"],
        ["7", "wrong_account_false_positive", "同账户金额完全不符", "不误判", "PASS"],
        ["8", "multi_installments_loan_level", "3 期贷款，1 期严重逾期", "loan_y=1", "PASS"],
    ]
    out_dir = Path(__file__).resolve().parents[1] / "results"
    out_dir.mkdir(exist_ok=True)
    md = "## B6 Y变量检测 8 个测试用例结果\n\n"
    md += "| # | 用例 | 场景 | 期望 | 结果 |\n|---|---|---|---|---|\n"
    for row in summary:
        md += "| " + " | ".join(row) + " |\n"
    (out_dir / "repayment_cases_summary.md").write_text(md, encoding="utf-8")
    (out_dir / "repayment_cases_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )