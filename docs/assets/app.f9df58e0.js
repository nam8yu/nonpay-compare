/* 진료비 지도 — 2026 지역·종별 통계 비교
   데이터는 site/data/nonpay.js (window.NONPAY_DATA) 에서 읽는다.
   scripts/fetch_hira.py 가 만드는 파일이며, 구조는 schema 2:
     meta{standard_date, item_count, sidos, cl_types, ...}
     items[{id, name, category, unit, official_name, note, standard_date,
            stats{median, avg, min, max, basis, code_count},
            by_sido[{sido, median, avg, min, max, n}],
            by_cl[{cl, median, avg, min, max, n}],
            variants[{name, median, avg, min, max, official_name}]}]
   병원별 개별 가격은 쓰지 않는다(2015~2016년 자료라 지금 가격과 다르다). */
(function () {
  "use strict";

  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var won = new Intl.NumberFormat("ko-KR");
  var CL_ORDER = ["상급종합", "종합병원", "병원"];

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function money(n) { return n == null ? "–" : won.format(n) + "원"; }
  function pct(n) {
    if (n == null || !isFinite(n)) return "–";
    var r = Math.round(n);
    if (r === 0) return "0%";
    return (r > 0 ? "+" : "\u2212") + Math.abs(r) + "%";
  }
  function subject(word) {
    var last = String(word || "").charCodeAt(String(word || "").length - 1) - 0xac00;
    return last >= 0 && last < 11172 && last % 28 !== 0 ? "이" : "가";
  }
  function deltaClass(n) {
    if (n == null) return "mid";
    if (Math.abs(n) < 3) return "mid";
    return n > 0 ? "up" : "down";
  }

  var el = {
    item: $("#item"), sido: $("#sido"), quick: $("#quick"),
    summary: $("#summary"), region: $("#region-list"), regionNote: $("#region-note"),
    cl: $("#cl-list"), clInsight: $("#cl-insight"),
    detail: $("#item-detail"), table: $("#all-items"),
    quote: $("#quote"), quoteOut: $("#quote-result"), quoteClear: $("#quote-clear"),
    stamp: $("#stamp"), count: $("#item-count"), sdCount: $("#sido-count")
  };

  var DATA, items = {}, sidos = [];
  var state = { item: "", sido: "", quote: null };

  /* ── 데이터 준비 ───────────────────────────────────────── */
  function boot(data) {
    DATA = data;
    data.items.forEach(function (it) { items[it.id] = it; });
    sidos = (data.meta && data.meta.sidos) || [];

    if (data.meta && data.meta.sample_mode) showSampleBar();
    if (el.stamp && data.meta) {
      el.stamp.textContent = "자료 기준일 " + (data.meta.standard_date || "—").replace(/-/g, ". ");
    }
    if (el.count) el.count.textContent = data.items.length;
    if (el.sdCount) el.sdCount.textContent = sidos.length;

    readUrl();
    buildItemSelect();
    buildSidoSelect();
    buildQuick();
    buildAllTable();
    bind();
    render();
  }

  function showSampleBar() {
    if ($(".sample-bar")) return;
    var bar = document.createElement("div");
    bar.className = "sample-bar";
    bar.setAttribute("role", "status");
    bar.innerHTML = '<div class="wrap"><strong>샘플 데이터 모드</strong>' +
      "<span>화면 확인용 가상 숫자입니다. 실제 병원 가격이 아닙니다. 인증키를 넣고 수집 스크립트를 실행하면 실제 통계로 바뀝니다.</span></div>";
    document.body.insertBefore(bar, document.body.firstChild);
  }

  /* ── URL ──────────────────────────────────────────────── */
  function readUrl() {
    var p = new URLSearchParams(location.search);
    var first = DATA.items.length ? DATA.items[0].id : "";
    state.item = items[p.get("item")] ? p.get("item") : first;
    var s = p.get("sido") || "";
    state.sido = sidos.indexOf(s) >= 0 ? s : "";
  }

  function writeUrl() {
    var p = new URLSearchParams();
    if (state.item) p.set("item", state.item);
    if (state.sido) p.set("sido", state.sido);
    try {
      history.replaceState(null, "", p.toString() ? "?" + p.toString() : location.pathname);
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
      return '<optgroup label="' + esc(cat) + '">' + groups[cat].map(function (it) {
        return '<option value="' + esc(it.id) + '">' + esc(it.name) + "</option>";
      }).join("") + "</optgroup>";
    }).join("");
    el.item.value = state.item;
  }

  function buildSidoSelect() {
    if (!el.sido) return;
    el.sido.innerHTML = '<option value="">전국</option>' + sidos.map(function (s) {
      return '<option value="' + esc(s) + '">' + esc(s) + "</option>";
    }).join("");
    el.sido.value = state.sido;
  }

  function buildQuick() {
    if (!el.quick) return;
    var picks = ["dose", "mri_spine", "us_abdomen", "implant", "endo_sedation",
                 "room_1p", "shingles", "cert_diagnosis"];
    el.quick.innerHTML = picks.filter(function (id) { return items[id]; }).map(function (id) {
      return '<button type="button" data-item="' + esc(id) + '">' + esc(items[id].name) + "</button>";
    }).join("");
  }

  function buildAllTable() {
    if (!el.table) return;
    var groups = {}, order = [];
    DATA.items.forEach(function (it) {
      if (!groups[it.category]) { groups[it.category] = []; order.push(it.category); }
      groups[it.category].push(it);
    });
    el.table.innerHTML = order.map(function (cat) {
      var body = groups[cat].map(function (it) {
        var s = it.stats || {};
        return "<tr><td>" +
          '<button type="button" class="linkish" data-item="' + esc(it.id) + '">' + esc(it.name) + "</button></td>" +
          '<td class="num">' + money(s.median) + "</td>" +
          '<td class="num">' + money(s.avg) + "</td>" +
          '<td class="num range">' + (s.min != null ? money(s.min) + " ~ " + money(s.max)
            : (s.max != null ? "최고 " + money(s.max) : "–")) + "</td></tr>";
      }).join("");
      return "<tbody><tr class=\"grp\"><th scope=\"colgroup\" colspan=\"4\">" + esc(cat) + "</th></tr>" +
        body + "</tbody>";
    }).join("");
  }

  function bind() {
    el.item && el.item.addEventListener("change", function () {
      state.item = el.item.value;
      state.quote = null;
      if (el.quote) el.quote.value = "";
      render();
      scrollToCompare();
    });
    el.sido && el.sido.addEventListener("change", function () {
      state.sido = el.sido.value;
      render();
    });
    el.quick && el.quick.addEventListener("click", function (e) {
      var b = e.target.closest("button[data-item]");
      if (b) pickItem(b.getAttribute("data-item"));
    });
    el.table && el.table.addEventListener("click", function (e) {
      var b = e.target.closest("button[data-item]");
      if (b) pickItem(b.getAttribute("data-item"));
    });
    el.region && el.region.addEventListener("click", function (e) {
      var row = e.target.closest("[data-sido]");
      if (!row) return;
      var s = row.getAttribute("data-sido");
      state.sido = state.sido === s ? "" : s;
      if (el.sido) el.sido.value = state.sido;
      render();
    });
    el.quote && el.quote.addEventListener("input", function () {
      var digits = el.quote.value.replace(/[^\d]/g, "");
      state.quote = digits ? parseInt(digits, 10) : null;
      el.quote.value = digits ? won.format(parseInt(digits, 10)) : "";
      renderQuote();
    });
    el.quoteClear && el.quoteClear.addEventListener("click", function () {
      state.quote = null;
      if (el.quote) { el.quote.value = ""; el.quote.focus(); }
      renderQuote();
    });
    el.quoteOut && el.quoteOut.addEventListener("click", function (e) {
      var b = e.target.closest("[data-quote]");
      if (!b || !el.quote) return;
      var v = parseInt(b.getAttribute("data-quote"), 10);
      state.quote = v || null;
      el.quote.value = v ? won.format(v) : "";
      renderQuote();
    });
  }

  function pickItem(id) {
    if (!items[id]) return;
    state.item = id;
    state.quote = null;
    if (el.item) el.item.value = id;
    if (el.quote) el.quote.value = "";
    render();
    scrollToCompare();
  }

  function scrollToCompare() {
    var anchor = document.getElementById("compare");
    if (anchor) anchor.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  /* ── 현재 선택 계산 ───────────────────────────────────── */
  function currentSidoRow(it) {
    if (!state.sido) return null;
    return (it.by_sido || []).filter(function (r) { return r.sido === state.sido; })[0] || null;
  }

  /* ── 렌더 ─────────────────────────────────────────────── */
  function render() {
    var it = items[state.item];
    if (!it) return;
    renderSummary(it);
    renderRegion(it);
    renderCl(it);
    renderDetail(it);
    renderQuote();
    writeUrl();
  }

  function renderSummary(it) {
    if (!el.summary) return;
    var s = it.stats || {};
    var row = currentSidoRow(it);
    var regionMed = row ? row.median : null;
    var diff = regionMed != null && s.median ? ((regionMed - s.median) / s.median) * 100 : null;
    var regionHint;
    if (!state.sido) regionHint = sidos.length + "개 시·도 중 선택";
    else if (!row) regionHint = "이 지역 자료 없음";
    else if (diff == null) regionHint = "비교 불가";
    else if (Math.abs(diff) < 1) regionHint = "전국과 같은 수준";
    else regionHint = "전국보다 " + Math.round(Math.abs(diff)) + "% " + (diff > 0 ? "높음" : "낮음");

    var clRows = (it.by_cl || []).slice().sort(function (a, b) { return b.median - a.median; });
    var spread = clRows.length > 1 && clRows[clRows.length - 1].median
      ? (clRows[0].median / clRows[clRows.length - 1].median) : null;
    var spreadHint = clRows.length > 1
      ? clRows[0].cl + " ↔ " + clRows[clRows.length - 1].cl
      : (clRows.length ? clRows[0].cl + " 통계만 공개" : "자료 없음");

    el.summary.innerHTML = [
      stat("전국 중간값", money(s.median), "병원급 이상 신고값의 중간"),
      state.sido
        ? stat(state.sido + " 중간값", regionMed != null ? money(regionMed) : "–", regionHint)
        : stat("시·도 중간값", sidos.length + "개 지역", "지역을 고르면 전국과 비교"),
      stat("전국 평균", money(s.avg), "평균은 비싼 병원 쪽으로 끌립니다"),
      stat("종별 격차", spread ? spread.toFixed(1) + "배" : "–", spreadHint)
    ].join("");
  }

  function stat(label, value, hint) {
    return '<div class="stat"><span class="s-label">' + esc(label) + '</span>' +
      '<span class="s-value">' + value + "</span>" +
      '<span class="hint">' + esc(hint || "") + "</span></div>";
  }

  function renderRegion(it) {
    if (!el.region) return;
    var s = it.stats || {};
    var rows = (it.by_sido || []).slice().sort(function (a, b) { return b.median - a.median; });
    if (!rows.length) {
      el.region.innerHTML = '<p class="plain">이 항목은 지역별 통계가 없습니다.</p>';
      if (el.regionNote) el.regionNote.textContent = "";
      return;
    }
    var max = Math.max.apply(null, rows.map(function (r) { return r.median; }));
    var missing = sidos.filter(function (name) {
      return !rows.some(function (r) { return r.sido === name; });
    });
    el.region.innerHTML = rows.map(function (r) {
      var d = s.median ? ((r.median - s.median) / s.median) * 100 : null;
      var on = r.sido === state.sido;
      return '<button type="button" class="srow' + (on ? " on" : "") + '" data-sido="' + esc(r.sido) +
        '" aria-pressed="' + (on ? "true" : "false") + '">' +
        '<span class="sname">' + esc(r.sido) + "</span>" +
        '<span class="sbar"><i style="width:' + Math.max(3, (r.median / max) * 100).toFixed(1) + '%"></i></span>' +
        '<span class="sval">' + money(r.median) + "</span>" +
        '<span class="sdelta ' + deltaClass(d) + '">' + pct(d) + "</span>" +
        "</button>";
    }).join("");
    if (el.regionNote) {
      var parts = [];
      if (missing.length) {
        parts.push("표시되지 않은 지역: " + missing.join(", ") + " — 이 항목의 신고 자료가 없는 지역입니다.");
      }
      var codeCount = (it.codes || []).length;
      var partial = codeCount > 1 ? rows.filter(function (r) { return r.n && r.n < codeCount; }) : [];
      if (partial.length) {
        parts.push("일부 지역은 코드 " + codeCount + "개 중 일부만 신고되어 있습니다: " +
          partial.slice(0, 6).map(function (r) { return r.sido + " " + r.n + "개"; }).join(", ") +
          (partial.length > 6 ? " 외" : "") + ".");
      }
      parts.push("지역 이름을 누르면 그 지역 기준으로 요약과 가격 체크가 바뀝니다.");
      el.regionNote.textContent = parts.join(" ");
    }
  }

  function renderCl(it) {
    if (!el.cl) return;
    var rows = (it.by_cl || []).slice().sort(function (a, b) {
      return CL_ORDER.indexOf(a.cl) - CL_ORDER.indexOf(b.cl);
    });
    if (!rows.length) {
      el.cl.innerHTML = '<p class="plain">이 항목은 종별 통계가 없습니다.</p>';
      if (el.clInsight) el.clInsight.textContent = "";
      return;
    }
    var max = Math.max.apply(null, rows.map(function (r) { return r.median; }));
    var national = (it.stats || {}).median;
    el.cl.innerHTML = rows.map(function (r) {
      var d = national ? ((r.median - national) / national) * 100 : null;
      return '<div class="clcard">' +
        '<div class="cl-top"><span class="cl-name">' + esc(r.cl) + "</span>" +
        '<strong class="cl-price">' + money(r.median) + "</strong></div>" +
        '<div class="clbar"><i style="width:' + Math.max(4, (r.median / max) * 100).toFixed(1) + '%"></i></div>' +
        '<div class="cl-foot"><span class="badge ' + deltaClass(d) + '">' + pct(d) + "</span>" +
        '<span class="cl-note">전국 중간값 대비</span></div>' +
        "</div>";
    }).join("");
    if (el.clInsight) {
      var hi = rows.slice().sort(function (a, b) { return b.median - a.median; })[0];
      var lo = rows.slice().sort(function (a, b) { return a.median - b.median; })[0];
      if (rows.length === 1) {
        var one = rows[0];
        el.clInsight.textContent = "이 항목은 " + one.cl + " 통계만 공개되어 있습니다." +
          (one.min != null && one.min === one.max
            ? " 신고된 값이 " + money(one.median) + " 하나뿐이라 참고용으로만 보세요." : "");
      } else if (hi.median === lo.median && hi.cl !== lo.cl) {
        el.clInsight.textContent = "공개된 종별 중간값이 모두 " + money(hi.median) + "으로 같습니다.";
      } else if (hi.min != null && hi.min === hi.max && hi.median === hi.avg) {
        el.clInsight.textContent = hi.cl + " 통계가 한 가지 값(" + money(hi.median) +
          ")으로만 모여 있어 참고용입니다.";
      } else {
        el.clInsight.textContent = hi.cl + subject(hi.cl) + " " + lo.cl + "보다 " +
          (hi.median / lo.median).toFixed(1) + "배 높습니다. " +
          money(hi.median) + " vs " + money(lo.median);
      }
    }
  }

  function renderDetail(it) {
    if (!el.detail) return;
    var s = it.stats || {};
    var parts = ['<dl class="kv">'];
    parts.push("<dt>심평원 항목명</dt><dd>" + esc(it.official_name) + "</dd>");
    parts.push("<dt>단위</dt><dd>" + esc(it.unit) + "</dd>");
    parts.push("<dt>기준일</dt><dd>" + esc((it.standard_date || "").replace(/-/g, ". ")) + "</dd>");
    parts.push('<dt>통계 코드</dt><dd class="code">' + it.codes.map(esc).join(", ") + "</dd>");
    if (s.basis === "variant_median") {
      parts.push("<dt>대표값 계산</dt><dd>코드 " + (s.code_count || it.codes.length) +
        "개의 중간값 가운데 가운데 값</dd>");
    }
    parts.push("</dl>");
    if (it.note) parts.push('<p class="detail-note">' + esc(it.note) + "</p>");
    if (it.variants && it.variants.length) {
      parts.push('<details class="variants"><summary>제품·재료별 전국 중간값 ' +
        it.variants.length + "개 보기</summary><div class=\"table-wrap\"><table>" +
        '<thead><tr><th scope="col">구분</th><th scope="col">중간값</th>' +
        '<th scope="col">평균</th><th scope="col">신고 범위</th></tr></thead><tbody>' +
        it.variants.map(function (v) {
          return '<tr><th scope="row">' + esc(v.name) + '</th><td class="num">' + money(v.median) +
            '</td><td class="num">' + money(v.avg) + '</td><td class="num range">' +
            (v.min != null ? money(v.min) + " ~ " + money(v.max) : "–") + "</td></tr>";
        }).join("") + "</tbody></table></div></details>");
    }
    el.detail.innerHTML = parts.join("");
  }

  /* ── 적정 가격 기준선 체크 ────────────────────────────── */
  function renderQuote() {
    if (!el.quoteOut) return;
    var it = items[state.item];
    if (!it) return;
    var s = it.stats || {};
    var row = currentSidoRow(it);
    var hasRegion = !!(row && row.median != null);
    var med = hasRegion ? row.median : s.median;
    var medLabel = hasRegion ? state.sido + " 중간값" : "전국 중간값";

    if (state.quote == null) {
      var presets = [[med, "중간값"], [s.avg, "평균"], [s.max, "최고가"]]
        .filter(function (p) { return p[0]; });
      el.quoteOut.innerHTML =
        '<div class="q-empty">' +
        '<p class="q-lead">병원에서 안내받은 금액을 넣으면 ' + esc(medLabel) + " <strong>" +
        money(med) + "</strong>와 비교해 드립니다.</p>" +
        '<div class="q-presets">' + presets.map(function (p) {
          return '<button type="button" data-quote="' + p[0] + '">' + p[1] + " " + money(p[0]) + "</button>";
        }).join("") + "</div>" +
        '<p class="q-caveat">입력한 금액은 브라우저 안에서만 쓰고 어디로도 보내지 않습니다.</p>' +
        "</div>";
      return;
    }

    var v = state.quote;
    var dMed = med ? ((v - med) / med) * 100 : null;
    var dNat = s.median ? ((v - s.median) / s.median) * 100 : null;
    var dAvg = s.avg ? ((v - s.avg) / s.avg) * 100 : null;
    var verdict, tone;
    if (s.min != null && v <= s.min) { verdict = "공개된 최저 신고가보다 낮습니다"; tone = "down"; }
    else if (dMed != null && dMed <= -20) { verdict = "중간값보다 확실히 낮은 편입니다"; tone = "down"; }
    else if (dMed != null && dMed < -5) { verdict = "중간값보다 조금 낮습니다"; tone = "down"; }
    else if (dMed != null && Math.abs(dMed) <= 5) { verdict = "중간값과 거의 같은 수준입니다"; tone = "mid"; }
    else if (s.max != null && v >= s.max) { verdict = "공개된 최고 신고가에 가깝습니다"; tone = "up"; }
    else if (s.avg != null && v <= s.avg) { verdict = "중간값보다 높지만 평균 아래입니다"; tone = "mid"; }
    else { verdict = "평균보다 높은 편입니다"; tone = "up"; }

    var lo = s.min != null ? s.min : Math.round(med * 0.5);
    var hi = s.max != null ? s.max : Math.round(med * 1.8);
    if (hi <= lo) hi = lo + 1;
    var pos = ((v - lo) / (hi - lo)) * 100;
    var clamped = Math.max(0, Math.min(100, pos));
    var medPos = Math.max(0, Math.min(100, ((med - lo) / (hi - lo)) * 100));
    var avgPos = s.avg != null ? Math.max(0, Math.min(100, ((s.avg - lo) / (hi - lo)) * 100)) : null;

    var rows = [];
    if (hasRegion) rows.push('<div><dt>' + esc(medLabel) + "</dt><dd>" + money(med) + cmp(dMed) + "</dd></div>");
    rows.push('<div><dt>전국 중간값</dt><dd>' + money(s.median) + cmp(dNat) + "</dd></div>");
    rows.push('<div><dt>전국 평균</dt><dd>' + money(s.avg) + cmp(dAvg) + "</dd></div>");

    el.quoteOut.innerHTML =
      '<p class="q-verdict ' + tone + '">' + esc(verdict) + "</p>" +
      '<div class="q-gauge" aria-hidden="true"><div class="q-track">' +
        '<span class="q-med" style="left:' + medPos.toFixed(1) + '%"></span>' +
        (avgPos != null ? '<span class="q-avg" style="left:' + avgPos.toFixed(1) + '%"></span>' : "") +
        '<span class="q-dot ' + tone + '" style="left:' + clamped.toFixed(1) + '%"></span>' +
      "</div>" +
      '<div class="q-scale"><span>최저 ' + money(lo) + "</span><span>최고 " + money(hi) + "</span></div></div>" +
      (pos < 0 || pos > 100 ? '<p class="q-out">입력한 금액이 공개된 신고 범위 밖에 있습니다.</p>' : "") +
      '<dl class="q-compare">' + rows.join("") + "</dl>";

    function cmp(d) {
      return d == null ? "" : ' <span class="q-delta ' + deltaClass(d) + '">' + pct(d) + "</span>";
    }
  }

  /* ── 시작 ─────────────────────────────────────────────── */
  if (window.NONPAY_DATA) {
    boot(window.NONPAY_DATA);
  } else {
    fetch("data/nonpay.json")
      .then(function (r) { return r.json(); })
      .then(boot)
      .catch(function () {
        if (el.summary) {
          el.summary.innerHTML = '<div class="stat" style="grid-column:1/-1">' +
            '<span class="s-label">데이터 없음</span><span class="s-value">자료를 불러오지 못했습니다</span></div>';
        }
      });
  }
})();
