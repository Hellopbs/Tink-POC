## 字段完整率审计 - 市场 UK

- 交易总数: **13**
- 字段达标率: **6/7**

| 字段                                          |   命中 |   总数 | 完整率    | 阈值   | 是否达标   |
|---------------------------------------------|------|------|--------|------|--------|
| dates.booked                                |   13 |   13 | 100.0% | 100% | ✅      |
| amount.value                                |   13 |   13 | 100.0% | 100% | ✅      |
| descriptions.original                       |   12 |   13 | 92.3%  | 90%  | ✅      |
| counterparties[0].identifiers.sortCode      |   11 |   13 | 84.6%  | 50%  | ✅      |
| counterparties[0].identifiers.accountNumber |   11 |   13 | 84.6%  | 50%  | ✅      |
| categories.pfm.id                           |   13 |   13 | 100.0% | 70%  | ✅      |
| merchantInformation.merchantName            |    7 |   13 | 53.8%  | 60%  | ❌      |
