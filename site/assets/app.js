/* 진료비 지도 — 필터 · 비교 로직
   데이터는 site/data/nonpay.js (window.NONPAY_DATA) 에서 읽는다.
   scripts/fetch_hira.py 가 만든 파일이며, 없으면 data/nonpay.json 을 fetch 한다. */
(function () {
  "use strict";

  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var won = new Intl.NumberFormat("ko-KR");

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function money(n) { return n == null ? "–" : won.format(n) + "원"; }
  function pct(n) {
    var sign = n > 0 ? "+" : n < 0 ? "\u2212" : "";
    return sign + Math.abs(Math.round(n)) + "%";
  }

  var CL_ORDER = ["상급종합", "종합병원", "병원", "요양병원", "치과병원", "한방병원", "정신병원"];

  var el = {
    item: $("#item"), sido: $("#sido"), sggu: $("#sggu"), q: $("#q"),
    cl: $("#cl"), sort: $("#sort"), rows: $("#rows"), count: $("#count"),
    summary: $("#summary"), empty: $("#empty"), reset: $("#reset"),
    quick: $("#quick"), note: $("#item-note"), stamp: $("#stamp"),
    title: $("#results-title"), sortWrap: $(".sort"), legend: $(".legend")
  };

  var state = { item: "", sido: "", sggu: "", cl: "", q: "", sort: "low" };
  var DATA, itemsById, hospitalsByItem;

  /* ── 데이터 준비 ───────────────────────────────────────── */
  function boot(data) {
    DATA = data;
    itemsById = {};
    hospitalsByItem = {};
    DATA.items.forEach(function (it) { itemsById[it.id] = it; });
    DATA.hospitals.forEach(function (h) {
      (hospitalsByItem[h.item] = hospitalsByItem[h.item] || []).push(h);
    });

    if (DATA.meta && DATA.meta.sample_mode) showSampleBar(DATA.meta);
    if (el.stamp && DATA.meta) {
      el.stamp.textContent = "수집일 " + (DATA.meta.generated_date || "—").replace(/-/g, ".");
      el.stamp.title = DATA.meta.notice || "";
    }

    readUrl();
    buildItemSelect();
    buildSidoSelect();
    buildClChips();
    if (el.sort) el.sort.value = state.sort;
    bind();
    render();
  }

  function showSampleBar(meta) {
    if (document.querySelector(".sample-bar")) return;
    var bar = document.createElement("div");
    bar.className = "sample-bar";
    bar.setAttribute("role", "status");
    bar.innerHTML =
      '<div class="wrap"><strong>샘플 데이터 모드</strong>' +
      "<span>화면 확인용 가상 데이터입니다. 실제 병원 가격이 아닙니다. " +
      "공공데이터포털 인증키를 넣고 수집 스크립트를 실행하면 실제 자료로 바뀝니다.</span></div>";
    document.body.insertBefore(bar, document.body.firstChild);
  }

  /* ── URL ──────────────────────────────────────────────── */
  function readUrl() {
    var p = new URLSearchParams(location.search);
    var firstItem = "";
    for (var i = 0; i < DATA.items.length; i++) {          // 첫 화면은 병원별 자료가 있는 항목으로
      if (DATA.items[i].data_level === "hospital") { firstItem = DATA.items[i].id; break; }
    }
    if (!firstItem) firstItem = DATA.items.length ? DATA.items[0].id : "";
    state.item = itemsById[p.get("item")] ? p.get("item") : firstItem;
    state.sido = p.get("sido") || "";
    state.sggu = p.get("sggu") || "";
    state.cl = p.get("cl") || "";
    state.q = p.get("q") || "";
    state.sort = ["low", "high", "gap", "name"].indexOf(p.get("sort")) >= 0 ? p.get("sort") : "low";
  }

  function writeUrl() {
    var p = new URLSearchParams();
    if (state.item) p.set("item", state.item);
    if (state.sido) p.set("sido", state.sido);
    if (state.sggu) p.set("sggu", state.sggu);
    if (state.cl) p.set("cl", state.cl);
    if (state.q) p.set("q", state.q);
    if (state.sort !== "low") p.set("sort", state.sort);
    var qs = p.toString();
    try {
      history.replaceState(null, "", qs ? "?" + qs : location.pathname);
    } catch (err) {
      /* file:// 로 열면 주소 변경이 막힐 수 있습니다. 화면은 그대로 동작합니다. */
    }
  }

  /* ── 컨트롤 ───────────────────────────────────────────── */
  function buildItemSelect() {
    if (!el.item) return;
    var groups = {}, order = [];
    DATA.items.forEach(function (it) {
      if (!groups[it.category]) { groups[it.category] = []; order.push(it.category); }
      groups[it.category].push(it);
    });
    el.item.innerHTML = order.map(function (cat) {
      return '<optgroup label="' + esc(cat) + '">' +
        groups[cat].map(function (it) {
          return '<option value="' + esc(it.id) + '">' + esc(it.name) + "</option>";
        }).join("") + "</optgroup>";
    }).join("");
    el.item.value = state.item;
  }

  function sidoList() {
    var seen = {}, out = [];
    DATA.items.forEach(function (it) {
      (it.by_sido || []).forEach(function (r) {
        if (!seen[r.sido]) { seen[r.sido] = 1; out.push(r.sido); }
      });
    });
    return out;
  }

  function buildSidoSelect() {
    if (!el.sido) return;
    el.sido.innerHTML = '<option value="">전국</option>' +
      sidoList().map(function (s) {
        return '<option value="' + esc(s) + '">' + esc(s) + "</option>";
      }).join("");
    el.sido.value = state.sido;
    buildSgguSelect();
  }

  function sgguList() {
    var rows = hospitalsByItem[state.item] || [];
    var seen = {}, out = [];
    rows.forEach(function (h) {
      if (state.sido && h.sido !== state.sido) return;
      if (!seen[h.sggu]) { seen[h.sggu] = 1; out.push(h.sggu); }
    });
    return out.sort(function (a, b) { return a.localeCompare(b, "ko"); });
  }

  function buildSgguSelect() {
    if (!el.sggu) return;
    var list = sgguList();
    el.sggu.innerHTML = '<option value="">전체</option>' +
      list.map(function (s) {
        return '<option value="' + esc(s) + '">' + esc(s) + "</option>";
      }).join("");
    if (list.indexOf(state.sggu) < 0) state.sggu = "";
    el.sggu.value = state.sggu;
    el.sggu.disabled = !list.length;
  }

  function buildClChips() {
    if (!el.cl) return;
    var it = itemsById[state.item];
    var counts = {};
    (it.by_cl || []).forEach(function (r) { counts[r.cl] = r.count; });
    var present = CL_ORDER.filter(function (c) { return counts[c]; });
    var html = '<button type="button" class="chip" data-cl="" aria-pressed="' +
      (state.cl === "" ? "true" : "false") + '">전체</button>';
    html += present.map(function (c) {
      return '<button type="button" class="chip" data-cl="' + esc(c) + '" aria-pressed="' +
        (state.cl === c ? "true" : "false") + '">' + esc(c) +
        '<span class="n">' + counts[c] + "</span></button>";
    }).join("");
    el.cl.innerHTML = html;
  }

  function bind() {
    el.item && el.item.addEventListener("change", function () {
      state.item = el.item.value;
      state.cl = "";
      buildSgguSelect();
      buildClChips();
      render();
    });
    el.sido && el.sido.addEventListener("change", function () {
      state.sido = el.sido.value;
      buildSgguSelect();
      render();
    });
    el.sggu && el.sggu.addEventListener("change", function () {
      state.sggu = el.sggu.value; render();
    });
    el.cl && el.cl.addEventListener("click", function (e) {
      var btn = e.target.closest(".chip");
      if (!btn) return;
      var v = btn.getAttribute("data-cl") || "";
      state.cl = state.cl === v ? "" : v;
      Array.prototype.forEach.call(el.cl.querySelectorAll(".chip"), function (b) {
        b.setAttribute("aria-pressed", (b.getAttribute("data-cl") || "") === state.cl ? "true" : "false");
      });
      render();
    });
    el.q && el.q.addEventListener("input", debounce(function () {
      state.q = el.q.value.trim(); render();
    }, 160));
    el.sort && el.sort.addEventListener("change", function () {
      state.sort = el.sort.value; render();
    });
    el.reset && el.reset.addEventListener("click", function () {
      state = { item: state.item, sido: "", sggu: "", cl: "", q: "", sort: "low" };
      if (el.q) el.q.value = "";
      if (el.sido) el.sido.value = "";
      if (el.sort) el.sort.value = "low";
      buildSgguSelect();
      buildClChips();
      render();
    });
    if (el.quick) {
      el.quick.addEventListener("click", function (e) {
        var b = e.target.closest("button[data-item]");
        if (!b) return;
        state.item = b.getAttribute("data-item");
        state.cl = "";
        state.q = "";
        if (el.q) el.q.value = "";
        if (el.item) el.item.value = state.item;
        buildSgguSelect();
        buildClChips();
        render();
        var anchor = document.getElementById("compare");
        if (anchor) anchor.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    }
  }

  function debounce(fn, ms) {
    var t;
    return function () { clearTimeout(t); t = setTimeout(fn, ms); };
  }

  /* ── 계산 ─────────────────────────────────────────────── */
  function regionRef(item, sido) {
    var src = (item.stats && item.stats.median_source) || "computed";
    if (sido) {
      var hit = (item.by_sido || []).filter(function (r) { return r.sido === sido; })[0];
      if (hit && hit.median) {
        return { value: hit.median, label: sido + " 중간값", n: hit.count, src: src };
      }
    }
    if (item.stats && item.stats.median) {
      return {
        value: item.stats.median,
        label: (sido ? sido + " 자료 없음 · 전국 중간값" : "전국 중간값"),
        n: item.stats.count,
        src: src
      };
    }
    return null;
  }

  function medianSourceLabel(src) {
    if (src === "official") return "심평원 공개 통계";
    if (src === "official_aggregate") return "심평원 통계(항목별 중앙값)";
    if (src === "sample") return "샘플 값";
    if (src === "none") return "자료 없음";
    return "수집 자료로 계산";
  }

  function currentRows() {
    var rows = (hospitalsByItem[state.item] || []).slice();
    if (state.sido) rows = rows.filter(function (h) { return h.sido === state.sido; });
    if (state.sggu) rows = rows.filter(function (h) { return h.sggu === state.sggu; });
    if (state.cl) rows = rows.filter(function (h) { return h.cl === state.cl; });
    if (state.q) {
      var q = state.q.toLowerCase();
      rows = rows.filter(function (h) {
        return (h.name || "").toLowerCase().indexOf(q) >= 0 ||
          (h.sggu || "").toLowerCase().indexOf(q) >= 0;
      });
    }
    return rows;
  }

  /* ── 렌더 ─────────────────────────────────────────────── */
  function render() {
    var it = itemsById[state.item];
    if (!it) return;
    var ref = regionRef(it, state.sido);
    var rows = currentRows();

    rows.forEach(function (h) {
      h._delta = ref && ref.value ? ((h.min - ref.value) / ref.value) * 100 : null;
    });

    var sorters = {
      low: function (a, b) { return a.min - b.min || a.name.localeCompare(b.name, "ko"); },
      high: function (a, b) { return b.min - a.min || a.name.localeCompare(b.name, "ko"); },
      gap: function (a, b) { return (a._delta == null ? 9e9 : a._delta) - (b._delta == null ? 9e9 : b._delta); },
      name: function (a, b) { return a.name.localeCompare(b.name, "ko"); }
    };
    rows.sort(sorters[state.sort] || sorters.low);

    if (el.count) {
      el.count.textContent = it.data_level === "hospital" ? rows.length + "곳"
        : it.data_level === "stats" ? (it.by_sido || []).length + "개 시도" : "";
    }
    if (el.sortWrap) el.sortWrap.style.display = it.data_level === "hospital" ? "" : "none";
    if (el.legend) el.legend.style.display = it.data_level === "hospital" ? "" : "none";
    if (el.title) {
      el.title.textContent = it.data_level === "hospital" ? "병원별 공개 가격"
        : it.data_level === "stats" ? "지역별 공개 통계" : "공개 자료 없음";
    }
    if (el.note) {
      var asof = it.price_asof
        ? " 병원별 가격은 심평원이 " + it.price_asof.from.slice(0, 7).replace("-", ".") +
          "~" + it.price_asof.to.slice(0, 7).replace("-", ".") + "에 공개한 값입니다."
        : "";
      el.note.innerHTML = it.note
        ? "<strong>" + esc(it.name) + "</strong> — " + esc(it.note) + " 단위: " + esc(it.unit) + "." + esc(asof)
        : "<strong>" + esc(it.name) + "</strong> 단위: " + esc(it.unit) + "." + esc(asof);
    }

    renderSummary(it, rows, ref);

    var domain = { lo: Infinity, hi: -Infinity };
    rows.forEach(function (h) { if (h.min < domain.lo) domain.lo = h.min; if (h.max > domain.hi) domain.hi = h.max; });

    if (!rows.length) {
      if (el.rows) el.rows.innerHTML = "";
      if (el.empty) {
        el.empty.hidden = false;
        el.empty.innerHTML = emptyHtml(it);
      }
    } else {
      if (el.empty) el.empty.hidden = true;
      if (el.rows) el.rows.innerHTML = rows.map(function (h) { return rowHtml(h, it, ref, domain); }).join("");
    }
    writeUrl();
  }

  function emptyHtml(it) {
    if (it.data_level === "none") {
      return "<strong>이 항목은 심평원 공개자료에 없습니다.</strong>" +
        "<p>건강보험심사평가원 오픈API의 병원별 비급여 공개 항목(54개)에 “" + esc(it.name) + "”이(가) 들어 있지 않습니다. " +
        "자료가 없다는 뜻이며, 가격이 없다는 뜻은 아닙니다. 해당 병원의 비급여 고지나 원무과에 확인하세요.</p>";
    }
    if (it.data_level === "stats") {
      var body = (it.by_sido || []).map(function (r) {
        return "<tr><th scope=\"row\">" + esc(r.sido) + "</th><td>" + money(r.median) +
          "</td><td>" + money(r.min) + "</td><td>" + money(r.max) + "</td></tr>";
      }).join("");
      return "<strong>이 항목은 병원별 가격이 공개되지 않습니다.</strong>" +
        "<p>심평원이 공개하는 것은 지역·종별 통계뿐입니다. 병원 한 곳을 고르는 대신, " +
        "아래 지역별 중간값으로 대략의 수준을 가늠해 보세요. 위에서 시·도를 고르면 그 지역 값이 요약에 표시됩니다.</p>" +
        (body ? "<div class=\"table-wrap\"><table><caption>" + esc(it.name) + " 지역별 중간값</caption>" +
          "<thead><tr><th scope=\"col\">지역</th><th scope=\"col\">중간값</th>" +
          "<th scope=\"col\">최소</th><th scope=\"col\">최대</th></tr></thead><tbody>" + body + "</tbody></table></div>" : "");
    }
    return "<strong>이 조건에 맞는 병원이 없습니다.</strong>" +
      "<p>지역이나 종별 필터를 넓혀 보세요. 이 자료에는 병원급 이상 의료기관만 들어 있어 동네 의원은 나오지 않습니다.</p>";
  }

  function renderSummary(it, rows, ref) {
    if (!el.summary) return;
    var mins = rows.map(function (h) { return h.min; });
    var hasRows = mins.length > 0;
    var lo = hasRows ? Math.min.apply(null, mins) : (it.stats ? it.stats.min : null);
    var hi = hasRows ? Math.max.apply(null, mins) : (it.stats ? it.stats.max : null);
    var loHosp = rows.filter(function (h) { return h.min === lo; })[0];
    var src = medianSourceLabel(ref ? ref.src : (it.stats && it.stats.median_source));
    var place = state.sido ? state.sido + (state.sggu ? " " + state.sggu : "") : "전국";
    var first = it.data_level === "hospital"
      ? stat("표시 중인 병원", rows.length + "<small>곳</small>", place)
      : stat("자료 구분", it.data_level === "stats" ? "심평원 통계" : "자료 없음", place);

    el.summary.innerHTML = [
      first,
      stat(ref ? ref.label : "중간값", ref ? money(ref.value) : "–", src),
      stat(hasRows ? "가장 낮은 최소가격" : "공개된 최소가격", money(lo),
        loHosp ? loHosp.name : (hasRows ? "–" : (it.data_level === "stats" ? "전국 최저" : "–"))),
      stat(hasRows ? "최고 최소가격" : "공개된 최대비용", money(hi),
        hasRows ? (lo && hi && lo ? "최저가의 " + (hi / lo).toFixed(1) + "배" : "–")
                : (it.data_level === "stats" ? "심평원 공개 통계" : "–"))
    ].join("");
  }

  function stat(label, value, hint) {
    return '<div class="stat"><dt>' + esc(label) + "</dt><dd>" + value +
      '<span class="hint">' + esc(hint) + "</span></dd></div>";
  }

  function rowHtml(h, it, ref, domain) {
    var delta = h._delta;
    var cls = delta == null ? "mid" : Math.abs(delta) < 3 ? "mid" : delta > 0 ? "up" : "down";
    var badgeText = delta == null ? "–" : Math.abs(delta) < 3 ? "비슷함" : pct(delta);

    var span = domain.hi - domain.lo;
    var pos = span > 0 ? ((h.min - domain.lo) / span) * 100 : 50;
    var medPos = ref && span > 0 && ref.value != null
      ? Math.min(100, Math.max(0, ((ref.value - domain.lo) / span) * 100)) : 50;

    var nameHtml = h.url
      ? '<a href="' + esc(h.url) + '" target="_blank" rel="noopener nofollow">' + esc(h.name) + "</a>"
      : esc(h.name);

    return '<article class="row">' +
      '<div class="row-h"><h3>' + nameHtml + "</h3>" +
        '<p class="row-meta"><span class="tag' + (h.cl === "상급종합" ? " sang" : "") + '">' + esc(h.cl) + "</span>" +
        "<span>" + esc(h.sido) + " " + esc(h.sggu) + "</span></p></div>" +
      '<div class="price"><span class="lo">' + money(h.min) + '</span>' +
        (h.max && h.max > h.min ? '<span class="hi">– ' + money(h.max) + '</span>' : '') +
        '</div>' +
      '<div class="delta"><span class="badge ' + cls + '">' + esc(badgeText) + "</span>" +
        '<span class="badge-note">중간값 대비</span></div>' +
      '<div class="gauge" aria-hidden="true"><div class="gauge-track">' +
        '<span class="gauge-median" style="left:' + medPos.toFixed(1) + '%"></span>' +
        '<span class="gauge-dot ' + cls + '" style="left:' + pos.toFixed(1) + '%"></span>' +
      "</div></div>" +
    "</article>";
  }

  /* ── 시작 ─────────────────────────────────────────────── */
  if (window.NONPAY_DATA) {
    boot(window.NONPAY_DATA);
  } else {
    fetch("data/nonpay.json")
      .then(function (r) { return r.json(); })
      .then(boot)
      .catch(function () {
        if (el.rows) {
          el.rows.innerHTML =
            '<div class="empty"><strong>데이터를 불러오지 못했습니다.</strong>' +
            "<p><code>python3 scripts/fetch_hira.py</code> 를 먼저 실행해 주세요.</p></div>";
        }
      });
  }
})();
