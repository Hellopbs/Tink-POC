# Tink BNPL POC 思路说明

**版本:** v1.3 | **日期:** 2025-05 | **作者:** POC Team

---

## 一、背景与目标

BNPL（先买后付）业务的核心风控依赖两件事：

1. **还款日监控**：在借款人还款日（T+3）自动检查其银行账户是否有出账记录，判断是否已还款
2. **信用评估（IBS）**：在放款前通过银行流水分析借款人的收支行为，辅助授信决策

Tink 是 Visa 旗下的 Open Banking 数据服务商，覆盖欧洲 18 个市场、3400+ 家银行。本 POC 的目标是验证：**Tink 能否支撑上述两个核心场景，以及 UK 和 DE 两个市场的可行性差异。**

---

## 二、Tink 产品全景与 BNPL 映射

Tink 针对 BNPL 场景涉及两类完全不同的集成模式：

```
┌──────────────────────────────────────────────────────────────────┐
│  一次性报告产品（Check / Insights 系列）                           │
│  用户经 Tink Link 授权一次 → 生成 report_id → 后端拉报告 → 完成   │
│                                                                  │
│  Account Check   ──  账户归属验证（防欺诈）                        │
│  Income Check    ──  收入核验（薪资/养老金/福利）                   │
│  Expense Check   ──  固定支出核验（EBA 合规负担能力评估）            │
│  Risk Insights   ──  300+ 风险特征（赌博/透支/贷款/现金流）         │
├──────────────────────────────────────────────────────────────────┤
│  持续访问产品（Transaction Data API）                              │
│  用户授权一次 → 存储 refresh_token → 后台定期静默拉数据             │
│  T+3 还款日监控 依赖此模式                                         │
└──────────────────────────────────────────────────────────────────┘
```

### BNPL 完整业务流程与产品映射

```
借款人申请（T+0）
  ├─ Account Check   → 验证账户归属，防止账号欺诈
  ├─ Income Check    → 核验月收入来源与稳定性
  ├─ Expense Check   → 核验固定支出，计算可支配收入
  └─ Risk Insights   → 300+ 风险特征，输入信用评分模型
           ↓
  授信决策（可支配收入 / 还款额 ≥ 阈值 + 风险特征评分通过 → 放款）
           ↓
每期还款日（T+3、T+33、T+63...）
  └─ Transaction API → 静默拉取出账，识别还款（存 refresh_token）
```

---

## 三、各产品技术细节

### 3.1 Account Check（账户归属验证）

**用途：** 在放款前确认借款人对其声明的银行账户拥有所有权，防止他人账号欺诈。

**API 流程：**

```
scope: account-verification-reports:read

Tink Link URL:
  https://link.tink.com/1.0/account-check?client_id=...&redirect_uri=...&market=GB

回调参数: ?account_verification_report_id=REPORT_ID

拉取报告:
  GET https://api.tink.com/api/v1/account-verification-reports/{report_id}
  Authorization: Bearer {app_access_token}
```

**报告关键字段：**

```json
{
  "accountVerification": {
    "accountHolder": { "name": "John Doe" },
    "account": {
      "iban": "GB29NWBK60161331926819",
      "sortCode": "60-16-13",
      "accountNumber": "31926819"
    },
    "verificationStatus": "VERIFIED"
  }
}
```

> `sortCode` + `accountNumber` 即 T+3 还款识别策略 1（精确匹配）所需的平台收款账户信息的对应格式。

---

### 3.2 Income Check（收入核验）

**用途：** 从 3-12 个月银行流水中识别收入来源，核验收入金额与稳定性，替代自建 RFMQTD 中 R/M/Q 三个维度的手工计算。

**收入流分类（5 类）：**

| 类型 | 含义 | BNPL 风控意义 |
|------|------|-------------|
| `SALARY` | 固定薪资（规律到账） | 核心还款能力来源 |
| `PENSION` | 养老金 | 老年借款人收入 |
| `BENEFITS` | 政府福利/救济金 | 收入质量偏低，提高风险权重 |
| `CASH_DEPOSIT` | 现金存入 | 不可追溯来源，需人工审核 |
| `OTHER` | 不规律收入 | 零工/副业 |

**报告数据维度（每个收入流）：**
- 金额统计：`total` / `max` / `min` / `mean` / `median`（3-12 个月可配置）
- 稳定性：`stability`（封装月度变异系数 CV）
- 规律性：`recurrence` / `datePattern`

**API 流程：**

```
scope: income-checks:readonly

Tink Link URL:
  https://link.tink.com/1.0/income-check?...

回调参数: ?income_check_id=REPORT_ID

拉取报告（JSON）:
  GET https://api.tink.com/v2/income-checks/{report_id}
  Authorization: Bearer {app_access_token}

拉取报告（PDF）:
  GET https://api.tink.com/v2/income-checks/{report_id}:generate-pdf
```

---

### 3.3 Expense Check（支出核验）

**用途：** 从银行流水中识别固定支出流，按 EBA 负担能力评估税分类，计算"已承诺支出"，直接支撑监管合规的负担能力审查。

**支出分类体系（35+ 细分，核心类目）：**

| 类目 | 含义 | BNPL 风控意义 |
|------|------|-------------|
| `HOUSING` | 租金 / 房贷 | 最大固定负债 |
| `LOANS` | 贷款还款 / 其他 BNPL 还款 | **已有负债量**，关键风险信号 |
| `CREDIT_CARD` | 信用卡账单 | 循环负债压力 |
| `UTILITIES` | 水电气网 | 生活基础成本 |
| `TRANSPORT` | 交通 / 油费 / 车险 | 刚性生活支出 |
| `CHILDCARE` | 托育费用 | 家庭财务负担 |
| `INSURANCE` | 人身 / 财产险 | 固定支出 |
| `SUBSCRIPTIONS` | 流媒体 / 健身 | 可压缩支出 |
| `GROCERIES` | 超市食品 | 基础生活支出 |
| `GAMBLING` | 赌博 | **高风险信号** ⚠️ |

**可支配收入计算：**

```
可支配收入 = Income Check 月均净收入
           − Expense Check 已承诺固定支出（HOUSING + LOANS + UTILITIES + ...）

BNPL 还款额 / 可支配收入 ≤ 阈值（如 30%）→ 通过负担能力审查
```

**API 流程：**

```
scope: expense-checks:readonly

Tink Link URL:
  通过 Console > Expense Check > Tink Link 生成

回调参数: ?expense_check_id=REPORT_ID

拉取报告:
  GET https://api.tink.com/risk/v1/expense-checks/{report_id}
  Authorization: Bearer {app_access_token}
```

---

### 3.4 Risk Insights（风险特征集）

**用途：** Tink 从数百万贷款申请中提炼出 **300+ 个工程化风险特征**，直接作为自建信用评分模型的输入变量，替代自建 RFMQTD 中 F/T/D 三个维度，并额外提供赌博、透支、催收等高价值风险信号。

**特征分组（核心）：**

| 特征组 | 代表性指标 | BNPL 风控意义 |
|--------|-----------|-------------|
| **Gambling** | 赌博支出占收入比（1周/1月/3月/6月/12月） | 强烈高风险信号，直接影响授信 |
| **Overdraft / Balance** | 透支天数、负余额交易笔数、期初/期末/最高/最低余额 | 流动性压力，还款能力预警 |
| **ATM Withdrawals** | ATM 取现总额、取现占总支出比 | 现金依赖度，隐性支出评估 |
| **Cash Flow** | 总入账 / 总出账 / 入出比率 | 整体资金健康度 |
| **Loans & Repayments** | 贷款总额、还款总额、还款/贷款比（1-12月） | 现有债务负担与还款行为 |
| **Collections** | 催收机构还款笔数与金额 | **严重违约历史信号** ⚠️ |
| **Transaction Stats** | 交易频次统计、金额分布（1-12月多时间窗口） | 支撑其他维度计算的基础特征 |

**300+ 特征的时间维度：** 每类指标均支持 1 周、1 个月、3 个月、6 个月、12 个月多窗口输出，模型可自行选择最佳窗口。

**API 流程：**

```
scope: risk-insights:readonly

Tink Link URL:
  通过 Console > Risk Insights > Tink Link 生成
  回调参数: ?risk_insights_id=REPORT_ID

拉取报告（仅 JSON，无 PDF）:
  GET https://api.tink.com/risk/v1/risk-insights/{report_id}
  Authorization: Bearer {app_access_token}
```

**与其他产品的关系：**

- Risk Insights 与 Income Check 可在**同一个 Tink Link 会话**中完成，用户只需授权一次
- Tink 官方支持"多产品合并流程"（详见 3.5）
- Risk Insights 的 Gambling / Overdraft / Collections 特征是 Income Check 和 Expense Check 没有覆盖的盲区

---

### 3.5 合并授权流程（推荐用于 BNPL 申请）

Tink 支持在单次 Tink Link 中同时获取多个产品的报告 ID，用户只需完成一次银行授权：

```
Console 配置路径：
  Risk Insights > Tink Link > 勾选同时获取 Income Check

单次 Tink Link 回调同时返回：
  ?risk_insights_id=RI_xxx
  &income_check_id=IC_xxx
```

**BNPL 申请阶段推荐组合（2 次 Tink Link）：**

```
第 1 次（申请入口）:
  Account Check（验证账户）
  + Income Check（核验收入）
  + Expense Check（核验支出）
  + Risk Insights（风险特征）
  → 4 个 report_id，覆盖完整授信所需数据

第 2 次（还款日监控，T+0 放款时完成）:
  Transaction Data API 授权
  → 存储 refresh_token，用于 T+3 静默监控
```

---

### 3.6 Transaction Data API（T+3 还款监控）

**用途：** 唯一的持续访问产品。在还款日后台静默拉取出账交易，识别还款记录。

**API 流程：**

```
scope: transactions:read

还款日定时任务:
  1. POST /api/v1/oauth/token  (grant_type=refresh_token)
     → 新 access_token
  2. GET /data/v2/transactions
     ?bookedDateGte=<T+3>&bookedDateLte=<T+3>
     → 当日出账列表

还款识别（双策略）:
  策略 1: counterparties[].identifiers.sortCode + accountNumber 精确匹配
  策略 2: descriptions.original 关键词匹配（BNPL / REPAYMENT / KLARNA）
```

**UK vs DE 差异：**

| | UK | DE |
|--|----|----|
| Token 静默刷新 | ✅ FCA 新规，长期有效 | ❌ PSD2 每 90 天强制 SCA |
| DE 到期处理 | — | error: `UNAUTHENTICATED`，需 D+87 提前提醒用户重新授权 |

---

## 四、各产品 API 端点汇总

| 产品 | Scope | 报告端点 | 回调参数名 |
|------|-------|---------|-----------|
| Account Check | `account-verification-reports:read` | `GET /api/v1/account-verification-reports/{id}` | `account_verification_report_id` |
| Income Check | `income-checks:readonly` | `GET /v2/income-checks/{id}` | `income_check_id` |
| Expense Check | `expense-checks:readonly` | `GET /risk/v1/expense-checks/{id}` | `expense_check_id` |
| Risk Insights | `risk-insights:readonly` | `GET /risk/v1/risk-insights/{id}` | `risk_insights_id` |
| Transaction API | `transactions:read` | `GET /data/v2/transactions` | refresh_token（持久存储） |

---

## 五、UK vs DE 市场差异对比

| 能力 | UK | DE |
|------|----|----|
| Account Check | ✅ | ✅ |
| Income Check | ✅ SALARY 识别率 ≥95% | ⚠️ 部分银行覆盖率偏低 |
| Expense Check | ✅ EBA 分类完整 | ⚠️ 部分子类目覆盖不全 |
| Risk Insights | ✅ 300+ 特征全量 | ⚠️ 依赖交易丰富度，需验证 |
| T+3 静默刷新 | ✅ 长期 Token | ❌ 90 天 SCA 重认证 |
| 交易历史深度 | 最多 18 个月 | 部分银行仅 90 天 |

---

## 六、POC 验证计划（三层递进）

```
Layer 1  连通性验证
  ├─ 跑通 Account Check：Tink Link → 获取报告 → 确认 sortCode/accountNumber 字段
  ├─ 跑通 Income Check：Tink Link → 获取报告 → 确认 SALARY 流识别
  ├─ 跑通 Expense Check：Tink Link → 获取报告 → 确认 HOUSING/LOANS 类目
  └─ 跑通 Risk Insights：Tink Link → 获取报告 → 确认 300+ 特征字段存在
      ↓
Layer 2  T+3 还款监控机制验证
  ├─ Transaction API 授权，存储 refresh_token
  ├─ 模拟还款日：静默 refresh → 拉当日出账 → 双策略识别还款
  └─ 验证 DE 场景：Token 过期错误码捕获
      ↓
Layer 3  数据质量验证
  ├─ Income Check：SALARY 流覆盖率 ≥70%，stability 字段有值
  ├─ Expense Check：HOUSING/LOANS/GAMBLING 类目覆盖率
  ├─ Risk Insights：Gambling/Overdraft/Loans 特征组在 Sandbox 中有值
  └─ Account Check：sortCode + accountNumber 字段完整率 100%
```

---

## 七、数据连通性与银行覆盖矩阵

### A1 目标银行优先级

**UK 目标银行（按市占率 + BNPL 人群重叠度排序）：**

| 银行 | 类型 | 市占估算 | BNPL 用户重叠度 | 测试优先级 |
|------|------|---------|----------------|-----------|
| Lloyds | 传统大行 | ~17% | 中高 | P1 |
| Barclays | 传统大行 | ~15% | 中 | P1 |
| HSBC | 传统大行 | ~14% | 中 | P1 |
| NatWest | 传统大行 | ~13% | 中 | P1 |
| Santander UK | 外资行 | ~9% | 中 | P2 |
| Monzo | 挑战者银行 | ~8% | **高**（BNPL 核心人群）| P1 |
| Starling | 挑战者银行 | ~4% | **高** | P2 |

**DE 目标银行：**

| 银行 | 类型 | 客户规模 | 备注 | 测试优先级 |
|------|------|---------|------|-----------|
| Sparkasse | 储蓄银行集团 | ~50M | 最重要，字段质量需单独确认 | P1 |
| Deutsche Bank | 私人大行 | ~20M | 含 Postbank | P1 |
| Commerzbank | 私人大行 | ~11M | 含 comdirect | P2 |
| ING-DiBa | 直销银行 | ~9M | API 质量通常较好 | P1 |
| N26 | 挑战者银行 | ~8M（DE 部分）| 年轻 BNPL 用户 | P2 |

### A2 银行 × 产品覆盖矩阵（待填写）

对每个组合运行 API 调用后，记录以下状态：
- ✅ 连通且关键字段完整
- ⚠️ 连通但关键字段缺失或部分为空
- ❌ 不支持 / 连接失败 / Provider 未接入

| | Account Check | Income Check | Expense Check | Risk Insights | Transaction API |
|--|:--:|:--:|:--:|:--:|:--:|
| **UK - Lloyds** | - | - | - | - | - |
| **UK - Barclays** | - | - | - | - | - |
| **UK - HSBC** | - | - | - | - | - |
| **UK - NatWest** | - | - | - | - | - |
| **UK - Monzo** | - | - | - | - | - |
| **DE - Sparkasse** | - | - | - | - | - |
| **DE - Deutsche Bank** | - | - | - | - | - |
| **DE - ING-DiBa** | - | - | - | - | - |
| **DE - N26** | - | - | - | - | - |

**各产品关键字段（判定 ✅/⚠️ 的标准）：**

| 产品 | 必须有值的关键字段 |
|------|------------------|
| Account Check | `sortCode` + `accountNumber`（策略1还款识别基础）|
| Income Check | `SALARY` 流识别、`stability` 有值 |
| Expense Check | `HOUSING` 和/或 `LOANS` 类目有值 |
| Risk Insights | `gambling.*` 和 `overdraft.*` 特征组有值（非全零）|
| Transaction API | `counterparties[].identifiers` + `descriptions.original` |

### A3 字段完整率审计方法

**审计脚本逻辑（对 Transaction API 原始数据）：**

```python
def audit_field_completeness(transactions: list, thresholds: dict) -> dict:
    """
    thresholds = {
        "dates.booked":                              1.00,  # 100% 必须
        "amount.value":                              1.00,
        "descriptions.original":                    0.90,  # 还款关键词匹配
        "counterparties[0].identifiers.sortCode":   0.50,  # 还款精确匹配
        "categories.pfm.id":                        0.70,  # IBS 分类
        "merchantInformation.merchantName":         0.60,  # 辅助识别
    }
    """
    results = {}
    for field, threshold in thresholds.items():
        rate = sum(1 for t in transactions if get_nested(t, field)) / len(transactions)
        results[field] = {"rate": round(rate, 3), "threshold": threshold, "pass": rate >= threshold}
    return results
```

**BNPL 最低可用阈值：**

| 字段 | 用途 | UK 阈值 | DE 阈值 |
|------|------|---------|---------|
| `dates.booked` + `amount.value` | 基础收支判断 | 100% | 100% |
| `descriptions.original` | 还款关键词匹配（策略 2） | ≥90% | ≥90% |
| `counterparties[].identifiers` | 还款账号精确匹配（策略 1）| ≥50% | ≥50% |
| `categories.pfm.id` | IBS 分类 | ≥70% | ≥50% |
| `merchantInformation.merchantName` | 辅助识别 | ≥60% | ≥40% |
| Income Check `SALARY` 识别率 | 收入核验核心 | ≥70% | ≥50% |

### A4 API 可靠性基准

| 指标 | 测量方式 | 通过标准 |
|------|---------|---------|
| Tink Link 授权完成时间 | 人工计时（含用户操作）| P95 ≤ 30s |
| Check 报告拉取延迟 | curl `-w "%{time_total}"` | P95 ≤ 3s |
| Token 刷新延迟 | curl 计时 | P95 ≤ 1s |
| 连续 20 次 Token 刷新成功率 | Python 循环脚本 | ≥99% |
| 银行不可用时错误码 | 向不存在的 Provider 发请求 | 返回 4xx/5xx，非 timeout |

---

## 八、Y 变量构建方案（逾期标签）

### B1 还款检测调度逻辑

**每日定时任务的检测节奏：**

```
T+n（到期日）            第一次检测，写入初始状态 PENDING
T+n+1 ～ T+n+3          每日重新检测（宽限期轮询）
T+n+4 ～ T+n+14         每日检测（逾期确认期）
T+n+15 ～ T+n+29        每 3 日检测（催收跟进期）
T+n+30                  停止自动检测，状态置为 WRITTEN_OFF_CANDIDATE
```

**每次检测的交易拉取范围：**

```bash
GET /data/v2/transactions
  ?bookedDateGte={due_date}   # 从原始到期日起（覆盖延迟记账）
  &bookedDateLte={today}      # 到今天
  &pageSize=200
```

### B2 DPD（Days Past Due）定义

```
DPD = 0        : 到期日当天已检测到还款
DPD = 1 ~ 3    : 宽限期内还清（视产品设计，可标记为 GRACE_PERIOD）
DPD = 4 ~ 7    : 早期逾期 M1（最常用的 Y=1 触发点）
DPD = 8 ~ 14   : 中度逾期 M2
DPD = 15 ~ 30  : 严重逾期 M3（触发人工催收）
DPD > 30       : 深度逾期（核销候选，停止自动监控）
```

### B3 Y 变量二值化定义

| 标签 | 定义 | 适用场景 |
|------|------|---------|
| `Y = 0` | DPD ≤ 3（宽限期内还清） | 正常还款 |
| `Y = 1`（推荐） | DPD ≥ 7 且截至检测截止日未还清 | **早期逾期，BNPL 评分卡主标签** |
| `Y = 1`（严格） | DPD ≥ 14 且未还清 | 稳健型评分卡，样本量较少 |

> **POC 阶段建议用 DPD ≥ 7**：BNPL 30 天期产品中，7 天逾期已是强违约信号；相比 DPD ≥ 14，正负样本比更均衡，有利于模型训练。

### B4 检测盲区处理（False Positive / Negative）

**漏检（False Negative）：用户已还款但系统未识别**

| 场景 | 原因 | 处理方案 |
|------|------|---------|
| 从另一账户还款 | 用户使用未授权的银行账户付款 | 策略 2 关键词匹配作为补充兜底 |
| Direct Debit 还款 | DD 交易的 `counterparties` 结构可能不同 | 补充匹配：`transactionType = DIRECT_DEBIT` + 金额校验 |
| 部分还款 / 含手续费 | 金额与账单不完全一致 | 金额允差：账单金额 × 90%～110%，或绝对偏差 ≤ £5 |

**误检（False Positive）：识别为还款但实际不是**

| 场景 | 原因 | 处理方案 |
|------|------|---------|
| 同 sortCode 的其他付款 | 向同机构的非 BNPL 付款 | 增加金额范围校验（账单金额 ±10%）|
| 跨日轮询重复计数 | 同一笔交易在多次轮询中被重复识别 | 用 `transaction.id` 去重，每笔只计一次 |

### B5 多期还款标签聚合

**3 期 BNPL 贷款标签示例：**

```
期数    到期日    首次检测到还款日    DPD    期级 Y
第 1 期  T+30     T+32               2      0（宽限期内）
第 2 期  T+60     T+75               15     1（严重逾期）
第 3 期  T+90     未检测到           30+    1（深度逾期）

贷款级 Y        = max(各期 Y)   = 1
贷款最大 DPD    = 30+
首次逾期期数    = 第 2 期
```

**模型训练标签策略：**
- **主标签**（评分卡）：贷款级 Y（全生命周期内是否出现 DPD ≥ 7）
- **辅助标签**（LGD 建模）：贷款最大 DPD 和首次逾期期数

### B6 POC 阶段 Y 变量验证方案

由于 Sandbox 为静态 Mock 数据，无法产生真实还款轨迹，采用以下四步替代方案：

| 步骤 | 方法 | 验证目标 |
|------|------|---------|
| 1. 逻辑验证 | 构造包含已知 sortCode 的 mock 交易 JSON，输入检测函数，验证 DPD 计算输出 | 检测逻辑无 bug |
| 2. 字段可用性 | Sandbox 实际拉取交易，确认 `transaction.id`、`dates.booked`、`counterparties[].identifiers` 字段格式正确 | 字段结构与预期一致 |
| 3. 端到端验证 | 用 Production 测试账户做一笔真实出账，验证策略 1/2 能否识别 | 真实还款可被检测 |
| 4. 稳定性验证 | 模拟 90 天每日 Token 刷新 + 拉取脚本，记录成功率和延迟 | UK 长期 Token 无中断 |

---

## 九、常规工程 POC 测试

### C1 Token 生命周期

| 测试项 | 方法 | 通过标准 |
|--------|------|---------|
| Access Token 过期后自动刷新 | 等待 30min 后用旧 token 请求，捕获 401，触发 refresh | refresh 成功，新 token 可用 |
| Refresh Token 长期有效性（UK）| 每日执行 refresh，持续 30 天脚本 | 0 次失败 |
| DE SCA 到期错误码识别 | 构造 expired refresh_token 发起请求 | 返回明确错误码（非 5xx），可程序化捕获 |
| 并发 Token 刷新（同一 user）| 10 个协程同时 refresh 同一 token | 至少 1 个成功，其余优雅处理（非 500）|

### C2 错误处理全景

**需覆盖的错误场景与处理策略：**

```
HTTP 400  invalid_request        → 参数错误，不重试，记录日志告警
HTTP 401  UNAUTHENTICATED        → Token 失效，走 refresh 分支（不计入重试）
HTTP 403  FORBIDDEN              → Scope 不足，停止并告警
HTTP 404  NOT_FOUND              → report_id 不存在，检查 Tink Link 回调是否完整
HTTP 429  RATE_LIMITED           → 指数退避重试（2s → 4s → 8s，最多 3 次）
HTTP 503  SERVICE_UNAVAILABLE    → 银行暂不可用，延迟 1h 后重试，加入补偿队列
Timeout  (响应 > 10s)           → 超时，记录，将贷款加入人工核查队列
```

> **关键设计**：DPD 检测任务失败时，不得自动标记为逾期，应进入人工审核队列，避免误判。

### C3 数据时效性

| 测试项 | 方法 | 通过标准 |
|--------|------|---------|
| 交易入账延迟 | 真实账户刷卡后，轮询 Transaction API，记录交易首次出现时间 | UK ≤ 4h；DE ≤ 24h |
| 历史数据深度 | 拉取 `bookedDateGte = 12 个月前` | UK：返回 12 个月；DE：记录各行实际最短深度 |
| 报告数据版本 | 同一 income_check_id 间隔 24h 再拉，验证是否有数据刷新 | 记录行为（快照 vs 实时）|

### C4 限流与并发

| 测试项 | 方法 | 通过标准 |
|--------|------|---------|
| API QPS 上限探测 | 脚本快速发出 100 次请求，记录首次 429 触发点 | 文档化 QPS 上限，纳入系统设计 |
| 多用户并发 T+3 检测 | 模拟 50 个用户同时执行还款监控任务 | 成功率 ≥ 95%，无超时 |
| 并发 Tink Link 会话 | 同时开启 10 个 Tink Link 授权会话 | 各会话独立，report_id 不串扰 |

### C5 安全与 GDPR 合规

| 项目 | 要求 | 验证方式 |
|------|------|---------|
| Refresh Token 存储 | 加密存储（AES-256），禁止明文落库 | 数据库字段检查 + 代码审查 |
| PII 不入日志 | 姓名、IBAN、账号不出现在应用日志中 | `grep -i "iban\|sortcode\|accountnumber"` 扫描日志 |
| 数据保留期限 | 交易明细保留 ≤ 90 天（或满足监管最短要求后删除）| 数据库 TTL 策略审查 |
| 用户撤权处理 | 撤销授权后立即删除 refresh_token，停止后续拉取 | 功能测试：撤权 → 验证 token 失效 |
| 全程 HTTPS | 所有 Tink API 调用走 HTTPS | 抓包（Wireshark / mitmproxy）验证无明文 |

### C6 Sandbox vs Production 已知差异

| 差异点 | Sandbox 表现 | Production 表现 | POC 补偿方案 |
|--------|------------|----------------|------------|
| `merchantInformation` | 空 | Tink Enrichment 填充 | Production 测试账户单独验证 |
| `categories.pfm.id` | 固定 mock 分类 | ML 实时分类，准确率高 | 同上 |
| Risk Insights 特征值 | 部分为 0 / 默认值 | 基于真实流水计算 | 向 Tink 申请含高风险行为的 Demo 数据集 |
| Income Check 准确率 | Mock 识别 | UK 99% 准确率 | Production 账户验证 |
| Bank 可用性 | 始终在线 | 受银行维护窗口影响（通常 02:00-04:00）| 纳入 SLA 评估，T+3 任务避开维护窗口 |
| Token 过期 | 需手动模拟 | 自然发生 | 构造 expired token 测试错误处理 |

### C7 端到端用户体验延迟

**BNPL 申请流程各环节耗时目标：**

```
Tink Link 页面加载         < 2s
用户完成银行授权           用户操作时间（不计入技术延迟）
回调 → 4 个报告拉取        串行：~12s  │  并行：< 4s  ← 推荐优化
授信决策计算（本地）       < 1s
──────────────────────────────────────
用户等待时间（技术部分）    目标 < 6s（采用并行拉取）
```

**并行拉取优化方案（Python asyncio）：**

```python
import asyncio, aiohttp

async def fetch_all_reports(session, tokens: dict) -> dict:
    tasks = {
        "income":   fetch(session, f"/v2/income-checks/{tokens['income_id']}"),
        "expense":  fetch(session, f"/risk/v1/expense-checks/{tokens['expense_id']}"),
        "risk":     fetch(session, f"/risk/v1/risk-insights/{tokens['risk_id']}"),
        "account":  fetch(session, f"/api/v1/account-verification-reports/{tokens['account_id']}"),
    }
    return dict(zip(tasks.keys(), await asyncio.gather(*tasks.values())))
    # 4 个请求并发，总耗时 ≈ max(单个延迟) ≈ 2-3s（非串行 4×3s）
```

---

## 十、POC 验收标准

### P0 必须通过（阻塞上线）

| 编号 | 来源 | 验收项 | 指标 |
|------|------|--------|------|
| P0-1 | 连通性 | Account Check 报告：sortCode + accountNumber 有值 | 100% |
| P0-2 | 连通性 | Income Check 报告：至少识别 1 条 SALARY 流 | Sandbox 通过 |
| P0-3 | 连通性 | Risk Insights 报告：Gambling / Overdraft 特征组有值（非全 null）| Sandbox 通过 |
| P0-4 | 连通性 | UK Token 静默刷新，出账拉取成功 | 连续 3 期均成功 |
| P0-5 | 连通性 | 还款识别双策略均可程序化判断 | 准确率 100% |
| P0-6 | 银行覆盖 | UK 前 4 大行（Barclays/HSBC/Lloyds/NatWest）× 5 产品全部 Pass | 20/20 |
| P0-7 | Y 变量 | Y 变量检测管道 8 个测试案例全部通过（B6 脚本）| 8/8 |
| P0-8 | Y 变量 | `transaction.id` 去重逻辑：同一笔交易不被重复计为还款 | 100% |
| P0-9 | 工程 | refresh_token 加密存储审查通过（TC-S1）| 代码审查通过 |
| P0-10 | 工程 | Token 刷新（TC-T1/T2）：401 自动触发 refresh，重试成功 | 100% |

### P1 应通过（影响功能完整性）

| 编号 | 来源 | 验收项 | 指标 |
|------|------|--------|------|
| P1-1 | 字段质量 | Income Check SALARY 覆盖率（UK Production）| ≥70% |
| P1-2 | 字段质量 | Expense Check HOUSING/LOANS 覆盖率 | ≥60% |
| P1-3 | 字段质量 | Risk Insights 多时间窗口特征完整（1/3/6/12月） | 全量字段存在 |
| P1-4 | 连通性 | 合并流程（Income Check + Risk Insights 单次授权） | 成功返回 2 个 report_id |
| P1-5 | 工程 | DE SCA 过期错误码可程序化捕获（TC-T4）| error 字段明确区分于普通 401 |
| P1-6 | 银行覆盖 | UK 全部 7 家目标银行完成覆盖矩阵测试，文档化 Pass/Partial/Fail | 7/7 已测 |
| P1-7 | 字段质量 | `descriptions.original` 字段覆盖率 | ≥90% |
| P1-8 | 工程 | 429 指数退避重试逻辑测试通过（TC-E1）| 重试成功率 ≥90% |
| P1-9 | Y 变量 | False Negative 三类场景（异账户/DD/部分还款）均有对应处理规则 | 文档化 |
| P1-10 | 工程 | 4 报告并发拉取 P95 延迟 | ≤3s |

### P2 可接受差距（后续迭代）

| 编号 | 来源 | 验收项 | 备注 |
|------|------|--------|------|
| P2-1 | 银行覆盖 | DE 5 家目标银行覆盖矩阵完成 | 需 Production DE 测试账户 |
| P2-2 | 字段质量 | DE Income Check / Risk Insights 字段覆盖率 | 需 Production 真实数据验证 |
| P2-3 | Y 变量 | Risk Insights 特征 IV 值分析（与违约率相关性） | 需积累 Pilot 阶段数据 |
| P2-4 | Y 变量 | Cure Rate 基准值（逾期后最终还款比例）| 需 3+ 个月 Vintage 数据 |
| P2-5 | 工程 | 100 并发 T+3 检测压力测试 | 若 50 并发通过则 P2 可推迟 |

---

## 十一、Sandbox 边界与补偿

| 局限 | 影响 | 补偿方案 |
|------|------|---------|
| Sandbox 交易为静态 Mock 数据 | Risk Insights 特征值可能为默认/空 | 申请 Production 测试账户验证 |
| Sandbox 无真实赌博/透支记录 | Gambling/Overdraft 特征无法充分测试 | 向 Tink 申请包含高风险行为的 Demo 数据集 |
| 无法模拟 PSD2 90 天自然到期 | DE C4 场景无法完整验证 | 申请 DE 真实测试账户，或与 Tink 技术支持协商模拟 |
| Expense Check 子类目在 Sandbox 覆盖有限 | 部分分类为空 | UK Production 账户验证 |

---

## 十二、下一步行动

**数据连通性（七）：**
- [ ] 按 A1 银行优先级，依次测试 UK P1 级 5 家银行 × 5 产品，填写覆盖矩阵
- [ ] 运行字段完整率审计脚本（A2），记录各银行关键字段填充率，对照阈值判定 Pass/Partial/Fail
- [ ] 向 Tink 商务申请 DE Sparkasse / ING-DiBa / Deutsche Bank Production 测试账户

**Y 变量（八）：**
- [ ] 与平台 BD 确认 BNPL 平台收款账户信息（sort_code + account_number），完善策略 1 精确匹配
- [ ] 实现还款检测管道代码，运行 B6 中 8 个测试案例，全部通过后入库
- [ ] 确定 Y=1 阈值策略（DPD ≥ 7 or DPD ≥ 14），与风控团队对齐
- [ ] 设计 T+3 定时任务调度架构（检测节奏 + 失败补偿队列）

**常规工程（九）：**
- [ ] 实现 Token 刷新中间件，覆盖 TC-T1/T2/T3 测试案例
- [ ] 实现错误处理与指数退避重试逻辑，覆盖全部 7 个错误码场景
- [ ] 运行并发压力测试（10 / 50 并发），记录 QPS 上限，设计任务队列削峰方案
- [ ] 完成 TC-S1/S2 安全与 GDPR 合规审查
- [ ] 设计 DE 市场 PSD2 SCA 到期提醒流程（D+87 节点短信/邮件提醒）

**模型准备（Pilot 阶段）：**
- [ ] 向 Tink 申请包含赌博/透支行为的 Demo 数据集（充分验证 Risk Insights 高风险特征）
- [ ] 评估 Risk Insights 300+ 特征与 RFMQTD 的映射关系，确定最终 X 变量集
- [ ] 积累 3 个 Vintage（3 个自然月）数据后，启动评分卡建模（Logistic Regression 基线）
