# 0.2.0-beta4-A 后端契约说明

> 本文件记录 beta4-A 后端契约与验收修复；前端静态 JS/CSS 只做了验收问题修复
> （见第 5 节）。部署、Source、AstrBot、Electron、testcase 数据库均未改动。
> 无版本发布、无构建产物、无提交。

## 1. 过本快照（ProjectOut）

首杀时冻结，后续 post-kill 战斗只增长 active 指标，不再改写 `clear_*`。

| 字段 | 含义 |
| --- | --- |
| `active_span_days` | 最早非小怪战斗 → 最晚非小怪战斗的本地自然日差；无战斗 = 0 |
| `active_effective_ms` | 全部非小怪战斗 `dur_ms` 之和 |
| `clear_span_days` | 首次战斗日 → 首杀日（本地自然日，>=0）；无击杀 = `null` |
| `clear_effective_ms` | 首次战斗 → 首杀（含首杀那场）非小怪 `dur_ms` 之和；无击杀 = `null` |
| `clear_snapshot_at` | 快照写入时间（UTC 毫秒）；无击杀 = `null` |
| `clear_snapshot_version` | 快照口径版本，当前 = 1 |

持久化列（`project` 表，启动时自动 `ALTER TABLE` 补列）：

* `clear_span_days`
* `clear_effective_ms`
* `clear_snapshot_at`
* `clear_snapshot_version`（`NOT NULL DEFAULT 1`）
* `clear_first_kill_at`（内部字段，用于识别首杀变化）

重算时机：

* 报告导入 / 批量导入 / 报告重新同步（都走 `services/importer.import_report`）；
* 报告删除（首杀可能回滚）；
* 旧存档导入；
* 启动时给已有击杀、但没有快照的旧项目回填；
* 其他调用 `services/clear_snapshot.refresh_clear_snapshot` 的写路径。

比较的是「候选值 vs 已存值」：只追加首杀之后的战斗时，候选值不变，不会写库，
`clear_snapshot_at` 保持不变。

## 2. 鉴权 / 设置

* `POST /api/v1/admin/password` 修改口令后：
  * 提升 `admin_session_version`，所有旧管理员 Cookie 立即失效（项目口令 Cookie 不受影响）；
  * 响应删除 `ffxivstaticparse_admin` Cookie；
  * 返回 `sessions_invalidated=true`、`cookie_cleared=true`、`reauth_required=true`、`session_version`。
* `GET /api/v1/admin/settings` 新增 `fflogs_client_secret_set`（与既有 `secret_set` 同义），
  只表示是否已配置，永不返回 secret 内容。
* `GET /api/v1/system/fflogs-status` 也附带 `secret_set`。
* 开机自启后端保持不变，未新增任何自启逻辑。

## 3. 排班接口

### 3.1 修复 500

根因：一个班次（`schedule_occurrence`）可能匹配多场 `session`；`rebuild_sessions`
刷新自动出勤时对同一 `(occurrence_id, character_id)` 重复 INSERT，触发
`attendance` 唯一约束，导致「恢复默认 / 临时加练」等调用 500。

修复：`services/sessionizer._refresh_attendance` 按 `occurrence_id` 聚合多场 session 的
在场人员并集，每人只写一行。

### 3.2 临时加练载荷

`POST /api/v1/projects/{project_id}/occurrences` 保留旧载荷：

```json
{"action": "extra", "start_at": 1790000000000, "end_at": 1790003600000}
```

新增普通创建载荷（`kind=extra`）：

```json
{"date": "2026-12-10", "start": "21:00", "end": "22:00", "kind": "extra"}
{"occ_date": "2026-12-10", "start_at": 1790000000000, "end_at": 1790003600000, "kind": "extra"}
{"date": "2026-12-10", "start": "21:00", "duration_minutes": 60, "kind": "extra"}
```

`start` / `end` 支持 `HH:MM`、ISO 时间、毫秒时间戳。非法时间 / 结束早于开始返回
422，重复时间返回 409，不再出现 500。

`POST /api/v1/occurrences/{id}/reset` 保持原请求形状；多场 session 和调班还原冲突
（409）都已覆盖回归测试。

## 4. 任务与标签契约

* `GET /api/v1/jobs`、`GET /api/v1/jobs/{id}` 每项新增：
  * `kind_label`：`import_reports` → `日志导入`、`roster_pull` → `名册拉取` 等；
  * `status_label`：`running` → `进行中`、`done` → `已完成`、`error` → `失败`。
  * 不包含任何 DPS 拉取任务类型。
* `ProjectOut.access_label`、`ProjectAccessOut.access_label`：`公开` / `口令` / `仅管理员`。
* `OccurrenceOut.status_label`：`待开始` / `已确认` / `调班` / `取消`（0.2.0-beta4-B1
  清理起 `scheduled` 不再显示「计划」，见 `docs/backend-beta4b1-cleanup.md`）。
* `AttendanceOut.status_label`：`应到` / `实到` / `请假` / `缺席` / `替补`。
* 以上均为新增字段，未重命名任何既有键。

## 5. beta4-A 验收修复（战斗覆盖 / 加练删除 / 参战浮层）

### 5.1 单场八位置覆盖

`GET /api/v1/projects/{project_id}/fights`、`GET /api/v1/fights/{fight_id}` 每项新增：

| 字段 | 含义 |
| --- | --- |
| `cover` | `full` = 8 个位置都有人；`short` = 有队员参战但缺位置；`none` = 没有队员参战 |
| `missing_positions` | 该场缺失的位置（MT/ST/H1/H2/D1–D4） |
| `participants` | 该场参战者：`name` / `job_label` / `position` / `role` / `is_member` / `is_guest` / `icon` |
| `roster_cover` | 兼容字段，同步为同一 `cover` 结果（不再是全体名册 id 比较） |

覆盖口径：`FightParticipant.character_id` ∩ **该场日期当天在队队员**，位置取当天
有效名册位置（`session_position` 覆盖优先）。名册 9 人、上场 8 人但 8 个位置齐全时
是 `full`，不会再显示缺员。`services/coverage.fight_views` / `refresh_fight_covers`
同时供导入、名册回填与 API 复用。

### 5.2 删除临时加练

`DELETE /api/v1/occurrences/{occurrence_id}`：

* 仅 `kind=extra` 可删，返回 `204`；关联的 `attendance` / `occurrence_attendance` /
  `occurrence_meta` 由外键级联删除，随后 `rebuild_sessions` 重新挂场次。
* 计划 / 已确认 / 调班班次返回 `422`（只能调整或取消）。

### 5.3 前端验收修复（静态文件）

* 项目卡片：去掉 TH/DPS 之间的竖线分隔，8 个职业图标两行居中；首次过本跨度红色加粗。
* 新建项目 Day1 改成显式 `yyyy/mm/dd` 文本框（接受 `/` 或 `-`）。
* 日历：临时加练可删除（内置确认弹窗）；调整弹窗隐藏手动「实到」列，保留 API 兼容，
  并提示实到将由日志判定；无实到记录的计划班次不再显示缺员。
* 战斗记录：单场「参战」整格可点，浮层显示姓名 / 职业 / 位置 / 队员或路人标记。
* 进度页范围改为 全部 / 最近一周 / 最近两周 / 30天，默认全部。
* DPS 页先同步渲染页头 / Tab / 占位，不再被摘要或偏好请求阻塞。
* 设置页：访问控制移入项目信息左下；日志导入左右两栏输入在上、说明与按钮在下，
  按钮等宽；导入按钮定位改为滚动到视口中央。
