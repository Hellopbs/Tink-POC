"""
还款检测引擎（B1-B5）。

输入：
- 借款条目（loan_id / due_date / amount / market）
- 当期可观察的交易列表（来自 Transaction API）
- 平台收款账户（策略 1 精确匹配）
- 关键词集合（策略 2 兜底）

输出：
- 每条交易的匹配命中标志
- DPD（Days Past Due）
- 每期 Y 标签 + 贷款级 Y
- 同一 transaction.id 全程去重
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, asdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set


# ----------------------------- 数据结构 -----------------------------

@dataclass
class Installment:
    loan_id: str
    seq: int                # 第几期，从 1 起
    due_date: date
    amount: float           # 应还金额（正数）

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Installment":
        return cls(
            loan_id=d["loan_id"], seq=int(d["seq"]),
            due_date=date.fromisoformat(d["due_date"]),
            amount=float(d["amount"]),
        )


@dataclass
class Rules:
    sort_code: Optional[str] = None
    account_number: Optional[str] = None
    iban: Optional[str] = None
    keywords: List[str] = field(default_factory=list)
    amount_ratio: float = 0.10
    amount_absolute: float = 5.0

    @classmethod
    def from_config(cls, cfg: Dict[str, Any], market: str = "UK") -> "Rules":
        if market.upper() == "UK":
            acc = cfg.get("platform_account_uk", {})
            return cls(
                sort_code=acc.get("sortCode"),
                account_number=acc.get("accountNumber"),
                keywords=[k.upper() for k in cfg.get("keywords", [])],
                amount_ratio=cfg["amount_tolerance"]["ratio"],
                amount_absolute=cfg["amount_tolerance"]["absolute_gbp"],
            )
        acc = cfg.get("platform_account_de", {})
        return cls(
            iban=acc.get("iban"),
            keywords=[k.upper() for k in cfg.get("keywords", [])],
            amount_ratio=cfg["amount_tolerance"]["ratio"],
            amount_absolute=cfg["amount_tolerance"]["absolute_gbp"],
        )


@dataclass
class Match:
    txn_id: str
    booked_date: date
    amount: float
    strategy: str            # "strategy1" | "strategy2" | "direct_debit"
    note: str = ""


@dataclass
class InstallmentResult:
    loan_id: str
    seq: int
    due_date: date
    amount_due: float
    repaid_on: Optional[date]
    dpd: int
    y: int                   # 0 或 1
    matches: List[Match] = field(default_factory=list)


# ----------------------------- 工具 -----------------------------

def _parse_date(s: str) -> date:
    return date.fromisoformat(s[:10]) if s else None


def _txn_id(t: Dict[str, Any]) -> str:
    return t.get("id") or t.get("transactionId") or ""


def _booked_date(t: Dict[str, Any]) -> Optional[date]:
    d = (t.get("dates") or {}).get("booked")
    return _parse_date(d) if d else None


def _amount(t: Dict[str, Any]) -> float:
    """统一为出账正数。Tink 出账金额为负值。"""
    a = (t.get("amount") or {}).get("value") or {}
    if isinstance(a, dict):
        val = float(a.get("unscaledValue", 0)) / (10 ** int(a.get("scale", 0)))
    else:
        val = float(a)
    # 出账 = 负
    return -val if val < 0 else val


def _is_outflow(t: Dict[str, Any]) -> bool:
    a = (t.get("amount") or {}).get("value") or {}
    if isinstance(a, dict):
        val = float(a.get("unscaledValue", 0))
    else:
        val = float(a)
    return val < 0 or (t.get("type") or "").upper() in {"PAYMENT", "TRANSFER", "DIRECT_DEBIT"}


def _amount_in_range(actual: float, expected: float, rules: Rules) -> bool:
    if abs(actual - expected) <= rules.amount_absolute:
        return True
    if expected > 0 and abs(actual - expected) / expected <= rules.amount_ratio:
        return True
    return False


# ----------------------------- 匹配策略 -----------------------------

def match_strategy1(t: Dict[str, Any], rules: Rules) -> bool:
    """精确账户匹配。"""
    cps = t.get("counterparties") or []
    for cp in cps:
        ident = cp.get("identifiers") or {}
        if rules.sort_code and rules.account_number:
            if (
                str(ident.get("sortCode", "")).replace("-", "")
                == rules.sort_code.replace("-", "")
                and str(ident.get("accountNumber", "")) == rules.account_number
            ):
                return True
        if rules.iban and str(ident.get("iban", "")) == rules.iban:
            return True
    return False


def match_strategy2(t: Dict[str, Any], rules: Rules) -> bool:
    """关键词兜底匹配。"""
    desc = (t.get("descriptions") or {}).get("original", "") or ""
    desc_up = desc.upper()
    return any(k in desc_up for k in rules.keywords)


def match_direct_debit(t: Dict[str, Any]) -> bool:
    return str(t.get("type", "")).upper() == "DIRECT_DEBIT"


# ----------------------------- 期级检测 -----------------------------

def detect_installment(
    inst: Installment,
    transactions: List[Dict[str, Any]],
    rules: Rules,
    today: date,
    y_threshold_dpd: int = 7,
    seen_txn_ids: Optional[Set[str]] = None,
) -> InstallmentResult:
    seen = seen_txn_ids if seen_txn_ids is not None else set()
    matches: List[Match] = []
    repaid_on: Optional[date] = None

    for t in transactions:
        if not _is_outflow(t):
            continue
        booked = _booked_date(t)
        if booked is None or booked < inst.due_date:
            continue
        tid = _txn_id(t)
        if tid in seen:
            continue
        amt = _amount(t)
        if not _amount_in_range(amt, inst.amount, rules):
            continue

        hit_s1 = match_strategy1(t, rules)
        hit_s2 = match_strategy2(t, rules)
        hit_dd = match_direct_debit(t)
        if hit_s1 or hit_s2 or hit_dd:
            strategy = "strategy1" if hit_s1 else ("strategy2" if hit_s2 else "direct_debit")
            matches.append(Match(tid, booked, amt, strategy))
            seen.add(tid)
            if repaid_on is None or booked < repaid_on:
                repaid_on = booked

    if repaid_on:
        dpd = max((repaid_on - inst.due_date).days, 0)
    else:
        dpd = max((today - inst.due_date).days, 0)

    y = 1 if (repaid_on is None and dpd >= y_threshold_dpd) or (
        repaid_on is not None and (repaid_on - inst.due_date).days >= y_threshold_dpd
    ) else 0

    return InstallmentResult(
        loan_id=inst.loan_id, seq=inst.seq, due_date=inst.due_date,
        amount_due=inst.amount, repaid_on=repaid_on, dpd=dpd, y=y, matches=matches,
    )


# ----------------------------- 贷款级聚合 -----------------------------

def detect_loan(
    installments: List[Installment],
    transactions: List[Dict[str, Any]],
    rules: Rules,
    today: date,
    y_threshold_dpd: int = 7,
) -> Dict[str, Any]:
    seen: Set[str] = set()
    results = [
        detect_installment(i, transactions, rules, today, y_threshold_dpd, seen)
        for i in sorted(installments, key=lambda x: x.seq)
    ]
    loan_y = max((r.y for r in results), default=0)
    max_dpd = max((r.dpd for r in results), default=0)
    first_overdue_seq = next((r.seq for r in results if r.y == 1), None)
    return {
        "loan_id": installments[0].loan_id if installments else "",
        "loan_y": loan_y,
        "max_dpd": max_dpd,
        "first_overdue_seq": first_overdue_seq,
        "installments": [
            {**asdict(r), "due_date": r.due_date.isoformat(),
             "repaid_on": r.repaid_on.isoformat() if r.repaid_on else None,
             "matches": [
                 {**asdict(m), "booked_date": m.booked_date.isoformat()}
                 for m in r.matches
             ]}
            for r in results
        ],
    }


def load_rules(market: str = "UK") -> Rules:
    cfg = json.loads(
        (Path(__file__).resolve().parents[1] / "config" / "repayment_rules.json").read_text(encoding="utf-8")
    )
    return Rules.from_config(cfg, market)