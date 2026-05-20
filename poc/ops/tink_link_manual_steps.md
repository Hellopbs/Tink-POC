# Tink Link 人工辅助操作清单

> 适用对象：Tink Sandbox App `JDT-poc`（client_id = `ba78c5ced6f44200af2fea3a2f52f4e8`）
> 目的：在浏览器端完成 Tink Link 授权，把 callback 中返回的 `*_id` 抄入 `.env`，让 POC 自动化脚本能离线拉取报告并出报告。

---

## 0. 凭证准备（一次性）

1. 把以下信息从 Tink Console 抄到 `poc/.env`：
   - `TINK_CLIENT_SECRET`：JDT-poc 应用 Secret
   - `TINK_REDIRECT_URI`：必须与 Console 内 App 的 "Redirect URIs" 列表中**完全一致**（含协议、域名、路径、尾斜杠）

   > **POC 阶段推荐**：在 Console 把官方 demo 回调页 `https://console.tink.com/callback` 加到 Redirect URIs 列表，`.env` 里同步设为该值。授权完成后 `*_id` 会直接出现在浏览器地址栏，肉眼复制即可，**无需自建任何后端服务**。

2. 确认 App 已开通 5 个 scope：
   - `account-verification-reports:read`
   - `income-checks:readonly`
   - `expense-checks:readonly`
   - `risk-insights:readonly`
   - `transactions:read`

---

## 1. 跑通 client_credentials Token（验证凭证可用）

```bash
cd poc && source .venv/bin/activate
python src/tink_client.py --probe-token
```

期望输出：`OK token=eyJ0***...xxxx`。若失败按 `error_handling.py` 中的策略排查（403/401 多半是 Secret/scope/redirect_uri）。

---

## 2. 生成 4 个 Tink Link 授权 URL

```bash
python src/tink_client.py --print-link-urls
```

将打印类似：

```
[account-check ] https://link.tink.com/1.0/account-check?client_id=...&redirect_uri=...&market=GB&locale=en_US
[income-check  ] https://link.tink.com/1.0/income-check?...
[expense-check ] https://link.tink.com/1.0/expense-check?...
[risk-insights ] https://link.tink.com/1.0/risk-insights?...
```

---

## 3. 浏览器人工授权（人需介入）

对**每个 P1 优先银行**重复以下流程（UK 建议：Lloyds / Barclays / HSBC / NatWest / Monzo；DE：Sparkasse / Deutsche / ING-DiBa）：

1. 在隐私窗口打开上面任一 URL
2. 选择目标银行 → 使用 Sandbox 提供的测试用户名/密码登录
3. 完成 SCA（Sandbox 通常是固定 OTP 如 `000000`）
4. 完成 → 浏览器被重定向到 `redirect_uri`，URL query 中包含：
   - `?account_verification_report_id=XXX` （account-check）
   - `?income_check_id=XXX` （income-check）
   - `?expense_check_id=XXX` （expense-check）
   - `?risk_insights_id=XXX` （risk-insights）
5. 把上面 4 个 ID 抄入 `poc/.env` 对应字段

> 推荐：Risk Insights 与 Income Check 走 Console 的"合并流程"，一次授权回填 2 个 ID。

> ⚠️ **关于 redirect_uri 与人工复制**：本 POC 使用 `https://console.tink.com/callback`（已在 Console 注册），**不启用本地回调服务**。每次授权后浏览器会跳到 console 页面，请：
> - 在浏览器地址栏完整复制 URL 中 `?` 之后的 query
> - 找到对应的 `*_id` 值（注意各产品参数名不同，见上方步骤 4）
> - 粘贴到 `poc/.env` 的对应字段，保存后再执行 `parallel_fetch.py`
> - 如果跳转后地址栏只看到 `https://console.tink.com/callback` 没有任何 query，说明授权被 Tink Link 拦截（多半是 redirect_uri 不匹配或用户取消），需重做

---

## 4. 并发拉取 4 类报告并验证 P95 ≤ 3s

```bash
python src/parallel_fetch.py
```

输出会写入：
- `results/parallel_fetch_summary.json`（单延迟、P95、wall time）
- `results/report_{account,income,expense,risk}.json`

随后即可用：

```bash
python src/field_audit.py --input results/report_<bank-real-transactions>.json --market UK
```

对真实交易做字段完整率审计，结果落 `results/field_audit_UK.md`。