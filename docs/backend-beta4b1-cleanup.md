# 0.2.0-beta4-B1 后端清理契约（时间线 note / 标签 / 预览并发）

> 范围：仅后端 B1 清理。未改动前端 `backend/static`、`deploy`、`testcase`、`Source`、
> AstrBot、Electron；无发布 / 构建 / 提交。数据库结构未变。

## 1. 时间线行不再返回 `note`

`GET /api/v1/projects/{project_id}/timeline` 的每个 `rows[]` 现在固定为：

```json
{
  "position": "H1",
  "max_concurrency": 2,
  "members": [{"character_id": 1, "name": "Alice", "color": "#4a9de8"}],
  "lanes": []
}
```

- 删除行级 `note`（旧值形如 `"同时 2 人"` / `"同时 3 人"`）。
- **不改** `max_concurrency`，行内并发人数仍由它表达；前端如需文案，用
  `max_concurrency` 自行渲染，或读 `lanes.length` / `clusters[].count`。
- 本次只删时间线**行**的 note；occurrence（`OccurrenceOut.note`）、项目
  （`ProjectOut.note`）、规则、名册、场次等既有 note 字段全部保留。

前端契约：旧前端若读取 `row.note` 会拿到 `undefined`，必须改为可选 / 不再读取；
不要据此判断“没有并发”。

## 2. 统一标签

标签仍只做「代码 → 展示文案」，原始代码字段（`state` / `status` / `kind` /
`cover` / `full`）不变。

### 2.1 班次状态

| 字段 | code | 标签 |
| --- | --- | --- |
| `state_label` | `scheduled` | `待开始` |
| `short_label`（日历格子） | `scheduled` | `待开` |
| `state_label` / `status_label` | `ended` / `completed` | `已结束` |
| `status_label` | `scheduled` | `待开始` |

- `scheduled` 不再显示「计划」，避免和 `kind_label=计划班次`、`practice_planned
  =计划加练` 混用。
- `ended` / `completed` 是展示层结束态别名：当前状态机不会主动产出这两个 code，
  但历史 / 外部数据给出时会映射为「已结束」。
- 其余状态文案不变：`confirmed=已确认`、`rescheduled=调班`、`canceled=取消`、
  `full=全员`、`short=缺员`、`no_record=未出勤 / 无记录` 等。

### 2.2 班次 / 场次类型（kind）

`OccurrenceOut.kind_label`、`SessionOut.kind_label`、日历 `entries[].kind_label`
统一由 `app/services/labels.py` 的 `KIND_LABEL` 生成。

| 语义 code | 标签 | 兼容的原始 code |
| --- | --- | --- |
| `planned` | `计划班次` | `scheduled` |
| `actual` | `实际班次` | `confirmed`（occurrence）、`raid`（session） |
| `extra` | `加练` | `extra`、`practice`（session） |
| `temp` | `临时加练` | `temp`（预留） |

- `rescheduled → 调班`、`canceled → 取消`、`mixed → 混合`、`unknown → 未判定`。
- 未知 code 原样返回，不吞掉新枚举。
- 前端应优先使用后端 `kind_label`，不要再维护 `ui.js` 里的 `kindBadge` 映射。

### 2.3 覆盖（cover）

`OccurrenceOut.cover_label`、`SessionOut.cover_label`、`FightOut.cover_label`
由 `cover_label(cover, covered, total=8)` 生成；覆盖键仍是
`full` / `short` / `none`（`partial` 仅旧数据兼容）。

| cover | 已覆盖位置 | `cover_label` |
| --- | --- | --- |
| `full` | 8 | `全员 8/8` |
| `short` | 6 | `缺员 6/8` |
| `none` | 0 | `无队员 0/8` |

- `covered` 为 8 个固定位置里实际有人的数量，不是参战人数；第 9 人 / 路人不增加。
- `cover_label` 是展示用字符串；需要样式 / 过滤时仍读 `cover` / `full` /
  `missing_positions`。

## 3. 报告预览并发设置

### 3.1 设置

全局 `AppSetting` 键：`preview_concurrency`（项目无关，不按项目分键）。

- 默认 `3`；合法范围 `1..6`，最大 6。
- `GET /api/v1/admin/settings` 返回 `preview_concurrency`；未设置 = 3，
  库内非法 / 越界值读取时收敛（`99 → 6`、`abc → 3`）。
- `PUT /api/v1/admin/settings`：

```json
{"preview_concurrency": 3}
```

  Pydantic 校验 `1..6`，越界返回 `422`；校验失败不会覆盖已保存值。
- 与 FFLogs 凭证无关：仍只使用同一套 `client_id` / `client_secret` / token，
  不需要多份凭证。

### 3.2 预览 enrichment

`GET /api/v1/projects/{project_id}/reports/preview` 为当前页最多 20 份报告补
`fights { encounterID name }` 时：

- 先用内存缓存判断哪些报告真正需要请求（缓存命中不占并发 / 不占 20 份预算）；
- 待补报告按 FFLogs 页面顺序去重后提交；
- 用 `ThreadPoolExecutor(max_workers=preview_concurrency)` 有界并发，最多 6；
- 同一个 FFLogs client / token；工作线程只做 HTTP 调用，**不访问 SQLAlchemy
  session**；数据库读取（设置、已导入集合）都在主线程完成后才进入线程池；
- 缓存读写加锁；响应按原 FFLogs 顺序组装，并发完成顺序不影响 `reports[]` 顺序；
- `preview_concurrency=1` 走串行路径，不创建线程池；
- 单份报告失败只记日志、该报告 `encounter_id/name=null`，不影响整页预览。

## 4. 变更文件

后端：

- `app/services/timeline.py`：删除行级 `note`。
- `app/services/labels.py`：`scheduled → 待开始`、`ended/completed → 已结束`、
  `KIND_LABEL`、`COVER_LABEL`、`cover_label()`。
- `app/services/attendance.py`：状态标签、occurrence `kind_label` / `cover_label`、
  日历 session `kind_label`。
- `app/schemas.py`：`SettingsIn/Out.preview_concurrency`、`OccurrenceOut.kind_label/
  cover_label`、`SessionOut.kind_label/cover_label`、`FightOut.cover_label`。
- `app/services/prefs.py`：`preview_concurrency` 全局键的默认 / 收敛 / 读写。
- `app/api/auth.py`：`/admin/settings` GET/PUT。
- `app/api/reports.py`：预览 enrichment 有界并发 + 线程安全缓存。
- `app/api/fights.py`：场次 / 单场 `kind_label` / `cover_label`。

测试：

- 新增 `tests/test_beta4b1_cleanup.py`（6 个用例：时间线、标签映射、occurrence /
  session / fight 标签、设置默认/校验/收敛/持久化、并发上限/顺序/缓存、并发 1）。
- 更新 `tests/test_v020.py`：时间线行无 `note`。
- 更新 `tests/test_beta4a.py`、`tests/test_v016.py`：`scheduled` 标签改为
  `待开始` / `待开`。
- 更新 `tests/test_encounter018.py`：默认并发下预览调用集合稳定，响应顺序仍严格。

## 5. 验证

```text
cd backend
.venv/Scripts/python.exe -m pytest -q
```

## 6. 已知边界 / 前端待办

- 前端 `static/js/ui.js` 的 `kindBadge`、`static/js/project.js` 的
  `CAL_STATE_LABEL` / `CAL_STATE_SHORT` 仍内置旧文案（`scheduled: 计划`）；
  本次未改前端。前端应优先读后端 `state_label` / `kind_label` / `cover_label`。
- 前端若读取时间线 `row.note`，需改为不读；行内并发信息用 `max_concurrency`。
- `temp` 目前是标签预留键；数据库 `schedule_occurrence.kind` 仍只有
  `scheduled/confirmed/rescheduled/extra/canceled`，没有新增 `temp` 值。
- `ended` / `completed` 只是标签别名，不改变 occurrence 状态机输出。
