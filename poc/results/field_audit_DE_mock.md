## 字段完整率审计 - 市场 DE

- 交易总数: **5**
- 字段达标率: **4/6**

| 字段                                 |   命中 |   总数 | 完整率    | 阈值   | 是否达标   |
|------------------------------------|------|------|--------|------|--------|
| dates.booked                       |    5 |    5 | 100.0% | 100% | ✅      |
| amount.value                       |    5 |    5 | 100.0% | 100% | ✅      |
| descriptions.original              |    5 |    5 | 100.0% | 90%  | ✅      |
| counterparties[0].identifiers.iban |    2 |    5 | 40.0%  | 50%  | ❌      |
| categories.pfm.id                  |    3 |    5 | 60.0%  | 50%  | ✅      |
| merchantInformation.merchantName   |    0 |    5 | 0.0%   | 40%  | ❌      |
