/* 진료비 지도 — 항목 페이지 '병원별 신고 가격' 카드 목록 (2026-12-20 4번 시안)
   ─────────────────────────────────────────────────────────────
   페이지마다 <section id="hosp" data-hp-src="../data/hosp/{slug}.json"> 하나가 있고,
   이 스크립트는 그 항목의 JSON 한 개만 같은 사이트에서 fetch 해 카드를 그린다.

   원칙
   · 시·도·종별·세부 항목·병원명 필터는 전부 브라우저 안에서만 동작한다.
     입력한 병원명은 서버로 보내지 않고, 주소(URL)에도 쓰지 않는다(GA4로도 가지 않는다).
   · 순서는 서버가 정한 중립 순서(시·도 → 시군구 → 병원명 가나다순)를 그대로 쓴다.
     가격순 정렬·추천·최저가 강조·별점·배지가 없다.
   · 데이터에서 온 문자열은 textContent 로만 넣는다(HTML 문자열 조립 없음).
   · 처음 30건만 그리고 '더 보기'를 누를 때마다 30건씩 덧붙인다.
   JSON 구조는 scripts/build_hosp.py 머리말 참고. */
(function () {
  "use strict";

  var PAGE = 30;
  var section = document.getElementById("hosp");
  if (!section) return;
  var src = section.getAttribute("data-hp-src") || "";
  if (!src) return;

  var statusEl = document.getElementById("hp-status");
  var listEl = document.getElementById("hp-rows");
  var moreBtn = document.getElementById("hp-more");
  var sidoSel = document.getElementById("hp-sido");
  var clSel = document.getElementById("hp-cl");
  var codeSel = document.getElementById("hp-code");
  var qInput = document.getElementById("hp-q");
  var resetBtn = document.getElementById("hp-reset");
  var controls = section.querySelector(".hp-controls");
  if (!statusEl || !listEl || !moreBtn) return;

  /* P0-01 고시 상한 — #hosp 의 data 속성(제증명 4개 항목에만 있음).
     판정은 엄격한 초과(>)만 사용한다. 상한과 같은 금액(== cap)은 표시하지 않는다. */
  var capVal = parseInt(section.getAttribute("data-hp-cap") || "0", 10) || 0;
  var capNotice = section.getAttribute("data-hp-cap-notice") || "";
  var capBadge = section.getAttribute("data-hp-badge") || "";
  var capBadgeTitle = section.getAttribute("data-hp-badge-title") || "";

  var fmt = new Intl.NumberFormat("ko-KR");

  /* GA4 (P3-01 A3/A2) — 파라미터는 enum 값만 보낸다. 병원명 검색어(qInput.value)는 보내지 않는다. */
  function trackEvt(name, params) {
    if (typeof window.gtag !== "function") return;
    if (params) window.gtag("event", name, params);
    else window.gtag("event", name);
  }
  var D = null;
  var multi = false;
  var matched = [];
  var shown = 0;
  var timer = null;
  // 통합 검색에서 온 병원명은 이름이 정확히 같은 기관만 보여 준다(부분 일치로 다른 병원이 섞이지 않게).
  var exactQ = null;

  // P1-04 F-05: 검색 0건 안내에서 안내하는 심평원 공식 ‘병·의원으로 조회하기’ 주소.
  var LOOKUP_URL = "https://www.hira.or.kr/npay/index.do?pgmid=HIRAA030009000000";

  // P1-04 F-03: 병원 목록을 불러와 그린 뒤 해시 앵커를 다시 맞추되, 사용자가 이미 스크롤·조작한 경우는 건드리지 않는다.
  var userActive = false;
  ["wheel", "touchstart", "pointerdown", "keydown"].forEach(function (ev) {
    window.addEventListener(ev, function () { userActive = true; }, { passive: true, once: true });
  });

  function won(n) { return fmt.format(n) + "원"; }

  // 0원 신고는 무료를 뜻하지 않을 수 있어 금액 대신 '병원 확인 필요'로 표시한다.
  function priceText(min, max) {
    if (!(min > 0)) return "병원 확인 필요";
    if (min === max) return won(min);
    return won(min) + " ~ " + won(max);
  }

  // 홈페이지 주소는 build_hosp.py 에서 이미 http/https 만 남겼고, 화면에서도 한 번 더 확인한다.
  function safeUrl(u) {
    return (typeof u === "string" && /^https?:\/\/[^\s"'<>]+$/i.test(u)) ? u : null;
  }

  // 병원명 검색은 공백을 무시하고 소문자로 맞춘다("서울대 병원" → "서울대학교병원" 검색됨).
  function normName(s) {
    return String(s == null ? "" : s).toLowerCase().replace(/\s+/g, "");
  }

  // 통합 검색에서 넘어온 조건(지역·병원명)을 sessionStorage 에서 한 번만 꺼낸다.
  // 주소(URL)·서버·GA4 로는 보내지 않는다. 꺼내자마자 지우므로 새로고침하면 초기화된다.
  var HANDOFF_KEY = "np_search_handoff";
  function optionValue(sel, v) {
    for (var i = 0; i < sel.options.length; i++) if (sel.options[i].value === v) return true;
    return false;
  }
  function takeHandoff(slug) {
    try {
      var raw = sessionStorage.getItem(HANDOFF_KEY);
      if (!raw) return null;
      sessionStorage.removeItem(HANDOFF_KEY);
      var d = JSON.parse(raw);
      if (!d || d.v !== 1 || typeof d.t !== "number") return null;
      if (new Date().getTime() - d.t > 120000) return null;
      if (d.slug && d.slug !== slug) return null;
      return d;
    } catch (e) { return null; }
  }
  function handoffNote(text) {
    if (!controls || !controls.parentNode) return;
    if (section.querySelector(".hp-handoff")) return;
    var p = mk("p", "hp-handoff", text);
    p.setAttribute("role", "status");
    controls.parentNode.insertBefore(p, controls);
  }

  // 표시용 지역 이름. 심평원 원자료의 시군구 이름은 '부산동래구·인천강화군·세종시'처럼
  // 시·도 이름을 앞에 달고 오는 경우가 있어, 시·도와 겹치지 않게 한 번만 보여 준다.
  // (원자료 값은 JSON에 그대로 두고 화면에서만 다듬는다.)
  function regionText(h) {
    var sido = D.sido[h[1]];
    var sggu = D.sggu[h[2]];
    if (sggu === sido || sggu === sido + "시") return sido;
    if (sggu.indexOf(sido) === 0) return sido + " " + sggu.slice(sido.length);
    return sido + " " + sggu;
  }

  function mk(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  function buildCard(r) {
    var h = D.hosp[r[0]];
    var card = mk("article", "hp-card");

    // 병원명(카드 제목) + 종별 태그 + 홈페이지 링크(주소가 유효할 때만)
    var top = mk("div", "hp-card-top");
    var nm = mk("h3", "hp-name");
    nm.appendChild(mk("span", "hp-name-t", h[0]));
    top.appendChild(nm);
    top.appendChild(mk("span", "hp-tag", D.cl[h[3]]));
    var url = safeUrl(h[4]);
    if (url) {
      var a = mk("a", "hp-site", "홈페이지");
      a.href = url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.setAttribute("aria-label", h[0] + " 홈페이지 (새 창)");
      top.appendChild(a);
    }
    card.appendChild(top);

    var meta = mk("div", "hp-card-meta");
    meta.appendChild(mk("span", "hp-region", regionText(h)));
    meta.appendChild(mk("span", "hp-adt", "적용일 " + r[4]));
    card.appendChild(meta);

    if (multi) {
      var c = D.codes[r[1]] || ["", "", ""];
      var code = mk("p", "hp-card-code", "세부 항목 · " + c[1]);
      code.title = c[2] + " (" + c[0] + ")";
      card.appendChild(code);
    }

    var price = mk("div", "hp-card-price");
    price.appendChild(mk("span", "hp-price-lbl", "신고 가격"));
    var b;
    if (!(r[2] > 0)) {
      b = mk("b", "num hp-check", "병원 확인 필요");
      b.title = "0원으로 신고된 값이 포함되어 있어 병원에 직접 확인이 필요합니다.";
    } else {
      b = mk("b", "num", priceText(r[2], r[3]));
    }
    price.appendChild(b);
    card.appendChild(price);
    if (capVal > 0 && r[3] > capVal) {
      var warn = mk("div", "hp-cap-warn");
      var whead = mk("div", "hp-cap-warn-head");
      var badge = mk("span", "cap-badge", capBadge);
      badge.title = capBadgeTitle;
      whead.appendChild(badge);
      whead.appendChild(mk("span", "hp-cap-warn-lbl", "고시 상한 초과"));
      warn.appendChild(whead);
      var lineTxt = r[2] > capVal
        ? "신고 최저가와 최고가 모두 고시 상한 " + won(capVal) + "을 초과"
        : "신고 최고가 " + won(r[3]) + "이 고시 상한 " + won(capVal) + "을 초과";
      warn.appendChild(mk("p", "hp-cap-line", lineTxt));
      warn.appendChild(mk("p", "hp-cap-text", capNotice));
      card.appendChild(warn);
    }
    return card;
  }

  function filterRows() {
    var sido = sidoSel ? sidoSel.value : "";
    var cl = clSel ? clSel.value : "";
    var code = (multi && codeSel) ? codeSel.value : "";
    var q = qInput ? normName(qInput.value) : "";
    var codeIdx = code === "" ? -1 : Number(code);
    var out = [];
    var rows = D.rows;
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i];
      var h = D.hosp[r[0]];
      if (sido && D.sido[h[1]] !== sido) continue;
      if (cl && D.cl[h[3]] !== cl) continue;
      if (codeIdx >= 0 && r[1] !== codeIdx) continue;
      if (q && normName(h[0]).indexOf(q) === -1) continue;
      if (exactQ && normName(h[0]) !== exactQ) continue;
      out.push(r);
    }
    return out;
  }

  function anyFilter() {
    return !!((sidoSel && sidoSel.value) || (clSel && clSel.value) ||
              (multi && codeSel && codeSel.value) || (qInput && qInput.value.trim()));
  }

  function updateStatus() {
    var total = D.rows.length;
    var m = matched.length;
    if (m === 0) {
      statusEl.textContent = "조건에 맞는 병원이 없습니다. 검색어나 필터를 바꿔 보세요.";
    } else if (m === total) {
      statusEl.textContent = "전체 " + fmt.format(total) + "건 중 " + fmt.format(shown) + "건 표시";
    } else {
      statusEl.textContent = "조건에 맞는 " + fmt.format(m) + "건 중 " + fmt.format(shown) + "건 표시";
    }
    if (resetBtn) resetBtn.disabled = !anyFilter();
    moreBtn.hidden = shown >= m || m === 0;
    if (!moreBtn.hidden) moreBtn.textContent = "더 보기 (남은 " + fmt.format(m - shown) + "건)";
  }

  function render(reset) {
    if (reset) {
      matched = filterRows();
      shown = 0;
      listEl.textContent = "";
      if (matched.length === 0) {
        // P1-04 F-05: 0건일 때도 공식 조회 링크를 바로 볼 수 있게 한다.
        var norow = mk("p", "hp-norow", "조건에 맞는 병원이 없습니다. 검색어나 필터를 바꿔 보세요. ");
        var norowLink = mk("a", "hp-norow-link", "심평원 ‘병·의원으로 조회하기’");
        norowLink.href = LOOKUP_URL;
        norowLink.target = "_blank";
        norowLink.rel = "noopener noreferrer";
        norow.appendChild(norowLink);
        norow.appendChild(document.createTextNode("에서 확인하세요."));
        listEl.appendChild(norow);
      }
    }
    if (matched.length > 0) {
      var frag = document.createDocumentFragment();
      var end = Math.min(matched.length, shown + PAGE);
      for (var i = shown; i < end; i++) frag.appendChild(buildCard(matched[i]));
      listEl.appendChild(frag);
      shown = end;
    }
    updateStatus();
  }

  function fail() {
    statusEl.textContent = "병원별 자료를 불러오지 못했습니다. 잠시 후 새로고침하거나 아래 심평원 공식 조회에서 확인하세요.";
    statusEl.classList.add("is-error");
    listEl.textContent = "";
    listEl.appendChild(mk("p", "hp-norow", "병원별 자료를 불러오지 못했습니다. 잠시 후 새로고침하거나 아래 심평원 공식 조회에서 확인하세요."));
    moreBtn.hidden = true;
    if (controls) controls.hidden = true;
  }

  function init() {
    if (!D || !D.hosp || !D.rows || !D.codes || !D.sido || !D.sggu || !D.cl) {
      fail();
      return;
    }
    multi = D.codes.length > 1;
    if (!multi) {
      var codePill = section.querySelector(".hp-pill--code");
      if (codePill) codePill.hidden = true;
    }
    // 통합 검색에서 온 조건을 한 번만 적용한다(지역: 시·도 필터, 병원: 병원명 필터).
    var handed = takeHandoff(typeof D.slug === "string" ? D.slug : "");
    /* P3-01 A2: 검색 결과 클릭으로 넘어온 경우, 이동 직전에 보내지 못한 np_search_click 을
       도착 페이지에서 1회 보낸다. 담는 값은 enum result_type 뿐이다(검색어·병원명 없음). */
    if (handed && (handed.result_type === "item" || handed.result_type === "combo" || handed.result_type === "hospital")) {
      trackEvt("np_search_click", { result_type: handed.result_type, source: "header" });
    }
    var applied = [], missed = [];
    if (handed) {
      if (typeof handed.sido === "string" && sidoSel) {
        if (optionValue(sidoSel, handed.sido)) {
          sidoSel.value = handed.sido;
          applied.push("시·도 " + handed.sido);
        } else {
          missed.push(handed.sido);
        }
      }
      if (typeof handed.q === "string" && handed.q && qInput) {
        qInput.value = handed.q.slice(0, 60);
        exactQ = normName(qInput.value);
        applied.push("병원명 " + qInput.value);
      }
    }
    render(true);
    if (applied.length) {
      handoffNote("검색에서 고른 조건을 적용했습니다 — " + applied.join(" · ") +
        (missed.length ? " (이 항목에는 " + missed.join("·") + " 지역 병원별 신고 자료가 없습니다)" : "") +
        ". 새로고침하면 조건이 초기화됩니다.");
      setTimeout(function () { if (section.scrollIntoView) section.scrollIntoView({ block: "start" }); }, 30);
    } else if (missed.length) {
      handoffNote("이 항목에는 " + missed.join("·") + " 지역의 병원별 신고 자료가 없습니다.");
    } else if (location.hash && !userActive) {
      // P1-04 F-03: 초기 해시 스크롤이 JSON 렌더 전에 실행되면 짧은 문서 높이에 멈춘다.
      // 첫 렌더 뒤 한 번만 대상 위치로 다시 맞춘다(사용자 조작이 없을 때만).
      var hashId = location.hash.slice(1);
      var hashTarget = hashId && document.getElementById(hashId);
      if (hashTarget) {
        requestAnimationFrame(function () {
          if (!userActive) hashTarget.scrollIntoView();
        });
      }
    }
  }

  if (sidoSel) sidoSel.addEventListener("change", function () { trackEvt("np_hospital_filter", { facet: "sido" }); render(true); });
  if (clSel) clSel.addEventListener("change", function () { trackEvt("np_hospital_filter", { facet: "cl" }); render(true); });
  if (codeSel) codeSel.addEventListener("change", function () { trackEvt("np_hospital_filter", { facet: "code" }); render(true); });
  if (qInput) {
    qInput.addEventListener("input", function () {
      exactQ = null;   // 직접 고쳐 입력하면 부분 일치 검색으로 돌아간다
      clearTimeout(timer);
      timer = setTimeout(function () {
        render(true);
        /* 입력한 병원명 값은 보내지 않고, '병원명 필터를 썼다'는 enum(facet)만 보낸다. */
        trackEvt("np_hospital_filter", { facet: "name" });
      }, 120);
    });
    // 검색어가 주소나 폼으로 나가지 않게 한다(Enter 무시).
    qInput.addEventListener("keydown", function (e) {
      if (e.key === "Enter") e.preventDefault();
    });
  }
  if (resetBtn) {
    resetBtn.disabled = true;
    resetBtn.addEventListener("click", function () {
      if (sidoSel) sidoSel.value = "";
      if (clSel) clSel.value = "";
      if (codeSel) codeSel.value = "";
      if (qInput) qInput.value = "";
      exactQ = null;
      render(true);
      trackEvt("np_hospital_filter", { facet: "reset" });
    });
  }
  moreBtn.addEventListener("click", function () {
    trackEvt("np_hospital_more");
    render(false);
  });

  if (typeof window.fetch !== "function") {
    fail();
    return;
  }
  fetch(src, { credentials: "omit" })
    .then(function (res) {
      if (!res.ok) throw new Error("HTTP " + res.status);
      return res.json();
    })
    .then(function (data) { D = data; init(); })
    .catch(fail);
})();
