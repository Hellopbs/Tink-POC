## 字段完整率审计 - 市场 UK

- 交易总数: **536**
- 字段达标率: **3/7**

| 字段                                          |   命中 |   总数 | 完整率    | 阈值   | 是否达标   |
|---------------------------------------------|------|------|--------|------|--------|
| dates.booked                                |  536 |  536 | 100.0% | 100% | ✅      |
| amount.value                                |  536 |  536 | 100.0% | 100% | ✅      |
| descriptions.original                       |  536 |  536 | 100.0% | 90%  | ✅      |
| counterparties[0].identifiers.sortCode      |    0 |  536 | 0.0%   | 50%  | ❌      |
| counterparties[0].identifiers.accountNumber |    0 |  536 | 0.0%   | 50%  | ❌      |
| categories.pfm.id                           |    0 |  536 | 0.0%   | 70%  | ❌      |
| merchantInformation.merchantName            |    0 |  536 | 0.0%   | 60%  | ❌      |
