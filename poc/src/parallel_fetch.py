"""
4 报告并发拉取（C7）。

需要先完成 Tink Link 人工授权，把 4 个 *_id 写入 .env。
脚本会：
- 用 client_credentials 拿到对应 scope 的 app_token
- 并发 GET 4 个端点
- 统计单个延迟、汇总 P95
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import aiohttp
import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

API_BASE = os.environ.get("TINK_API_BASE", "https://api.tink.com")


def _get_app_token(scope: str) -> str:
    url = f"{API_BASE}/api/v1/oauth/token"
    r = requests.post(url, data={
        "client_id": os.environ["TINK_CLIENT_ID"],
        "client_secret": os.environ["TINK_CLIENT_SECRET"],
        "grant_type": "client_credentials",
        "scope": scope,
    }, timeout=10)
    r.raise_for_status()
    return r.json()["access_token"]


ENDPOINTS = [
    ("account",  "ACCOUNT_REPORT_ID",  "/api/v1/account-verification-reports/{id}",
                 "account-verification-reports:read"),
    ("income",   "INCOME_REPORT_ID",   "/v2/income-checks/{id}",
                 "income-checks:readonly"),
    ("expense",  "EXPENSE_REPORT_ID",  "/risk/v1/expense-checks/{id}",
                 "expense-checks:readonly"),
    ("risk",     "RISK_INSIGHTS_ID",   "/risk/v1/risk-insights/{id}",
                 "risk-insights:readonly"),
]


async def _fetch_one(session: aiohttp.ClientSession, name: str, url: str, token: str) -> Dict[str, Any]:
    t0 = time.perf_counter()
    try:
        async with session.get(url, headers={"Authorization": f"Bearer {token}"}, timeout=10) as r:
            body = await r.json(content_type=None)
            return {
                "product": name,
                "status": r.status,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                "body": body,
            }
    except Exception as e:
        return {
            "product": name,
            "status": -1,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            "error": str(e),
        }


async def _run() -> List[Dict[str, Any]]:
    tasks = []
    async with aiohttp.ClientSession() as session:
        for name, env_key, path_tpl, scope in ENDPOINTS:
            report_id = os.environ.get(env_key, "").strip()
            if not report_id:
                tasks.append(asyncio.create_task(
                    asyncio.sleep(0, result={"product": name, "status": 0,
                                              "latency_ms": 0,
                                              "skipped": f"env {env_key} empty"})
                ))
                continue
            token = _get_app_token(scope)
            url = f"{API_BASE}{path_tpl.format(id=report_id)}"
            tasks.append(asyncio.create_task(_fetch_one(session, name, url, token)))
        return await asyncio.gather(*tasks)


def _percentile(values: List[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    k = max(0, min(len(s) - 1, int(round(p * (len(s) - 1)))))
    return s[k]


def main() -> int:
    if not os.environ.get("TINK_CLIENT_SECRET") or os.environ.get("TINK_CLIENT_SECRET") == "__FILL_ME__":
        print("[!] TINK_CLIENT_SECRET 未配置；先填 .env，然后再跑此脚本。")
        print("[i] 可先通过 src/tink_client.py --print-link-urls 生成 Tink Link 链接做人工授权。")
        return 2

    t0 = time.perf_counter()
    results = asyncio.run(_run())
    wall_ms = round((time.perf_counter() - t0) * 1000, 1)

    valid_latencies = [r["latency_ms"] for r in results if r.get("status") == 200]
    p95 = _percentile(valid_latencies, 0.95)
    summary = {
        "wall_ms": wall_ms,
        "p95_single_ms": p95,
        "details": [{k: v for k, v in r.items() if k != "body"} for r in results],
    }

    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    (out_dir / "parallel_fetch_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    for r in results:
        if r.get("status") == 200 and "body" in r:
            (out_dir / f"report_{r['product']}.json").write_text(
                json.dumps(r["body"], ensure_ascii=False, indent=2), encoding="utf-8"
            )

    # 打印摘要
    print(f"Total wall time:   {wall_ms} ms")
    print(f"Single P95:        {p95} ms")
    for r in summary["details"]:
        flag = "OK" if r.get("status") == 200 else ("SKIP" if r.get("skipped") else "FAIL")
        print(f"  [{flag}] {r['product']:<8} status={r.get('status')} "
              f"latency={r.get('latency_ms')} ms {r.get('skipped','')} {r.get('error','')}")

    # P95 ≤ 3000 ms 判定（C7 / P1-10）
    passed = bool(valid_latencies) and p95 <= 3000
    print(f"\n[verdict] P1-10 (parallel 4-report P95 ≤ 3s): {'PASS' if passed else 'NOT_RUN_OR_FAIL'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())