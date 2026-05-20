"""
字段完整率审计器（A3）。

输入：Transaction API 原始 JSON（包含 transactions: [...]）
输出：每字段填充率 + 是否达标 + Markdown 表格

字段路径语法：
- `a.b.c`  →  obj["a"]["b"]["c"]
- `arr[0].x`  →  obj["arr"][0]["x"]
- 数组中任一元素满足即视为该字段存在
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

from tabulate import tabulate


# ----------------------------- 字段访问 -----------------------------

_TOKEN = re.compile(r"([^.\[\]]+)|\[(\d+)\]")


def _walk(obj: Any, path: str) -> Any:
    """支持 'a.b[0].c' / 'a.b[*].c' 两种访问。"""
    cur = obj
    parts: List[Tuple[str, str]] = []
    for m in _TOKEN.finditer(path):
        key, idx = m.group(1), m.group(2)
        parts.append(("key", key) if key is not None else ("idx", idx))

    def _resolve(node: Any, ix: int) -> Any:
        if node is None:
            return None
        if ix == len(parts):
            return node
        kind, val = parts[ix]
        if kind == "key":
            if isinstance(node, dict) and val in node:
                return _resolve(node[val], ix + 1)
            return None
        else:
            # 索引
            if isinstance(node, list):
                if val == "*":
                    for item in node:
                        v = _resolve(item, ix + 1)
                        if v not in (None, "", []):
                            return v
                    return None
                try:
                    return _resolve(node[int(val)], ix + 1)
                except (IndexError, ValueError):
                    return None
            return None

    return _resolve(cur, 0)


def _has_value(v: Any) -> bool:
    if v is None:
        return False
    if isinstance(v, str) and v.strip() == "":
        return False
    if isinstance(v, (list, dict)) and len(v) == 0:
        return False
    return True


# ----------------------------- 审计 -----------------------------

def audit_transactions(transactions: List[Dict[str, Any]], thresholds: Dict[str, float]) -> Dict[str, Any]:
    if not transactions:
        return {"total": 0, "results": {}}
    total = len(transactions)
    results: Dict[str, Any] = {}
    for field, threshold in thresholds.items():
        hit = 0
        for t in transactions:
            if _has_value(_walk(t, field)):
                hit += 1
        rate = round(hit / total, 3)
        results[field] = {
            "hit": hit,
            "total": total,
            "rate": rate,
            "threshold": threshold,
            "pass": rate >= threshold,
        }
    return {"total": total, "results": results}


def audit_income_check(report: Dict[str, Any]) -> Dict[str, Any]:
    """识别 SALARY 流，统计稳定性字段是否有值。"""
    streams = report.get("incomeStreams") or report.get("streams") or []
    salary_streams = [s for s in streams if str(s.get("incomeType", "")).upper() == "SALARY"]
    salary_with_stability = [
        s for s in salary_streams if _has_value(_walk(s, "stability"))
    ]
    return {
        "stream_total": len(streams),
        "salary_streams": len(salary_streams),
        "salary_with_stability": len(salary_with_stability),
    }


# ----------------------------- Markdown 渲染 -----------------------------

def render_markdown(market: str, summary: Dict[str, Any]) -> str:
    rows = [
        [
            field, info["hit"], info["total"], f"{info['rate'] * 100:.1f}%",
            f"{info['threshold'] * 100:.0f}%", "✅" if info["pass"] else "❌",
        ]
        for field, info in summary["results"].items()
    ]
    table = tabulate(
        rows,
        headers=["字段", "命中", "总数", "完整率", "阈值", "是否达标"],
        tablefmt="github",
    )
    pass_n = sum(1 for v in summary["results"].values() if v["pass"])
    total_n = len(summary["results"])
    return (
        f"## 字段完整率审计 - 市场 {market}\n\n"
        f"- 交易总数: **{summary['total']}**\n"
        f"- 字段达标率: **{pass_n}/{total_n}**\n\n"
        f"{table}\n"
    )


# ----------------------------- CLI -----------------------------

def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--input", required=True, help="Transaction API JSON 文件")
    p.add_argument("--market", default="UK", choices=["UK", "DE"])
    p.add_argument("--thresholds", default=str(Path(__file__).resolve().parents[1] / "config" / "audit_thresholds.json"))
    p.add_argument("--output", default=None, help="Markdown 报告输出路径（默认 results/field_audit_<market>.md）")
    args = p.parse_args()

    raw = json.loads(Path(args.input).read_text(encoding="utf-8"))
    transactions = raw.get("transactions", raw if isinstance(raw, list) else [])
    all_thr = json.loads(Path(args.thresholds).read_text(encoding="utf-8"))
    thr = all_thr[args.market]
    summary = audit_transactions(transactions, thr)

    out_path = Path(args.output) if args.output else (
        Path(__file__).resolve().parents[1] / "results" / f"field_audit_{args.market}.md"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    md = render_markdown(args.market, summary)
    out_path.write_text(md, encoding="utf-8")
    print(md)
    print(f"\n[wrote] {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())