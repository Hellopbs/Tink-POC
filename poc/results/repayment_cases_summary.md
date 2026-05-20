## B6 Y变量检测 8 个测试用例结果

| # | 用例 | 场景 | 期望 | 结果 |
|---|---|---|---|---|
| 1 | on_time_strategy1 | 策略1 精确账户 | DPD=0, Y=0 | PASS |
| 2 | dd_grace_period | Direct Debit D+2 | DPD=2, Y=0 | PASS |
| 3 | partial_amount_within_tol | 部分金额（0.10 偏差） | 命中策略1 | PASS |
| 4 | alt_account_strategy2_only | 异账户+关键词 | 命中策略2 | PASS |
| 5 | severe_overdue_no_payment | 未还款 D+31 | Y=1 | PASS |
| 6 | duplicate_txn_dedup | 同 txn.id 出现 2 次 | 去重命中=1 | PASS |
| 7 | wrong_account_false_positive | 同账户金额完全不符 | 不误判 | PASS |
| 8 | multi_installments_loan_level | 3 期贷款，1 期严重逾期 | loan_y=1 | PASS |
