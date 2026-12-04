# 高速绿通查验复核入口实验接口与数据契约规范

## 1. 服务定位

- **包名**：`tollappeal`
- **使用角色**：高速收费稽核运营师
- **主业务对象**：鲜活农产品绿通复核引导会话
- **主业务结果**：经互斥层哈希分流并带异常熔断保护的复核入口
- **核心指标字段**：`pass_latency_ms`（标准单位 `ms`，兼容辅助单位 `sec`，换算倍率 `1000.0`）
- **业务分区字段**：`plaza_region`

## 2. SQLite WAL 数据表清单

| 表名 | 角色 | 主键 / 唯一约束 |
| --- | --- | --- |
| `tol_edition_ledger` | 四维世代台账（lexicon/catalog/restriction/telemetry） | `PRIMARY KEY (tol_domain_slot)` |
| `tol_lexicon_rules` | 词典映射与生效时间窗规则 | `PRIMARY KEY (tol_rule_id)` |
| `tol_active_appeals` | 在线主目录记录 | `PRIMARY KEY (lane_id)` |
| `tol_staged_appeals` | 暂存待发布批次（坏行已隔离） | `PRIMARY KEY (tol_batch_id, lane_id)` |
| `tol_catalog_snapshots` | 历史目录世代全量快照 | `PRIMARY KEY (tol_generation)` |
| `tol_restriction_rules` | 禁售/停权独立约束表（不随目录回滚覆盖） | `PRIMARY KEY (lane_id, tol_win_start)` |
| `tol_telemetry_feed` | 双时点（采样/到达）遥测与实验观测流水 | 索引 `(lane_id, tol_sampled_at)` |
| `tol_issued_receipts` | 已签发回执与四维世代摘要台账 | `PRIMARY KEY (tol_receipt_id)` |
| `tol_runtime_state` | 授权凭据、Schema 版本与熔断开关状态 | `PRIMARY KEY (tol_state_key)` |

## 3. HTTP API 端点与状态码

- `GET /healthz` → `200 OK`：返回 WAL 模式、各表计数、四维世代与熔断状态。
- `GET /routes` → `200 OK`：返回全部已注册路由清单。
- `GET /api/v1/editions` → `200 OK`：返回当前四维世代号与有效 Schema。
- `GET|POST /api/v1/appeals` → `200 OK`：执行主查询，返回 `routed_entries`、词典解析（含按货类拆分的 `cargo_interpretations`）、可见性决策、分组召回轨迹（`recall.cargo_groups`、跨省拦截 `blocked_cross_province`、兜底排除 `fallback_excluded_from_experiment`）、遥测摘要及绑定世代的 `receipt`。
- `POST /api/v1/lexicon` → `200 OK` / `400 Bad Request`：写入或更新词典规则并递增 `lexicon` 世代。
- `POST /api/v1/catalog/stage` → `200 OK`：校验待发布批次，合法行写入暂存表，非法行原样返回至 `rejected`。
- `POST /api/v1/catalog/publish` → `200 OK` / `409 Conflict`：校验 `expected_generation` 乐观锁后签发新世代。
- `POST /api/v1/catalog/restore` → `200 OK` / `409 Conflict`：按历史快照恢复主目录并继续递增目录世代号，保留独立禁售约束。
- `POST /api/v1/restrictions` / `POST /api/v1/grants` / `POST /api/v1/telemetry` → `200 OK`：分别推进 `restriction` / `telemetry` 世代。授权凭据可携带 `scopes`（如 `cross_province`），仅在未撤销且处于有效窗 `[win_start, win_end)` 内时生效。
- `GET /api/v1/receipts/<receipt_id>` → `200 OK`（有效） / `409 Conflict`（世代已漂移） / `404 Not Found`。
- `POST /api/v1/receipts/<receipt_id>/feedback` → `200 OK` / `409 Conflict`（陈旧回执拦截）。

## 4. CLI 子命令约定

- `python3 -m tollappeal init-db [--force]`：建表并幂等装载 `sample_data/baseline_seed.json`。
- `python3 -m tollappeal status`：打印当前数据库状态与四维世代。
- `python3 -m tollappeal route-appeal --query "..." [--at ...] [--zone ...]`：执行单次查询并输出结构化 JSON。
- `python3 -m tollappeal demo-dirty`：一键演示脏查询退化、零结果轨迹与坏行隔离。
- `python3 -m tollappeal stage / publish / restore / verify-receipt / feedback`：直接从终端验证目录发布、回滚与回执防漂移。

## 5. 货类分组召回与跨省放宽契约

- **货类释义不并组**：同一俗称（如“活鱼水车申诉”）同时映射绿通与普货规则时，词典按 `(surface, cargo_class)` 输出独立 `cargo_interpretations`；召回层按 `cargo_class`（`green` / `general`）各自成组匹配，命中条目只归属本组，不合成一组召回。
- **召回降级层级（`relaxation_tier`）**：
  - `tier 0`：本省（请求 `zone`）严格召回，仅含本分区且非跨省入口。
  - `tier 1`：本省零命中（仅剩含糊匹配）时放宽至 `cross_province=true` 的跨省直通入口；无 `zone` 时不触发跨省放宽。
- **跨省授权闸门**：放宽前校验调用方授权 `scopes` 含 `cross_province` 且授权未撤销、处于有效窗内。无有效权限时跨省入口不进入命中，仅在 `blocked_cross_province` 留痕，召回状态为 `TOL_CROSS_PROVINCE_UNAUTHORIZED`。
- **降级标注**：获准放宽的入口在召回命中与 `routed_entries` 上同时给出 `cross_province=true`、`relaxation_tier=1` 与 `downgrade_labels=["cross_province","tier1_relaxed"]`，决策理由为 `TOL_CROSS_PROVINCE_TIER1_RELAXED_<ARM>`。
- **兜底入口不进实验**：`fallback_only=true` 的外省兜底入口在任何授权下都不参与本省实验分流，统一列入 `fallback_excluded_from_experiment`，避免样本分布漂移。
- **召回状态码**：`TOL_OK`（本省命中）、`TOL_RELAXED_OK`（跨省放宽命中）、`TOL_CROSS_PROVINCE_UNAUTHORIZED`（越权被拦）、`TOL_ZERO_RELEVANT_HITS`（无相关入口）、`TOL_ALL_MASKED` / `TOL_CORPUS_EMPTY`（可见性退化）。

