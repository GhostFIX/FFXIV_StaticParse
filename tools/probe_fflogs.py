#!/usr/bin/env python3
"""FFLogs V2 探针（仅标准库，无需安装依赖）

目的：在上手写服务之前，用一份真实的公开报告把三件事一次性问清楚：
  1. report.rankings 对 wipe（未击杀）到底返不返回数据、返回到什么程度；
  2. rankings 的 JSON 结构（字段名），以及各指标（dps/rdps/ndps/cdps）是否可用；
  3. table(DamageDone) 的 entries 里有哪些字段，能否自算 aDPS（total / activeTime）。

用法：
  python tools/probe_fflogs.py --report <报告码或链接> \
      --client-id <CLIENT_ID> --client-secret <CLIENT_SECRET> [--host cn|www]

凭证也可以在环境变量里给：FFLOGS_CLIENT_ID / FFLOGS_CLIENT_SECRET
输出：终端摘要 + probe-out/ 下的原始 JSON（便于事后核对字段）。
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

HOSTS = {"cn": "https://cn.fflogs.com", "www": "https://www.fflogs.com"}
METRICS = ["dps", "rdps", "ndps", "cdps"]


def parse_report_code(raw: str) -> str:
    raw = (raw or "").strip()
    m = re.search(r"/reports/([A-Za-z0-9]+)", raw)
    return m.group(1) if m else raw


def http_json(url: str, payload: dict | None, headers: dict) -> dict:
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:800]
        raise SystemExit(f"HTTP {e.code} @ {url}\n{body}") from None


def get_token(host: str, client_id: str, client_secret: str) -> str:
    basic = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    body = urllib.parse.urlencode({"grant_type": "client_credentials"}).encode()
    req = urllib.request.Request(
        f"{host}/oauth/token",
        data=body,
        headers={"Authorization": f"Basic {basic}", "Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        out = json.loads(resp.read().decode("utf-8"))
    token = out.get("access_token")
    if not token:
        raise SystemExit(f"取 token 失败：{out}")
    return token


def gql(host: str, token: str, query: str, variables: dict) -> dict:
    out = http_json(
        f"{host}/api/v2/client",
        {"query": query, "variables": variables},
        {"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    if out.get("errors"):
        raise SystemExit("GraphQL 错误：" + json.dumps(out["errors"], ensure_ascii=False)[:1200])
    return out.get("data") or {}


REPORT_Q = """
query ($code: String!) {
  reportData {
    report(code: $code) {
      code title startTime endTime revision visibility
      zone { id name }
      fights(killType: Encounters) {
        id kill name startTime endTime encounterID
        bossPercentage fightPercentage lastPhase
        friendlyPlayers
      }
      masterData { actors(type: "player") { id name server subType } }
    }
  }
}"""

RANK_Q = """
query ($code: String!) {
  reportData {
    report(code: $code) {
      rankings(compare: Parses, playerMetric: %s)
    }
  }
}"""

TABLE_Q = """
query ($code: String!, $fightIDs: [Int]) {
  reportData {
    report(code: $code) {
      table(dataType: DamageDone, fightIDs: $fightIDs, hostilityType: Friendlies, viewBy: Source)
    }
  }
}"""


def walk_fight_ids(node, found: set) -> None:
    """递归找出 JSON 里所有形似 fightID 的字段，用来判断 rankings 覆盖了哪些战斗。"""
    if isinstance(node, dict):
        for k, v in node.items():
            if k.lower() in ("fightid", "fight_id") and isinstance(v, int):
                found.add(v)
            walk_fight_ids(v, found)
    elif isinstance(node, list):
        for v in node:
            walk_fight_ids(v, found)


def sample_keys(node, depth: int = 0, max_depth: int = 3) -> list[str]:
    """打印结构里的字段名（避免把整份 JSON 糊在终端上）。"""
    keys: list[str] = []
    if depth > max_depth:
        return keys
    if isinstance(node, dict):
        for k, v in node.items():
            keys.append("  " * depth + k + ("" if not isinstance(v, (dict, list)) else " …"))
            keys.extend(sample_keys(v, depth + 1, max_depth))
    elif isinstance(node, list) and node:
        keys.extend(sample_keys(node[0], depth, max_depth))
    return keys


def main() -> int:
    ap = argparse.ArgumentParser(description="FFLogs V2 探针：验证 rankings / table 对 wipe 的可用性")
    ap.add_argument("--report", required=True, help="报告码或 logs 链接")
    ap.add_argument("--client-id", default=os.environ.get("FFLOGS_CLIENT_ID", ""))
    ap.add_argument("--client-secret", default=os.environ.get("FFLOGS_CLIENT_SECRET", ""))
    ap.add_argument("--host", choices=sorted(HOSTS), default="cn")
    ap.add_argument("--out", default="probe-out")
    args = ap.parse_args()

    if not args.client_id or not args.client_secret:
        print("缺少 CLIENT_ID / CLIENT_SECRET（参数或环境变量）", file=sys.stderr)
        return 2

    code = parse_report_code(args.report)
    host = HOSTS[args.host]
    os.makedirs(args.out, exist_ok=True)
    token = get_token(host, args.client_id, args.client_secret)

    data = gql(host, token, REPORT_Q, {"code": code})
    rep = (data.get("reportData") or {}).get("report") or {}
    if not rep:
        print("报告不存在 / 私有 / 码错误", file=sys.stderr)
        return 1

    fights = rep.get("fights") or []
    kills = [f for f in fights if f.get("kill")]
    wipes = [f for f in fights if not f.get("kill")]
    print(f"报告 {code}：{rep.get('title')!r}  zone={((rep.get('zone') or {}).get('name'))!r}")
    print(f"  fights={len(fights)}  kills={len(kills)}  wipes={len(wipes)}")
    for f in fights[:40]:
        print(f"    #{f['id']:<4} {'KILL' if f.get('kill') else 'wipe':4} {f.get('name')}  "
              f"start={f.get('startTime')}")
    if len(fights) > 40:
        print(f"    … 其余 {len(fights) - 40} 场省略")

    # 选一场 kill、一场 wipe 作为样本
    sample = []
    if kills:
        sample.append(kills[0])
    if wipes:
        sample.append(wipes[-1])
    print("\n样本战斗：" + ", ".join(f"#{f['id']}({'kill' if f['kill'] else 'wipe'})" for f in sample))

    def save(name: str, obj) -> None:
        path = os.path.join(args.out, f"{code}-{name}.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, ensure_ascii=False, indent=2)

    print("\n== 1) rankings ==")
    for metric in METRICS:
        try:
            d = gql(host, token, RANK_Q % metric, {"code": code})
            payload = ((d.get("reportData") or {}).get("report") or {}).get("rankings")
            save(f"rankings-{metric}", payload)
            ids: set[int] = set()
            walk_fight_ids(payload, ids)
            print(f"  {metric:5} → 返回类型 {type(payload).__name__}，覆盖 fightID: {sorted(ids)[:12]}")
            if wipes:
                hit = any(w["id"] in ids for w in wipes)
                print(f"          wipe 是否出现: {'是' if hit else '否'}")
            if metric == METRICS[0]:
                print("        字段样例：")
                for line in sample_keys(payload)[:18]:
                    print("        " + line)
        except SystemExit as e:
            print(f"  {metric:5} → 失败：{e}")

    print("\n== 2) table(DamageDone) ==")
    for f in sample:
        try:
            d = gql(host, token, TABLE_Q, {"code": code, "fightIDs": [f["id"]]})
            payload = ((d.get("reportData") or {}).get("report") or {}).get("table")
            save(f"table-fight{f['id']}", payload)
            entries = (((payload or {}).get("data") or {}).get("entries")) or []
            print(f"  fight #{f['id']}: entries={len(entries)}")
            if entries:
                keys = sorted(entries[0].keys())
                print(f"    字段: {', '.join(keys)}")
                has_active = "activeTime" in keys
                print(f"    activeTime={'有' if has_active else '无'}  "
                      f"total={'有' if 'total' in keys else '无'}  "
                      f"自算 aDPS={'可以' if has_active and 'total' in keys else '不行'}")
                if has_active and "total" in keys and entries[0].get("activeTime"):
                    v = entries[0]["total"] / max(1, entries[0]["activeTime"]) * 1000
                    print(f"    样例自算 aDPS: {v:,.0f}")
        except SystemExit as e:
            print(f"  fight #{f['id']} 失败：{e}")

    print(f"\n原始 JSON 已写入 {os.path.abspath(args.out)}")
    print("把终端输出（或该目录）发我，就能确定 wipe 能不能用官方口径、以及 aDPS 自算的路子。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
