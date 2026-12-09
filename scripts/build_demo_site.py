#!/usr/bin/env python
"""Build the static, read-only web demo (for GitHub Pages).

The demo reuses the real frontend from ``backend/static`` and replaces the
FastAPI backend with a browser-side mock (``web-demo/demo-mock.js``) that serves
a JSON snapshot captured from a demo database running the real backend.

What this script changes in the copied frontend:

* absolute ``/static/...`` asset URLs -> relative URLs (Pages sub-path safe)
* path based routing (``/manage``, ``/p/1?tab=dps``) -> hash routing
  (``#/manage``, ``#/p/1?tab=dps``), so deep links never hit a 404
* backup download links -> a toast, since there is no backend to download from
* injects ``demo-mock.js`` / ``demo.css`` and the demo banner

Usage:
    python scripts/build_demo_site.py --out dist

The output directory is a complete static site; the Pages workflow uploads it.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_STATIC = ROOT / "backend" / "static"
DEFAULT_SKILL_ICONS = ROOT / "backend" / "data" / "skills" / "icons"
DEFAULT_SNAPSHOT = ROOT / "web-demo" / "snapshot.json"
DEFAULT_ASSETS = ROOT / "web-demo"

FAVICON = (
    "<link rel=\"icon\" href=\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg'"
    " viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='14' fill='%231f2229'/%3E"
    "%3Ctext x='32' y='43' font-size='28' font-family='sans-serif' font-weight='bold'"
    " fill='%23e8734a' text-anchor='middle'%3EFF%3C/text%3E%3C/svg%3E\">"
)

BANNER = """<div class="demo-banner" role="note">
  <span><strong>线上静态演示</strong> · 全部角色 / 区服 / 项目 / 报告均为虚构数据 · 数据快照 {date}</span>
  <span class="sep">|</span>
  <span>只读快照：修改、导入、同步等写操作不会生效</span>
  <span class="sep">|</span>
  <a href="{repo}" target="_blank" rel="noopener noreferrer">源码仓库</a>
  <span>·</span>
  <a href="{repo}/releases" target="_blank" rel="noopener noreferrer">下载桌面版</a>
</div>"""


def die(message: str) -> None:
    print(f"[build-demo] ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def replace_once(text: str, old: str, new: str, *, label: str) -> str:
    count = text.count(old)
    if count != 1:
        die(f"{label}: expected exactly 1 occurrence, found {count}:\n{old[:200]}")
    return text.replace(old, new)


def snapshot_date(snapshot: Path) -> str:
    """从快照 meta 里取生成日期（YYYY-MM-DD），用于横幅提示数据时点。"""
    head = snapshot.read_text(encoding="utf-8", errors="ignore")[:600]
    match = re.search(r'"generated_at"\s*:\s*"(\d{4}-\d{2}-\d{2})', head)
    return match.group(1) if match else ""


def build_index(static_dir: Path, assets_dir: Path, out: Path, repo_url: str, date_text: str) -> None:
    html = read(static_dir / "index.html")
    html = replace_once(html, "<title>FFXIV固定队工具</title>",
                        "<title>FFXIV固定队工具 · 线上静态演示</title>", label="index.html title")
    html = replace_once(html, "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1.0\">",
                        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1.0\">\n"
                        + FAVICON, label="index.html favicon")
    html = replace_once(
        html,
        '<link rel="stylesheet" href="/static/app.css">',
        '<link rel="stylesheet" href="app.css">\n'
        '<link rel="stylesheet" href="demo.css">',
        label="index.html stylesheet",
    )
    html = replace_once(
        html,
        '<script defer src="/static/vendor/html2canvas.min.js"></script>',
        '<!-- 静态演示：必须在 app.js 之前同步安装 fetch mock -->\n'
        '<script src="demo-mock.js"></script>\n'
        '<script defer src="vendor/html2canvas.min.js"></script>',
        label="index.html mock injection",
    )
    for name in ("jspdf.umd.min.js", "jszip.min.js"):
        html = replace_once(
            html,
            f'<script defer src="/static/vendor/{name}"></script>',
            f'<script defer src="vendor/{name}"></script>',
            label=f"index.html vendor {name}",
        )
    html = replace_once(
        html,
        '<script type="module" src="/static/js/app.js"></script>',
        '<script type="module" src="js/app.js"></script>',
        label="index.html app entry",
    )
    html = replace_once(
        html,
        "</header>",
        "</header>\n" + BANNER.format(repo=repo_url, date=date_text or "—"),
        label="index.html banner",
    )
    write(out / "index.html", html)


def rewrite_app_js(text: str) -> str:
    old_route = """function currentRoute() {
  const path = location.pathname.replace(/\\/+$/, "") || "/";
  if (path === "/manage") return { view: "manage", id: null, tab: null };
  const project = /^\\/p\\/(\\d+)$/.exec(path);
  if (project) {
    const tab = new URLSearchParams(location.search).get("tab") || "kanban";
    return { view: "project", id: Number(project[1]), tab };
  }
  return { view: "unknown", id: null, tab: null };
}"""
    new_route = """function currentRoute() {
  // 静态演示：路径路由改为 hash 路由（#/manage、#/p/1?tab=dps），
  // GitHub Pages 子路径下刷新也不会 404。
  const raw = (location.hash || "").replace(/^#/, "");
  const [pathPart, queryPart] = raw.split("?");
  const path = (pathPart || "/manage").replace(/\\/+$/, "") || "/";
  const params = new URLSearchParams(queryPart || "");
  if (path === "/manage" || path === "/") return { view: "manage", id: null, tab: null };
  const project = /^\\/p\\/(\\d+)$/.exec(path);
  if (project) {
    return { view: "project", id: Number(project[1]), tab: params.get("tab") || "kanban" };
  }
  return { view: "unknown", id: null, tab: null };
}"""
    text = replace_once(text, old_route, new_route, label="app.js currentRoute")
    text = replace_once(text, '    history.replaceState({}, "", "/manage");',
                        '    history.replaceState({}, "", "#/manage");', label="app.js logout replaceState")
    text = replace_once(text, '            history.pushState({}, "", `/p/${p.id}`);',
                        '            history.pushState({}, "", `#/p/${p.id}`);',
                        label="app.js create project pushState")
    text = replace_once(text, '  if (href === location.pathname + location.search) {',
                        '  if (href === (location.hash || "").replace(/^#/, "")) {',
                        label="app.js click route compare")
    text = replace_once(text, '  history.pushState({}, "", href);',
                        '  history.pushState({}, "", "#" + href);',
                        label="app.js click pushState")
    text = replace_once(text, '    if (location.pathname === "/manage") return;',
                        '    if ((location.hash || "").replace(/^#/, "") === "/manage") return;',
                        label="app.js brand route compare")
    text = replace_once(text, '    history.pushState({}, "", "/manage");',
                        '    history.pushState({}, "", "#/manage");',
                        label="app.js brand pushState")
    text = replace_once(text, '    window.location.href = "/api/v1/admin/backup/full";',
                        '    toast("静态演示环境不支持下载备份文件", true);',
                        label="app.js backup download")
    return text


def rewrite_project_js(text: str) -> str:
    text = replace_once(text, '        history.replaceState({}, "", `/p/${id}?tab=progress`);',
                        '        history.replaceState({}, "", `#/p/${id}?tab=progress`);',
                        label="project.js sessions redirect")
    text = replace_once(
        text,
        '            const tab = new URLSearchParams(location.search).get("tab") || "kanban";',
        '            const tab = new URLSearchParams((location.hash.split("?")[1] || "")).get("tab") || "kanban";',
        label="project.js unlock tab",
    )
    text = replace_once(text, '    window.location.href = `/api/v1/projects/${project.id}/backup`;',
                        '    toast("静态演示环境不支持导出项目备份", true);',
                        label="project.js project backup")
    return text


def rewrite_ui_js(text: str) -> str:
    text = replace_once(text, '  if (target === location.pathname + location.search) {',
                        '  if (target === (location.hash || "").replace(/^#/, "")) {',
                        label="ui.js navigate compare")
    text = replace_once(text, '  history.pushState({}, "", target);',
                        '  history.pushState({}, "", "#" + target);',
                        label="ui.js navigate pushState")
    return text


def rewrite_roster_js(text: str) -> str:
    return replace_once(text, 'const ICON_BASE = "/static/icons/jobs/";',
                        'const ICON_BASE = "./icons/jobs/";', label="roster.js icon base")


def rewrite_dps_js(text: str) -> str:
    old = '"/skill-icons/${'
    count = text.count(old)
    if count < 1:
        die("dps.js: no skill icon references found")
    return text.replace(old, '"./skill-icons/${')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, help="output directory for the static site")
    parser.add_argument("--static-dir", default=str(DEFAULT_STATIC))
    parser.add_argument("--skill-icons", default=str(DEFAULT_SKILL_ICONS))
    parser.add_argument("--snapshot", default=str(DEFAULT_SNAPSHOT))
    parser.add_argument("--assets-dir", default=str(DEFAULT_ASSETS))
    parser.add_argument("--repo-url", default="https://github.com/GhostFIX/FFXIV_StaticParse")
    args = parser.parse_args()

    out = Path(args.out).resolve()
    static_dir = Path(args.static_dir).resolve()
    skill_icons = Path(args.skill_icons).resolve()
    snapshot = Path(args.snapshot).resolve()
    assets_dir = Path(args.assets_dir).resolve()

    for path, label in ((static_dir, "static dir"), (snapshot, "snapshot"),
                        (assets_dir / "demo-mock.js", "demo-mock.js")):
        if not path.exists():
            die(f"{label} not found: {path}")

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    # 1. assets
    shutil.copy2(static_dir / "app.css", out / "app.css")
    shutil.copytree(static_dir / "vendor", out / "vendor")
    shutil.copytree(static_dir / "icons", out / "icons")
    if skill_icons.exists():
        shutil.copytree(skill_icons, out / "skill-icons")
    shutil.copy2(assets_dir / "demo.css", out / "demo.css")
    shutil.copy2(assets_dir / "demo-mock.js", out / "demo-mock.js")

    # 2. frontend modules (rewritten copies)
    js_out = out / "js"
    js_out.mkdir()
    for source in sorted((static_dir / "js").glob("*.js")):
        text = read(source)
        if source.name == "app.js":
            text = rewrite_app_js(text)
        elif source.name == "project.js":
            text = rewrite_project_js(text)
        elif source.name == "ui.js":
            text = rewrite_ui_js(text)
        elif source.name == "roster.js":
            text = rewrite_roster_js(text)
        elif source.name == "dps.js":
            text = rewrite_dps_js(text)
        write(js_out / source.name, text)

    # 3. index.html
    build_index(static_dir, assets_dir, out, args.repo_url.rstrip("/"), snapshot_date(snapshot))

    # 4. data snapshot
    (out / "data").mkdir()
    shutil.copy2(snapshot, out / "data" / "snapshot.json")

    # 5. GitHub Pages: no Jekyll processing
    (out / ".nojekyll").write_text("", encoding="utf-8")

    total = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    files = sum(1 for f in out.rglob("*") if f.is_file())
    print(f"[build-demo] built {out}")
    print(f"[build-demo] {files} files, {total / 1e6:.2f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
