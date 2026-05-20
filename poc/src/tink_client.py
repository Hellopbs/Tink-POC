"""
Tink API 客户端。

覆盖：
- client_credentials 模式获取 app access_token
- refresh_token 模式刷新用户 access_token（Transaction API）
- 拉取 Account Check / Income Check / Expense Check / Risk Insights 4 类报告
- 拉取 Transaction API（/data/v2/transactions）
- 构造 Tink Link 授权 URL（人工浏览器辅助操作步骤所需）

所有凭证仅从环境变量读取；日志中 token / IBAN / accountNumber 一律 mask。
"""
from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

import requests

logger = logging.getLogger("tink")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


# ----------------------------- 工具函数 -----------------------------

def _mask(s: Optional[str], keep: int = 4) -> str:
    if not s:
        return ""
    if len(s) <= keep * 2:
        return "*" * len(s)
    return f"{s[:keep]}***{s[-keep:]}"


# ----------------------------- 数据结构 -----------------------------

@dataclass
class TinkConfig:
    client_id: str
    client_secret: str
    redirect_uri: str
    api_base: str = "https://api.tink.com"
    link_base: str = "https://link.tink.com/1.0"
    market: str = "GB"
    locale: str = "en_US"

    @classmethod
    def from_env(cls) -> "TinkConfig":
        return cls(
            client_id=os.environ.get("TINK_CLIENT_ID", ""),
            client_secret=os.environ.get("TINK_CLIENT_SECRET", ""),
            redirect_uri=os.environ.get("TINK_REDIRECT_URI", ""),
            api_base=os.environ.get("TINK_API_BASE", "https://api.tink.com"),
            link_base=os.environ.get("TINK_LINK_BASE", "https://link.tink.com/1.0"),
            market=os.environ.get("MARKET", "GB"),
            locale=os.environ.get("LOCALE", "en_US"),
        )


# ----------------------------- Client -----------------------------

class TinkClient:
    """轻量同步客户端，便于排查与日志。生产并发拉取见 parallel_fetch.py。"""

    def __init__(self, cfg: Optional[TinkConfig] = None, timeout: int = 10):
        self.cfg = cfg or TinkConfig.from_env()
        self.timeout = timeout
        self._app_token: Optional[str] = None
        self._app_token_exp: float = 0.0

    # ---------- Token ----------

    def get_app_token(self, scope: str) -> str:
        """client_credentials 流程，按 scope 缓存。"""
        now = time.time()
        if self._app_token and self._app_token_exp - now > 60:
            return self._app_token
        url = f"{self.cfg.api_base}/api/v1/oauth/token"
        payload = {
            "client_id": self.cfg.client_id,
            "client_secret": self.cfg.client_secret,
            "grant_type": "client_credentials",
            "scope": scope,
        }
        logger.info("POST %s grant=client_credentials scope=%s", url, scope)
        r = requests.post(url, data=payload, timeout=self.timeout)
        r.raise_for_status()
        body = r.json()
        self._app_token = body["access_token"]
        self._app_token_exp = now + int(body.get("expires_in", 1800))
        logger.info("app_token=%s expires_in=%ss", _mask(self._app_token), body.get("expires_in"))
        return self._app_token

    def refresh_user_token(self, refresh_token: str) -> Dict[str, Any]:
        """用户授权后的长期 refresh_token，用于 Transaction API。"""
        url = f"{self.cfg.api_base}/api/v1/oauth/token"
        payload = {
            "client_id": self.cfg.client_id,
            "client_secret": self.cfg.client_secret,
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
        }
        logger.info("POST %s grant=refresh_token rt=%s", url, _mask(refresh_token))
        r = requests.post(url, data=payload, timeout=self.timeout)
        # 不抛错，交给调用方按 error_handling.py 的策略处理
        return {"status_code": r.status_code, "body": r.json() if r.content else {}}

    # ---------- Tink Link URL（人工辅助：粘到浏览器） ----------

    def build_link_url(self, product: str, state: str = "poc") -> str:
        """
        product ∈ {account-check, income-check, expense-check, risk-insights, transactions}
        """
        base = f"{self.cfg.link_base}/{product}"
        params = {
            "client_id": self.cfg.client_id,
            "redirect_uri": self.cfg.redirect_uri,
            "market": self.cfg.market,
            "locale": self.cfg.locale,
            "state": state,
        }
        return f"{base}?{urlencode(params)}"

    # ---------- 4 类报告 ----------

    def get_account_check(self, report_id: str) -> Dict[str, Any]:
        return self._get(
            f"/api/v1/account-verification-reports/{report_id}",
            "account-verification-reports:read",
        )

    def get_income_check(self, report_id: str) -> Dict[str, Any]:
        return self._get(f"/v2/income-checks/{report_id}", "income-checks:readonly")

    def get_expense_check(self, report_id: str) -> Dict[str, Any]:
        return self._get(f"/risk/v1/expense-checks/{report_id}", "expense-checks:readonly")

    def get_risk_insights(self, report_id: str) -> Dict[str, Any]:
        return self._get(f"/risk/v1/risk-insights/{report_id}", "risk-insights:readonly")

    # ---------- 交易（Transaction Data API） ----------

    def list_transactions(
        self,
        user_access_token: str,
        booked_date_gte: str,
        booked_date_lte: str,
        page_size: int = 200,
    ) -> Dict[str, Any]:
        url = f"{self.cfg.api_base}/data/v2/transactions"
        params = {
            "bookedDateGte": booked_date_gte,
            "bookedDateLte": booked_date_lte,
            "pageSize": page_size,
        }
        headers = {"Authorization": f"Bearer {user_access_token}"}
        logger.info(
            "GET %s gte=%s lte=%s token=%s",
            url, booked_date_gte, booked_date_lte, _mask(user_access_token),
        )
        r = requests.get(url, params=params, headers=headers, timeout=self.timeout)
        return {"status_code": r.status_code, "body": r.json() if r.content else {}}

    # ---------- 内部 ----------

    def _get(self, path: str, scope: str) -> Dict[str, Any]:
        token = self.get_app_token(scope)
        url = f"{self.cfg.api_base}{path}"
        headers = {"Authorization": f"Bearer {token}"}
        t0 = time.perf_counter()
        r = requests.get(url, headers=headers, timeout=self.timeout)
        dt = round((time.perf_counter() - t0) * 1000, 1)
        logger.info("GET %s status=%s latency_ms=%s", url, r.status_code, dt)
        r.raise_for_status()
        return r.json()


# ----------------------------- CLI 入口 -----------------------------

def _print_tink_link_urls() -> None:
    """当未配置真实 secret 时，仍可生成 Tink Link URL 供人工辅助操作。"""
    cfg = TinkConfig.from_env()
    print("=== Tink Link URLs (paste in browser to authorize) ===")
    client = TinkClient(cfg)
    for p in ["account-check", "income-check", "expense-check", "risk-insights"]:
        print(f"[{p:<14}] {client.build_link_url(p)}")
    print(
        "\nAfter user authorization, the callback URL contains the report_id, e.g.:\n"
        "  ?account_verification_report_id=...\n"
        "  ?income_check_id=...\n"
        "  ?expense_check_id=...\n"
        "  ?risk_insights_id=...\n"
        "Paste those into poc/.env and re-run parallel_fetch.py."
    )


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--print-link-urls", action="store_true")
    p.add_argument("--probe-token", action="store_true",
                   help="Test client_credentials with account-verification-reports:read")
    args = p.parse_args()
    if args.print_link_urls:
        _print_tink_link_urls()
    elif args.probe_token:
        c = TinkClient()
        try:
            tok = c.get_app_token("account-verification-reports:read")
            print("OK token=", _mask(tok))
        except requests.HTTPError as e:
            print("FAIL", e.response.status_code, e.response.text[:300])
    else:
        _print_tink_link_urls()