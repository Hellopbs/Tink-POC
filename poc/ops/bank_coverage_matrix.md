# A2 银行 × 产品覆盖矩阵（待人工授权后填写）

判定标准：
- ✅ 连通且关键字段完整
- ⚠️ 连通但关键字段缺失（参见 `audit_thresholds.json` 中阈值）
- ❌ 不支持 / 连接失败 / Provider 未接入

| 市场 - 银行 | Account Check | Income Check | Expense Check | Risk Insights | Transaction API |
|---|:--:|:--:|:--:|:--:|:--:|
| UK - Lloyds (P1)        | - | - | - | - | - |
| UK - Barclays (P1)      | - | - | - | - | - |
| UK - HSBC (P1)          | - | - | - | - | - |
| UK - NatWest (P1)       | - | - | - | - | - |
| UK - Monzo (P1)         | - | - | - | - | - |
| UK - Santander (P2)     | - | - | - | - | - |
| UK - Starling (P2)      | - | - | - | - | - |
| DE - Sparkasse (P1)     | - | - | - | - | - |
| DE - Deutsche Bank (P1) | - | - | - | - | - |
| DE - ING-DiBa (P1)      | - | - | - | - | - |
| DE - Commerzbank (P2)   | - | - | - | - | - |
| DE - N26 (P2)           | - | - | - | - | - |

填写步骤：
1. 按 `tink_link_manual_steps.md` 完成每行银行的 5 个产品 Tink Link 授权
2. 把对应 `*_id` 抄入 `.env`，执行 `python src/parallel_fetch.py`
3. 用 `python src/field_audit.py --input results/report_<bank>.json --market UK` 给该银行交易做字段完整率审计
4. 按上述阈值判定 ✅/⚠️/❌，回写本表

## 关键字段判定速查

| 产品 | 必填字段 |
|---|---|
| Account Check  | `accountVerification.account.sortCode` + `accountNumber` |
| Income Check   | 至少 1 条 `incomeType=SALARY` 流 + `stability` 有值 |
| Expense Check  | `HOUSING` 或 `LOANS` 类目 `monthlyMean > 0` |
| Risk Insights  | `gambling.*` 与 `overdraft.*` 特征组非空 |
| Transaction API| `counterparties[].identifiers` 覆盖 ≥ 50% + `descriptions.original` ≥ 90% |