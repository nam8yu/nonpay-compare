/* 진료비 지도 — 항목 페이지 '병원별 신고 가격' 표 (2026-12-19)
   ─────────────────────────────────────────────────────────────
   페이지마다 <section id="hosp" data-hp-src="../data/hosp/{slug}.json"> 하나가 있고,
   이 스크립트는 그 항목의 JSON 한 개만 같은 사이트에서 fetch 해 표를 그린다.

   원칙
   · 시·도·종별·세부 항목·병원명 필터는 전부 브라우저 안에서만 동작한다.
     입력한 병원명은 서버로 보내지 않고, 주소(URL)에도 쓰지 않는다(GA4로도 가지 않는다).
   · 정렬은 서버가 정한 중립 순서(시·도 → 시군구 → 병원명 가나다순)를 그대로 쓴다.
     가격순 정렬·추천·최저가 강조·별점·배지가 없다.
   · 데이터에서 온 문자열은 textContent 로만 넣는다(HTML 문자열 조립 없음).
   · 처음 30행만 그리고 '더 보기'를 누를 때마다 30행씩 덧붙인다.
   JSON 구조는 scripts/build_hosp.py 머리말 참고. */
(function () {
  "use strict";

  var PAGE = 30;
  var section = document.getElementById("hosp");
  if (!section) return;
  var src = section.getAttribute("data-hp-src") || "";
  if (!src) return;

  var statusEl = document.getElementById("hp-status");
  var tbody = document.getElementById("hp-rows");
  var moreBtn = document.getElementById("hp-more");
  var sidoSel = document.getElementById("hp-sido");
  var clSel = document.getElementById("hp-cl");
  var codeSel = document.getElementById("hp-code");
  var qInput = document.getElementById("hp-q");
  var resetBtn = document.getElementById("hp-reset");
  var controls = section.querySelector(".hp-controls");
  if (!statusEl || !tbody || !moreBtn) return;

  var fmt = new Intl.NumberFormat("ko-KR");
  var D = null;
  var multi = false;
  var cols = 5;
  var matched = [];
  var shown = 0;
  var timer = null;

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

  function cell(label, cls, text) {
    var td = document.createElement("td");
    if (label) td.setAttribute("data-label", label);
    if (cls) td.className = cls;
    td.textContent = text;
    return td;
  }

  function buildRow(r) {
    var h = D.hosp[r[0]];
    var tr = document.createElement("tr");

    // 병원명 (행 제목) + 홈페이지 링크(주소가 유효할 때만)
    var th = document.createElement("th");
    th.scope = "row";
    th.className = "hp-name";
    var nm = document.createElement("span");
    nm.className = "hp-name-t";
    nm.textContent = h[0];
    th.appendChild(nm);
    var url = safeUrl(h[4]);
    if (url) {
      var a = document.createElement("a");
      a.className = "hp-site";
      a.href = url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.textContent = "홈페이지";
      a.setAttribute("aria-label", h[0] + " 홈페이지 (새 창)");
      th.appendChild(document.createTextNode(" "));
      th.appendChild(a);
    }
    tr.appendChild(th);

    tr.appendChild(cell("지역", "hp-region", regionText(h)));
    tr.appendChild(cell("종별", "hp-cl", D.cl[h[3]]));

    if (multi) {
      var c = D.codes[r[1]] || ["", "", ""];
      var tdCode = cell("세부 항목", "hp-code", c[1]);
      tdCode.title = c[2] + " (" + c[0] + ")";
      tr.appendChild(tdCode);
    }

    var price;
    if (!(r[2] > 0)) {
      price = cell("신고 가격", "hp-price num hp-check", "병원 확인 필요");
      price.title = "0원으로 신고된 값이 포함되어 있어 병원에 직접 확인이 필요합니다.";
    } else {
      price = cell("신고 가격", "hp-price num", priceText(r[2], r[3]));
    }
    tr.appendChild(price);

    var adt = cell("적용일", "hp-adt", r[4]);
    tr.appendChild(adt);
    return tr;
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
      tbody.textContent = "";
      if (matched.length === 0) {
        var tr = document.createElement("tr");
        var td = document.createElement("td");
        td.className = "hp-norow";
        td.colSpan = cols;
        td.textContent = "조건에 맞는 병원이 없습니다. 검색어나 필터를 바꿔 보세요.";
        tr.appendChild(td);
        tbody.appendChild(tr);
      }
    }
    if (matched.length > 0) {
      var frag = document.createDocumentFragment();
      var end = Math.min(matched.length, shown + PAGE);
      for (var i = shown; i < end; i++) frag.appendChild(buildRow(matched[i]));
      tbody.appendChild(frag);
      shown = end;
    }
    updateStatus();
  }

  function fail() {
    statusEl.textContent = "병원별 자료를 불러오지 못했습니다. 잠시 후 새로고침하거나 아래 심평원 공식 조회에서 확인하세요.";
    statusEl.classList.add("is-error");
    tbody.textContent = "";
    moreBtn.hidden = true;
    if (controls) controls.hidden = true;
  }

  function init() {
    if (!D || !D.hosp || !D.rows || !D.codes || !D.sido || !D.sggu || !D.cl) {
      fail();
      return;
    }
    multi = D.codes.length > 1;
    cols = multi ? 6 : 5;
    render(true);
  }

  if (sidoSel) sidoSel.addEventListener("change", function () { render(true); });
  if (clSel) clSel.addEventListener("change", function () { render(true); });
  if (codeSel) codeSel.addEventListener("change", function () { render(true); });
  if (qInput) {
    qInput.addEventListener("input", function () {
      clearTimeout(timer);
      timer = setTimeout(function () { render(true); }, 120);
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
      render(true);
    });
  }
  moreBtn.addEventListener("click", function () { render(false); });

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
