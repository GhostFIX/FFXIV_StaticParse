# 线上静态演示（GitHub Pages）

`https://<owner>.github.io/<repo>/` 上运行的只读演示站：直接用真实前端渲染，
但后端由浏览器内的 Mock 代替，数据来自提交在仓库里的虚构快照。

> GitHub Pages 只能托管静态文件，不能运行 FastAPI / SQLite，所以演示站是**只读**的：
> 看板、排班、进度、DPS、名册、设置页都能浏览，修改 / 导入 / 同步等写操作会提示
> 「只读的静态演示」而不会生效。

## 组成

| 路径 | 作用 |
| --- | --- |
| `web-demo/snapshot.json` | 构建时抓取的 `/api/v1` 只读快照（已脱敏：角色、区服、项目、报告、凭证） |
| `web-demo/demo-mock.js` | 浏览器端 Mock：拦截 `/api/v1/*`，按快照作答；写请求返回 403 |
| `web-demo/demo.css` | 演示说明条 + 轻量 toast |
| `scripts/build_demo_site.py` | 把 `backend/static` + 快照组装成静态站点（改相对路径、hash 路由） |
| `scripts/build_demo_snapshot.py` | 从本机数据库脱敏并重新抓取快照（需要后端依赖） |
| `.github/workflows/pages.yml` | 构建并发布到 GitHub Pages |

## 首次启用（仓库管理员）

1. 推送仓库到 GitHub；
2. 打开仓库 **Settings → Pages**；
3. **Source** 选择 **GitHub Actions**；
4. 进入 **Actions → Deploy web demo → Run workflow**（或向 `main` 推送一次）；
5. 完成后地址为 `https://<owner>.github.io/<repo>/`。

## 本地构建 / 预览

```bash
python scripts/build_demo_site.py --out dist
python -m http.server 18098 --directory dist
# 浏览器打开 http://127.0.0.1:18098/
```

构建需要仓库里的 `backend/static`、`backend/data/skills/icons` 和 `web-demo/snapshot.json`。

## 重新生成快照（含脱敏）

快照来自一个本机数据库（结构 = 当前版本的 `data/ffxivstaticparse.db`）。脚本会：

1. 用 SQLite 备份 API 复制数据库（不改原库）；
2. 脱敏：角色名 → `演示角色NN`、区服 → `演示服X`、项目名 → `演示固定队 A/B`、
   报告码 → `DEMO0001…`、清空备注 / 日备注 / 自定义链接 / 日志监控 / 审计日志，
   删除 FFLogs Client ID / Secret、会话密钥、管理员口令哈希；
3. 用脱敏库启动真实后端，抓取前端需要的全部只读接口（列表类抓全量，供前端过滤 / 分页）；
4. 全库 + 快照做泄漏扫描，命中任何原始值就中止、不写文件。

```bash
pip install -r backend/requirements.txt
python scripts/build_demo_snapshot.py --source-db "<本机数据目录>/ffxivstaticparse.db" \
    --out web-demo/snapshot.json --archive-last-project
```

`--archive-last-project` 会把最后一个项目标记为已归档，用来演示归档只读状态；不需要可去掉。
生成后重新构建站点并抽查：「进度 / DPS / 名册 / 排班」四个 Tab 与首页应正常渲染。

## 已知限制

- **只读**：没有后端，任何写操作都返回 403 并由页面提示；
- **数据是快照**：日期固定在生成时刻（当前快照为 2026-12-09），时间久了「最近两周」等
  按当前时间过滤的视图会变空，重新生成即可；
- **不含 FFLogs**：没有凭证，无法实际导入 / 补缺；相关按钮会提示只读；
- **导出 PDF / PNG / JSON 报告**在浏览器本地完成，可以正常使用；「全部战斗」与项目默认日期范围已抓取，
  自定义日期范围会提示「静态演示未收录该接口」；
- 深链接使用 hash 路由（`/#/p/1?tab=dps`），刷新不会 404；
- 仓库体积会因 `snapshot.json`（约 11 MB）增大，重建快照会产生新的 blob。
