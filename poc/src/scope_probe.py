"""
逐个 scope 探测 client_credentials 是否能换 token。
用于诊断 Console App 上"产品/scope 实际启用"情况。
"""
import os
import requests
from dotenv import load_dotenv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
API_BASE = os.environ.get("TINK_API_BASE", "https://api.tink.com")

SCOPES = [
    "account-verification-reports:read",
    "income-checks:readonly",
    "expense-checks:readonly",
    "risk-insights:readonly",
    "transactions:read",
]


def probe(scope: str) -> str:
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
    if r.status_code == 200:
        return "OK"
    return f"FAIL {r.status_code}: {r.text[:200]}"


if __name__ == "__main__":
    print(f"{'scope':<40} status")
    print("-" * 70)
    for s in SCOPES:
        print(f"{s:<40} {probe(s)}")