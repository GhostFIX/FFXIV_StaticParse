# 0.2.0-beta4-B1 后端契约：归档语义 + 按周排班

> 范围：仅后端 B1-1。未改动前端 `backend/static`、`deploy`、`testcase`、`Source`、
> AstrBot、Electron；无发布 / 构建 / 提交。数据库新增 `schedule_rule.week_start`
> （老库启动迁移自动补列）。

## 1. 归档（结束固定队）

`POST /api/v1/projects/{project_id}/end`（路径与请求体不变）

```json
{"ended_on": "2026-12-04"}
```

`ended_on` 可省略（默认今天，本地时区）；非法日期 422。

**语义变化**：结束 = 归档。

- 只写 `project_lifecycle.ended_on` / `ended_at`，项目切只读；
- **不再删除**任何班次、出勤（`attendance` / `occurrence_attendance`）、场次
  （`session`）、调整记录（`occurrence_meta`）或战斗（`fight`）；
- 不写归档 / 重新开启的审计日志（产品要求）；
- 写接口仍由 `ensure_project_writable` 统一 409；查看 / 导出 / 重新开启不受影响。

响应 = `ProjectOut` 字段 +：

| 字段 | 类型 | 含义 |
| --- | --- | --- |
| `archived` | bool | 已归档（= `read_only`） |
| `deleted_occurrences` | int | 恒为 `0`，保留旧契约 |
| `hidden_occurrences` | int | 当前被隐藏的「未执行未来计划」数量 |

### 1.1 归档后的可见性

`GET /projects/{id}/occurrences`、`GET /projects/{id}/calendar` 只隐藏**未执行的
未来计划**，规则：

```text
occ_date > ended_on
AND kind == "scheduled"
AND 没有匹配的实际场次（session / fight）
AND 没有出勤或调整记录（occurrence_attendance / occurrence_meta）
AND 没有调班（moved_from_start）
AND 没有备注（note）
```

满足条件的班次不出现在列表 / 日历里；数据仍在库中，重新开启即恢复可见。
有日志的实际班次、人工确认 / 调班 / 加练 / 取消、有出勤记录或备注的班次在归档后
**照常返回**（只读）。日历仍会返回实际场次（session），不会因为隐藏计划而消失。

`GET /calendar` 顶层新增：

| 字段 | 类型 | 含义 |
| --- | --- | --- |
| `archived` | bool | 项目是否已归档 |
| `ended_on` | str \| null | 归档日期 |

`ProjectOut` 新增 `archived: bool`；`ended_on` / `read_only` 语义不变。

### 1.2 重新开启

`POST /api/v1/projects/{project_id}/reopen`（路径不变）

- 清除 `ended_on`，恢复可写；
- **不删除、不重建**已有班次（归档期间隐藏的计划立即恢复可见）；
- 从 `max(本周一, ended_on + 1)` 起幂等补齐缺失计划，已有 `start_at` 全部跳过，
  不会重复；归档日之后没有生成过计划的周会被补上；
- 响应 = `ProjectOut` + `archived: false`、`regenerated: N`。

## 2. 按周排班覆盖

### 2.1 数据

`schedule_rule.week_start`（`TEXT`，`YYYY-MM-DD`，NULL 允许）：

- `NULL` = 全局默认规则；
- 非空 = 只对「该日期所在 ISO 周」生效的覆盖规则（写入时归一化到周一）。

老库在启动时由 `ensure_schema_migrations` 执行：

```sql
ALTER TABLE schedule_rule ADD COLUMN week_start VARCHAR(10);
```

历史行保持 `NULL`（= 全局），无需数据回填。

### 2.2 生成口径

对区间内每一天：

- 该天所在周存在覆盖规则 → **只用**该周覆盖规则；
- 否则 → 使用全局规则。

已有的 `effective_from` / `effective_to` 仍逐条生效；同一个 `start_at` 只生成一条。
`PUT` / 回填 / Day1 变更 / 重新开启都走同一套生成，按 `start_at` 去重，幂等。

### 2.3 规则 API

`RuleOut` 新增：

| 字段 | 类型 | 含义 |
| --- | --- | --- |
| `week_start` | str \| null | 覆盖周（周一）；全局行 / 全局回退为 null |
| `override` | bool | 本次返回的规则是否来自该周覆盖 |

`GET /projects/{id}/schedule/rules`

- 不带参数：返回全局规则（旧契约不变）；
- `?week=YYYY-MM-DD`：返回该周**生效**规则——有覆盖返回覆盖行（`override=true`），
  否则回退全局（`override=false`）。任意日期会归一化到所在周的周一。

`PUT /projects/{id}/schedule/rules`

```jsonc
// 替换全局（旧用法）
{"rules": [{"weekday": 1, "start_minute": 754, "end_minute": 814}]}

// 只替换某一周；也可用 ?week=YYYY-MM-DD
{"week_start": "2027-01-04",
 "rules": [{"weekday": 1, "start_minute": 755, "end_minute": 815}]}

// 删除该周覆盖 -> 回退全局
{"rules": []}
```

- 带 `week` / `week_start`：只删该周覆盖行，不动全局与其他周；随后只重建该周
  未执行的计划；
- 不带：替换全局规则，清掉未来未执行的计划后按「当前生效规则」重新补齐
  （覆盖周仍用各自的覆盖规则）；有实际 / 出勤 / 调整的班次保留；
- `?week=` 与请求体 `week_start` 同时给且不一致 → 422；非法日期 → 422。

### 2.4 按周重建

`POST /projects/{id}/schedule/regenerate?week=YYYY-MM-DD`
（也可用 `{"week_start": "YYYY-MM-DD"}`；两者都没有 → 422）

只处理该 `[周一, 周日]`：

- 计划班次 `start_at` 仍在规则槽 → 更新 `end_at` / `rule_id`；
- 不在规则槽 → 删除（返回 `removed`）；
- 实际场次 / 出勤 / 调整记录 / 调班 / 备注 / 非 `scheduled` 状态的班次 → 保留；
- 补该周缺失的槽（返回 `added`）；
- 其他周完全不动；重复调用幂等。

响应：

```json
{"week_start": "2027-01-04", "from": "2027-01-04", "to": "2027-01-10",
 "added": 1, "removed": 1, "updated": 0, "kept": 2, "preserved": 3}
```

`PUT ?week=` 会自动执行同一服务；`POST` 端点用于手动重试 / 修正。

## 3. 变更文件

后端：

- `app/models.py`：`ScheduleRule.week_start`。
- `app/core/db.py`：启动迁移补 `schedule_rule.week_start`。
- `app/services/schedule.py`：按周规则解析、`desired_slots`、按周重建
  `regenerate_week`、未执行计划清理 `delete_unexecuted_plans`。
- `app/services/lifecycle.py`：归档不删数据、隐藏未执行计划、重新开启幂等补齐。
- `app/services/attendance.py`：`protected_occurrence_ids`（实际 / 调整保护口径）、
  日历隐藏与归档字段。
- `app/services/snapshot.py`：规则快照带 `week_start`；顺带修复有出勤记录时
  `attendance` 计数 `dict()` 解包 3 元组的报错（导出 500）。
- `app/api/schedule.py`：`GET/PUT rules?week=`、按周重建端点、列表隐藏。
- `app/api/projects.py`：归档不删数据、去掉归档 / 重新开启审计、响应字段。
- `app/schemas.py`：`RuleOut.week_start/override`、`RulesPutIn.week_start`、
  `WeekRegenerateIn/Out`、`ProjectOut.archived`。
- `docs/schema.sql`：`schedule_rule.week_start`。

测试：

- `tests/test_lifecycle018.py`：改写为归档语义（结束 0 删除、只隐藏未执行未来、
  重新开启恢复可见且不重复、未来归档后幂等补齐）。
- 新增 `tests/test_beta4b1_archive_week.py`：按周 1234 vs 1235、全局回退、
  覆盖删除回退、全局变更保留覆盖、按周重建保护实际 / 调整 / 加练与其他周、
  参数校验、老库迁移。

## 4. 验证

```text
cd backend
.venv/Scripts/python.exe -m pytest -q
# 218 passed
```

## 5. 边界与未做项

- 归档隐藏只作用于 `GET /occurrences` 与 `GET /calendar`；直接按 id 读
  `GET /occurrences/{id}` 仍可查看（只读），便于归档前已打开的页面不报错。
  备份导出仍包含全部数据（归档 = 保留数据，不是删除）。
- 隐藏判定中的「人工调整」包含备注；有备注的计划不会在归档后隐藏。
- 全局 `PUT rules` 会重建未来未执行计划（包括覆盖周的相同槽位），有实际 /
  出勤 / 调整记录的班次不会被删；覆盖周最终仍按自己的规则生成。
- 归档 / 重新开启按要求不写审计；规则变更 / 按周重建仍写 `audit_log`。
- 未新增 `week_start` 的索引；当前查询按 `project_id` + 周过滤，数据量在周规则
  规模（<20 行）内不构成瓶颈。
- 未改动前端；前端需读取 `RuleOut.override` / `week_start`、`calendar.archived`
  与项目 `archived` 字段。
