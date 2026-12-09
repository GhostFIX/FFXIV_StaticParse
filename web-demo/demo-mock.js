/*
 * 静态演示站点的只读 Mock API。
 *
 * GitHub Pages 只能托管静态文件，不能运行 FastAPI 后端。这里在浏览器里拦截
 * /api/v1/* 请求，用构建时抓取的 JSON 快照（data/snapshot.json）作答：
 *   - GET 请求：静态路由直接返回；列表类接口按 query 在前端过滤 / 分页；
 *   - 写请求：返回 403 与友好提示，页面不会真的改动任何数据；
 *   - 未收录的接口：返回 404，页面按自身的降级逻辑处理。
 *
 * 必须在 app.js（module）之前以普通 <script> 同步加载，确保 fetch 已被替换。
 */
(function () {
  "use strict";

  const SNAPSHOT_URL = new URL("data/snapshot.json", document.baseURI).href;
  const API_MARK = "/api/v1";
  const READ_ONLY_MESSAGE = "这是只读的静态演示站点：修改、导入、同步等写操作不会真的执行。";
  const nativeFetch = window.fetch.bind(window);

  const warned = new Set();
  let snapshotPromise = null;

  function loadSnapshot() {
    if (!snapshotPromise) {
      snapshotPromise = nativeFetch(SNAPSHOT_URL, { cache: "force-cache" })
        .then((res) => {
          if (!res.ok) throw new Error(`演示数据加载失败（HTTP ${res.status}）`);
          return res.json();
        })
        .catch((err) => {
          snapshotPromise = null;
          console.error("[demo] snapshot load failed", err);
          throw err;
        });
    }
    return snapshotPromise;
  }

  function json(body, status = 200) {
    return new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json; charset=utf-8" },
    });
  }

  function fail(status, detail) {
    return json({ detail }, status);
  }

  function routeOf(url) {
    const full = API_MARK + "/";
    const idx = url.pathname.indexOf(full);
    if (idx < 0) {
      return url.pathname.endsWith(API_MARK) ? "/" : null;
    }
    return url.pathname.slice(idx + API_MARK.length) || "/";
  }

  function projectId(match) {
    return String(match[1]);
  }

  function pageParams(params, fallbackSize) {
    const page = Math.max(1, parseInt(params.get("page") || "1", 10) || 1);
    const rawSize = parseInt(params.get("page_size") || String(fallbackSize), 10) || fallbackSize;
    const size = Math.max(1, Math.min(1000, rawSize));
    return { page, size };
  }

  function pagePayload(items, params, fallbackSize) {
    const { page, size } = pageParams(params, fallbackSize);
    const start = (page - 1) * size;
    const slice = items.slice(start, start + size);
    if (params.get("legacy") === "1") return slice;
    return {
      items: slice,
      total: items.length,
      page,
      pages: Math.max(1, Math.ceil(items.length / size)),
      page_size: size,
    };
  }

  function filterFights(rows, params) {
    let out = rows;
    const sessionId = params.get("session_id");
    if (sessionId != null && sessionId !== "") {
      out = out.filter((row) => String(row.session_id) === String(sessionId));
    }
    const since = params.get("since");
    if (since != null && since !== "") {
      out = out.filter((row) => Number(row.start_at) >= Number(since));
    } else {
      const recentDays = parseInt(params.get("recent_days") || "0", 10);
      if (recentDays > 0 && out.length) {
        const last = out.reduce((max, row) => Math.max(max, Number(row.start_at) || 0), 0);
        if (last) {
          const day = new Date(last);
          day.setHours(0, 0, 0, 0);
          const cutoff = day.getTime() - (recentDays - 1) * 86400000;
          out = out.filter((row) => Number(row.start_at) >= cutoff);
        }
      }
    }
    const offset = Math.max(0, parseInt(params.get("offset") || "0", 10) || 0);
    const limitRaw = params.get("limit");
    const limit = limitRaw == null ? out.length : Math.max(1, parseInt(limitRaw, 10) || 200);
    return out.slice(offset, offset + limit);
  }

  function filterOccurrences(rows, params) {
    const start = params.get("start");
    const end = params.get("end");
    let out = rows;
    if (start != null && start !== "") {
      out = out.filter((row) => Number(row.end_at) >= Number(start));
    }
    if (end != null && end !== "") {
      out = out.filter((row) => Number(row.start_at) <= Number(end));
    }
    return out;
  }

  function filterCalendar(calendar, params) {
    const start = params.get("start") || calendar.start;
    const end = params.get("end") || calendar.end;
    const source = calendar.days;
    let days;
    if (Array.isArray(source)) {
      // 后端 0.2.0 起 days 是「有数据的日期」数组（旧版是 {date: day} 字典）。
      days = source.filter((day) => day && String(day.date) >= start && String(day.date) <= end);
    } else {
      days = {};
      for (const key of Object.keys(source || {})) {
        if (key >= start && key <= end) days[key] = source[key];
      }
    }
    return Object.assign({}, calendar, { start, end, days });
  }

  function dpsPayload(datasets, pid, params) {
    const phaseMap = (datasets.dpsBase || {})[pid] || {};
    const phases = Object.keys(phaseMap);
    if (!phases.length) return fail(404, "演示数据没有 DPS 缓存");
    let phase = String(parseInt(params.get("phase") || "1", 10) || 1);
    if (!phaseMap[phase]) phase = phases[0];
    const metric = params.get("metric") || "ndps";
    const base = phaseMap[phase][metric] || phaseMap[phase].ndps;
    if (!base) return fail(404, "演示数据没有该 DPS 口径");
    const identity = params.get("identity");
    if (!identity) return json(base);
    const overlay = ((datasets.dpsOverlay || {})[pid] || {})[phase]
      && datasets.dpsOverlay[pid][phase][identity];
    if (!overlay) return json(Object.assign({}, base, { identity }));
    return json(Object.assign({}, base, {
      identity,
      abilities: overlay.abilities || [],
      cast_series: overlay.cast_series || [],
      casts_missing: overlay.casts_missing || 0,
    }));
  }

  function answer(snap, url, params) {
    const route = routeOf(url);
    if (route == null) return null;
    const routes = snap.routes || {};
    const datasets = snap.datasets || {};

    let match;
    if ((match = /^\/projects\/(\d+)\/fights$/.exec(route))) {
      const pid = projectId(match);
      return json(filterFights((datasets.fights || {})[pid] || [], params));
    }
    if ((match = /^\/projects\/(\d+)\/sessions$/.exec(route))) {
      return json(pagePayload((datasets.sessions || {})[projectId(match)] || [], params, 20));
    }
    if ((match = /^\/projects\/(\d+)\/reports$/.exec(route))) {
      return json(pagePayload((datasets.reports || {})[projectId(match)] || [], params, 20));
    }
    if ((match = /^\/projects\/(\d+)\/occurrences$/.exec(route))) {
      return json(filterOccurrences((datasets.occurrences || {})[projectId(match)] || [], params));
    }
    if ((match = /^\/projects\/(\d+)\/calendar$/.exec(route))) {
      const calendar = (datasets.calendar || {})[projectId(match)];
      return calendar ? json(filterCalendar(calendar, params)) : fail(404, "演示数据没有该日历");
    }
    if ((match = /^\/projects\/(\d+)\/dps$/.exec(route))) {
      return dpsPayload(datasets, projectId(match), params);
    }
    if ((match = /^\/projects\/(\d+)\/characters$/.exec(route))) {
      const q = (params.get("q") || "").trim().toLowerCase();
      const rows = (datasets.characters || {})[projectId(match)] || [];
      const out = q
        ? rows.filter((row) => String(row.name || "").toLowerCase().includes(q)
          || String(row.server || "").toLowerCase().includes(q))
        : rows;
      return json(out);
    }
    if ((match = /^\/projects\/(\d+)\/candidates$/.exec(route))) {
      const stored = (datasets.candidates || {})[projectId(match)] || { items: [] };
      const q = (params.get("q") || "").trim().toLowerCase();
      let rows = stored.items || [];
      if (q) rows = rows.filter((row) => String(row.name || "").toLowerCase().includes(q)
        || String(row.server || "").toLowerCase().includes(q));
      return json(pagePayload(rows, params, 50));
    }
    if ((match = /^\/projects\/(\d+)\/day-notes\//.exec(route))) {
      return fail(404, "演示站点没有保存日备注");
    }
    if ((match = /^\/fights\/(\d+)$/.exec(route))) {
      const row = (snap.fightsById || {})[match[1]];
      return row ? json(row) : fail(404, "演示数据里没有这场战斗");
    }
    if ((match = /^\/occurrences\/(\d+)$/.exec(route))) {
      const row = (snap.occurrencesById || {})[match[1]];
      return row ? json(row) : fail(404, "演示数据里没有这个班次");
    }
    if (route === "/system/logs") {
      const stored = routes["/system/logs?limit=300"];
      if (stored) return json(stored);
    }

    // 精确匹配（带 query 的接口，例如 report-data / system/logs）
    const exact = route + (url.search || "");
    if (Object.prototype.hasOwnProperty.call(routes, exact)) return json(routes[exact]);
    if (Object.prototype.hasOwnProperty.call(routes, route)) return json(routes[route]);

    if (!warned.has(route)) {
      warned.add(route);
      console.warn("[demo] 快照未收录接口：", route + (url.search || ""));
    }
    return fail(404, `静态演示未收录该接口：${route}`);
  }

  window.fetch = function demoFetch(input, init) {
    const options = init || {};
    let url;
    try {
      url = new URL(typeof input === "string" ? input : (input && input.url), document.baseURI);
    } catch (err) {
      return nativeFetch(input, init);
    }
    if (!url.pathname.includes(API_MARK + "/") && !url.pathname.endsWith(API_MARK)) {
      return nativeFetch(input, init);
    }

    const method = String(options.method || (input && input.method) || "GET").toUpperCase();
    if (method !== "GET" && method !== "HEAD") {
      // 登录 / 退出做成无副作用成功，避免演示站点卡在登录门禁上。
      if (url.pathname.endsWith("/admin/login")) {
        return Promise.resolve(json({ authenticated: true, role: "admin" }));
      }
      if (url.pathname.endsWith("/admin/logout")) {
        return Promise.resolve(json({ authenticated: false, role: null }));
      }
      window.setTimeout(() => {
        if (window.__demoToast) window.__demoToast(READ_ONLY_MESSAGE);
      }, 0);
      return Promise.resolve(fail(403, READ_ONLY_MESSAGE));
    }

    return loadSnapshot()
      .then((snap) => answer(snap, url, url.searchParams))
      .catch((err) => fail(503, `演示数据加载失败：${err.message}`));
  };

  // 给页面挂一个轻量提示函数（ui.js 的 toast 在模块里，拿不到）。
  window.__demoToast = function (message) {
    let node = document.getElementById("demo-toast");
    if (!node) {
      node = document.createElement("div");
      node.id = "demo-toast";
      document.body.appendChild(node);
    }
    node.textContent = message;
    node.classList.add("show");
    window.clearTimeout(window.__demoToastTimer);
    window.__demoToastTimer = window.setTimeout(() => node.classList.remove("show"), 3600);
  };
})();
