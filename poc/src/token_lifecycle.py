"""
Token 生命周期测试（C1）。

- N 次 client_credentials 取 token，统计成功率与 P95 延迟
- 若提供 USER_REFRESH_TOKEN，则同步测试 refresh_token 链路
- 失败/异常自动捕获并落盘
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
API_BASE = os.environ.get("TINK_API_BASE", "https://api.tink.com")


def _percentile(values, p):
    if not values:
        return 0
    s = sorted(values)
    return s[max(0, min(len(s) - 1, int(round(p * (len(s) - 1)))))]


def probe_app_token(n: int = 20, scope: str = "account-verification-reports:read"):
    latencies = []
    failures = []
    for i in range(n):
        t0 = time.perf_counter()
        try:
            r = requests.post(
                f"{API_BASE}/api/v1/oauth/token",
                data={
                    "client_id": os.environ["TINK_CLIENT_ID"],
                    "client_secret": os.environ["TINK_CLIENT_SECRET"],
                    "grant_type": "client_credentials",
                    "scope": scope,
                },
                timeout=10,
            )
            dt = round((time.perf_counter() - t0) * 1000, 1)
            if r.status_code == 200:
                latencies.append(dt)
            else:
                failures.append({"i": i, "status": r.status_code, "body": r.text[:200]})
        except Exception as e:
            failures.append({"i": i, "error": str(e)})
    return {
        "n": n,
        "ok": len(latencies),
        "fail": len(failures),
        "success_rate": round(len(latencies) / n, 3),
        "p50_ms": _percentile(latencies, 0.5),
        "p95_ms": _percentile(latencies, 0.95),
        "failures_first3": failures[:3],
    }


def probe_refresh_token():
    rt = os.environ.get("USER_REFRESH_TOKEN", "").strip()
    if not rt:
        return {"skipped": "USER_REFRESH_TOKEN empty"}
    t0 = time.perf_counter()
    r = requests.post(
        f"{API_BASE}/api/v1/oauth/token",
        data={
            "client_id": os.environ["TINK_CLIENT_ID"],
            "client_secret": os.environ["TINK_CLIENT_SECRET"],
            "grant_type": "refresh_token",
            "refresh_token": rt,
        },
        timeout=10,
    )
    return {"status": r.status_code, "latency_ms": round((time.perf_counter() - t0) * 1000, 1)}


def main():
    out = {
        "app_token_20x": probe_app_token(20) if os.environ.get("TINK_CLIENT_SECRET") not in ("", "__FILL_ME__") else {"skipped": "no secret"},
        "refresh_token": probe_refresh_token(),
    }
    (ROOT / "results" / "token_lifecycle.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()