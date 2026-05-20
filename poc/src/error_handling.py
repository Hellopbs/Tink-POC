"""
错误处理与重试（C2）。

提供：
- classify_response(status, body)  根据 HTTP 状态 / Tink error 字段做策略分流
- retry_with_backoff(func)          429 / 503 / Timeout 的指数退避
- --simulate                        构造一组 mock response，演示并固化结果到 results/

策略汇总（与 Tink-POC-approach.md C2 一致）：
  400 INVALID  -> 不重试 + 告警
  401 UNAUTH   -> 走 refresh_token 分支（调用方决定）
  403 FORBID   -> 停止 + 告警（scope 不足）
  404 NOT_FOUND-> 检查 Tink Link 回调
  429 RATE     -> 指数退避：2s -> 4s -> 8s，最多 3 次
  503 UNAVAIL  -> 加入补偿队列，1h 后重试
  TIMEOUT      -> 进入人工核查队列（不可自动标记逾期）
"""
from __future__ import annotations

import argparse
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List


@dataclass
class Decision:
    action: str           # retry / refresh_token / alert / manual_queue / stop
    delay_s: float = 0.0
    note: str = ""


def classify_response(status: int, body: Dict[str, Any] | None = None) -> Decision:
    body = body or {}
    err = (body.get("error") or body.get("errorMessage") or "").upper()

    if status == 200:
        return Decision("noop", 0, "ok")
    if status == 400:
        return Decision("alert", 0, f"invalid_request: {err}")
    if status == 401:
        # DE PSD2 90 天到期与普通 401 token 失效共享通道，需细看 error
        if "UNAUTHENTICATED" in err or "SCA" in err or "PSD2" in err:
            return Decision("refresh_token", 0, "sca_expired")
        return Decision("refresh_token", 0, "token_expired")
    if status == 403:
        return Decision("stop", 0, "scope_forbidden")
    if status == 404:
        return Decision("alert", 0, "report_not_found")
    if status == 429:
        return Decision("retry", 2.0, "rate_limited_backoff_2_4_8")
    if status == 503:
        return Decision("retry", 3600.0, "service_unavailable_retry_in_1h")
    if status == -1:  # timeout / network error
        return Decision("manual_queue", 0, "timeout_no_auto_overdue")
    return Decision("alert", 0, f"unexpected_status_{status}")


def retry_with_backoff(
    func: Callable[[], Dict[str, Any]],
    max_retries: int = 3,
    base_delay: float = 2.0,
    sleeper: Callable[[float], None] = time.sleep,
) -> Dict[str, Any]:
    last = {"status": -1}
    for i in range(max_retries):
        last = func()
        d = classify_response(last.get("status", -1), last.get("body"))
        if d.action != "retry":
            return last
        sleeper(base_delay * (2 ** i))
    return last


# ----------------------------- simulate -----------------------------

_SIM_CASES = [
    (200, {}, "正常返回"),
    (400, {"error": "invalid_request"}, "参数错误"),
    (401, {"error": "TOKEN_EXPIRED"}, "Token 失效"),
    (401, {"error": "UNAUTHENTICATED", "details": "DE PSD2 SCA"}, "DE 90 天到期"),
    (403, {"error": "FORBIDDEN"}, "scope 不足"),
    (404, {"error": "NOT_FOUND"}, "report_id 不存在"),
    (429, {"error": "RATE_LIMITED"}, "限流"),
    (503, {"error": "SERVICE_UNAVAILABLE"}, "银行暂不可用"),
    (-1, {}, "Timeout"),
]


def _simulate() -> List[Dict[str, Any]]:
    rows = []
    for status, body, note in _SIM_CASES:
        d = classify_response(status, body)
        rows.append({"status": status, "scenario": note,
                     "action": d.action, "delay_s": d.delay_s, "note": d.note})

    # 演示 retry_with_backoff：构造连 2 次 429 + 第 3 次 200
    seq = iter([
        {"status": 429, "body": {"error": "RATE_LIMITED"}},
        {"status": 429, "body": {"error": "RATE_LIMITED"}},
        {"status": 200, "body": {"ok": True}},
    ])

    def _mock_call() -> Dict[str, Any]:
        return next(seq)

    final = retry_with_backoff(_mock_call, sleeper=lambda s: None)
    rows.append({"status": "retry-chain", "scenario": "429→429→200",
                 "action": "retry-success", "final_status": final["status"]})
    return rows


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--simulate", action="store_true")
    args = p.parse_args()
    if not args.simulate:
        print("Usage: error_handling.py --simulate")
        return 1
    rows = _simulate()
    out_dir = Path(__file__).resolve().parents[1] / "results"
    out_dir.mkdir(exist_ok=True)
    (out_dir / "error_handling_simulation.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(rows, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())