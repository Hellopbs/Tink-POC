# Tink BNPL POC 测试执行包

本目录是基于 `Tink-POC-approach.md` 思路落地的可执行测试工程。包含：连通性脚本、字段审计器、Y 变量检测引擎、Mock 数据、Token 与错误处理验证脚本、以及最终测试报告 `POC-Report.md`。

## 目录结构

```
poc/
├── README.md                  # 本文件
├── .env.example               # 凭证模板（不要把真实 secret 提交到版本库）
├── requirements.txt           # Python 依赖
├── config/
│   ├── audit_thresholds.json  # A3 字段完整率阈值
│   └── repayment_rules.json   # 平台收款账户 + 关键词（策略 1/2）
├── src/
│   ├── tink_client.py         # Tink API 客户端：token / 4 报告 / 交易
│   ├── field_audit.py         # A3 字段完整率审计器
│   ├── repayment_engine.py    # B1-B5 Y 变量 / DPD 检测引擎
│   ├── parallel_fetch.py      # C7 4 报告并发拉取
│   ├── token_lifecycle.py     # C1 Token 生命周期测试
│   └── error_handling.py      # C2 错误处理与重试
├── mock/
│   ├── transactions_uk_lloyds.json
│   ├── transactions_de_sparkasse.json
│   ├── account_check_report.json
│   ├── income_check_report.json
│   ├── expense_check_report.json
│   └── risk_insights_report.json
├── tests/
│   ├── test_repayment_cases.py  # B6 八个测试用例
│   └── test_field_audit.py
├── results/                     # 脚本运行后结果落盘
│   └── .gitkeep
├── ops/
│   ├── tink_link_manual_steps.md   # 人工辅助操作清单
│   └── bank_coverage_matrix.md     # A2 银行 × 产品覆盖矩阵
└── POC-Report.md                # 最终测试报告
```

## 快速开始

```bash
cd poc
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # 填入 CLIENT_SECRET / REDIRECT_URI
```

### 1. 离线可立即执行（不依赖凭证）

```bash
# 跑 Y 变量 8 个测试用例（基于 mock 数据）
python -m pytest tests/test_repayment_cases.py -v

# 跑字段完整率审计（mock 交易）
python src/field_audit.py --input mock/transactions_uk_lloyds.json --market UK

# Token 错误处理逻辑（构造 mock response）
python src/error_handling.py --simulate
```

### 2. 在线需人工辅助（需 Client Secret + Tink Link 授权）

参考 `ops/tink_link_manual_steps.md`：

1. 浏览器打开 Tink Link URL → 完成银行授权
2. 抄回 callback 中的 `*_id` 参数
3. 填入 `.env` 中的 `ACCOUNT_REPORT_ID` / `INCOME_REPORT_ID` / ...
4. 执行：`python src/parallel_fetch.py`

## 凭证使用约定

- 所有真实凭证仅放在 **本机 `.env`**，已通过 `.gitignore` 排除
- 脚本通过 `os.environ` 读取
- 日志输出 mask 中间 16 位（见 `tink_client.py`）