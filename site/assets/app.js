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
  /* 객체 키는 own-property 만 인정한다. ?item=__proto__ · ?item=constructor · ?item=toString
     처럼 프로토타입에서 상속된 키가 truthy 로 읽혀 기본 항목 대신 선택되지 않게 한다. */
  var ownKey = Object.prototype.hasOwnProperty;
  function has(obj, key) { return !!obj && ownKey.call(obj, key); }
  function own(obj, key) { return has(obj, key) ? obj[key] : undefined; }
  var won = new Intl.NumberFormat("ko-KR");
  var CL_ORDER = ["상급종합", "종합병원", "병원"];
  var TOP_REGIONS = 6;      // 처음에 보여 줄 지역 수 (선택 지역은 항상 포함)
  var DEFAULT_ITEM = "mri_spine";   // 첫 화면 기본 항목 = 허리·요천추 MRI

  /* 2026-07-01 관리급여로 전환된 항목 — 비급여 가격 비교를 하지 않는다. */
  var CONVERTED = { dose: true };
  /* 여러 코드(재료·제품·백신)로 나뉜 항목 — 재료를 고르기 전에는 비교하지 않는다. */
  var VAR_KIND = {
    implant: "재료", inlay: "재료", crown: "재료",
    dreamlens: "제품", shingles: "백신", flu: "백신",
    pneumococcal: "백신", hep_a: "백신", chickenpox: "백신",
    cataract_iol: "렌즈"
  };
  function isVariant(it) { return !!(it && it.stats && it.stats.basis === "variant_median"); }
  function isConverted(it) { return !!(it && has(CONVERTED, it.id) && CONVERTED[it.id]); }

  // GA4 이벤트 — 진료 항목명·입력 금액은 파라미터로 보내지 않는다.
  // params 는 enum 값만 가진 객체여야 한다(P3-01: hospital_list_filter 의 control 등).
  function track(name, params) {
    if (typeof window.gtag !== "function") return;
    if (params) window.gtag("event", name, params);
    else window.gtag("event", name);
  }
  var quoteStarted = false, quoteTimer = null;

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
  function josaEul(word) {
    var last = String(word || "").charCodeAt(String(word || "").length - 1) - 0xac00;
    return last >= 0 && last < 11172 && last % 28 !== 0 ? "을" : "를";
  }
  /* 마지막 한글 글자의 받침으로 은/는을 고른다(괄호·영문·숫자 뒤는 건너뛴다).
     예: 도수치료 (1회)→는 · 임플란트 (1치아)→는 · 드림렌즈 (각막교정렌즈)→는 ·
     인레이 (재료별)→은 · 조절성 인공수정체 (다초점·난시교정 등)→은. */
  function josaEunNeun(word) {
    var s = String(word || "");
    for (var i = s.length - 1; i >= 0; i--) {
      var c = s.charCodeAt(i) - 0xac00;
      if (c >= 0 && c < 11172) return c % 28 !== 0 ? "은" : "는";
    }
    return "는";
  }
  function deltaClass(n) {
    if (n == null) return "mid";
    if (Math.abs(n) < 3) return "mid";
    return n > 0 ? "up" : "down";
  }
  function clamp(n) { return Math.max(0, Math.min(100, n)); }

  /* P0-01 보건복지부 고시 상한 — data/caps.js 의 window.NP_CAPS.
     판정은 엄격한 초과(>)만 사용한다. 상한과 같은 금액(== cap)은 경고하지 않는다. */
  var CAPS = (window.NP_CAPS && typeof window.NP_CAPS === "object") ? window.NP_CAPS : null;

  /* 시·도별 신고 의료기관 수 — data/region_counts.js 의 window.NP_SIDO_COUNTS.
     병원별 슬림 JSON 의 hosp 배열(ykiho 당 1행)을 시·도별로 센 수다(빌드가 매번 계산).
     의료기관이 3곳 이하인 지역은 ‘표본 적음’으로 표시한다. */
  var SIDO_COUNTS = (window.NP_SIDO_COUNTS && typeof window.NP_SIDO_COUNTS === "object") ? window.NP_SIDO_COUNTS : null;
  var SMALL_SAMPLE_MAX = 3;
  function regionCount(it, sido) {
    if (!SIDO_COUNTS || !SIDO_COUNTS.items) return null;
    var rec = own(SIDO_COUNTS.items, it.slug || it.id);
    if (!rec) return null;
    var v = own(rec, sido);
    if (!v || !v.length) return null;
    return { hospitals: v[0], rows: v[1] };
  }
  function capFor(it) {
    if (!CAPS || !CAPS.items || !it) return null;
    var key = it.slug || it.id;
    return own(CAPS.items, key) || own(CAPS.items, it.id) || null;
  }
  function capReg() { return (CAPS && CAPS.regulation) ? CAPS.regulation : null; }
  function capBadgeHtml() {
    var reg = capReg();
    if (!reg) return "";
    return '<span class="cap-badge" title="' + esc(reg.badge_title) + '">' + esc(reg.badge_text) + '</span>';
  }
  /* 앞 문장이 이미 ‘…은 고시 상한 …을 초과한 신고값입니다.’ 라고 말할 때는
     notice_text 첫 문장을 빼고 뒤 본문만 쓴다(같은 문장이 연달아 두 번 찍히지 않게). */
  function capNoticeBody() {
    var reg = capReg();
    var t = (reg && reg.notice_text) || "";
    var head = "고시 상한을 초과하는 신고값입니다. ";
    return t.indexOf(head) === 0 ? t.slice(head.length) : t;
  }
  function capSentence(cap) {
    var reg = capReg();
    if (!cap || !reg) return "";
    return "고시 상한 " + money(cap.cap) + "(" + esc(reg.notice_no) + ")이 적용되는 제증명 항목입니다.";
  }

  /* ── 항목 → 가이드 연결 ──────────────────────────────── */
  var GUIDE_INFO = {
    "guides/nonpay-basics.html": {
      title: "비급여·선택진료·전액본인부담, 뭐가 다른가요",
      desc: "진료비 고지서의 네 가지 표기와 병원 비급여 고지 확인 방법."
    },
    "guides/insurance-claim.html": {
      title: "비급여 진료비, 실손보험으로 돌려받는 방법",
      desc: "병원에서 챙길 서류, 청구 경로, 3년의 기한, 반려되는 이유."
    },
    "guides/mri-cost-guide.html": {
      title: "MRI 비용, 무엇이 가격을 가르나",
      desc: "부위·조영제·종별에 따른 차이와 2026년 지역별 중간값."
    },
    "guides/ultrasound-guide.html": {
      title: "복부·갑상선·유방 초음파, 가격이 다른 이유",
      desc: "검사 범위와 장비, 판독 방식에 따라 갈리는 초음파 값."
    },
    "guides/endoscopy-sedation-guide.html": {
      title: "수면 위내시경, 진정료가 따로 붙는 이유",
      desc: "진정관리료와 검사비를 나눠 보는 법, 예약 전 확인 사항."
    },
    "guides/dental-implant-cost.html": {
      title: "임플란트·크라운, 견적서에서 확인할 것",
      desc: "재료별 가격 차이와 뼈이식·발치 같은 추가 비용."
    },
    "guides/physical-therapy-cost.html": {
      title: "체외충격파·도수치료, 관리급여 전환과 회차권",
      desc: "도수치료 관리급여 기준과 체외충격파 회차권 계산법."
    },
    "guides/hospital-room-cost.html": {
      title: "상급병실료, 하루 차액이 총액이 되는 순간",
      desc: "1인실·2인실 차액 계산과 입원 전 확인 사항."
    },
    "guides/vaccine-cost.html": {
      title: "대상포진·독감 예방접종, 병원마다 왜 다를까",
      desc: "백신 종류와 접종 시기, 병원별 가격 차이의 이유."
    },
    "guides/medical-certificate-cost.html": {
      title: "진단서·영문 진단서 수수료, 왜 병원마다 다를까",
      desc: "제증명 수수료의 기준과 발급 전에 알아둘 점."
    },
    "guides/hospital-type-price.html": {
      title: "같은 검사인데 왜 병원마다 가격이 다를까",
      desc: "종별·장비·재료가 비급여 가격을 가르는 구조."
    },
    "guides/checkup-nonpay.html": {
      title: "건강검진과 비급여, 어디까지가 무료인가",
      desc: "국가검진 항목과 추가 비급여 검사를 구분하는 법."
    }
  };

  var ITEM_GUIDE = {
    dose: "guides/physical-therapy-cost.html",
    shockwave: "guides/physical-therapy-cost.html",
    prolo: "guides/hospital-type-price.html",
    mri_brain: "guides/mri-cost-guide.html",
    mri_spine: "guides/mri-cost-guide.html",
    mri_neck: "guides/mri-cost-guide.html",
    us_abdomen: "guides/ultrasound-guide.html",
    us_thyroid: "guides/ultrasound-guide.html",
    us_breast: "guides/ultrasound-guide.html",
    endo_sedation: "guides/endoscopy-sedation-guide.html",
    implant: "guides/dental-implant-cost.html",
    crown: "guides/dental-implant-cost.html",
    room_1p: "guides/hospital-room-cost.html",
    room_2p: "guides/hospital-room-cost.html",
    shingles: "guides/vaccine-cost.html",
    flu: "guides/vaccine-cost.html",
    cert_diagnosis: "guides/medical-certificate-cost.html",
    cert_en: "guides/medical-certificate-cost.html",
    chuna: "guides/nonpay-basics.html",
    lasik: "guides/nonpay-basics.html"
  };

  var CATEGORY_GUIDE = {
    "재활·물리치료": "guides/physical-therapy-cost.html",
    "영상검사": "guides/mri-cost-guide.html",
    "내시경·검사": "guides/endoscopy-sedation-guide.html",
    "치과": "guides/dental-implant-cost.html",
    "입원·병실": "guides/hospital-room-cost.html",
    "예방접종": "guides/vaccine-cost.html",
    "제증명": "guides/medical-certificate-cost.html",
    "한방": "guides/nonpay-basics.html",
    "안과": "guides/nonpay-basics.html"
  };

  function guideFor(it) {
    var file = own(ITEM_GUIDE, it.id) || own(CATEGORY_GUIDE, it.category) || "guides/nonpay-basics.html";
    if (!has(GUIDE_INFO, file)) file = "guides/nonpay-basics.html";
    var info = GUIDE_INFO[file];
    return { file: file, title: info.title, desc: info.desc };
  }

  var el = {
    item: $("#item"), sido: $("#sido"), quick: $("#quick"),
    summary: $("#summary"), region: $("#region-list"), regionNote: $("#region-note"),
    regionToggle: $("#region-toggle"),
    cl: $("#cl-list"), clInsight: $("#cl-insight"),
    detail: $("#item-detail"), table: $("#all-items"),
    quote: $("#quote"), quoteOut: $("#quote-result"), quoteClear: $("#quote-clear"),
    stamp: $("#stamp"), count: $("#item-count"), sdCount: $("#sido-count"),
    hospCount: $("#hosp-count"), rowCount: $("#row-count"),
    stdDates: $("#std-dates"), adtRange: $("#adt-range"), collectedDate: $("#collected-date"),
    hospLink: $("#ql-hosp"), hospLinkItem: $("#ql-hosp-item")
  };

  /* 홈 상단 주요 기능 타일 4개의 이용 기록 — 타일 id → enum. 값은 상수 표에서만 온다. */
  var FT_ROUTE = { "ql-hosp": "hosp", "ft-region": "region", "ft-tcc": "tcc", "ft-credit": "credit" };

  var DATA, items = Object.create(null), sidos = [];
  var state = { item: "", sido: "", quote: null, variant: null, handoff: false };
  var regionExpanded = false;

  /* 검색에서 넘어온 조건(지역)을 sessionStorage 에서 한 번만 꺼낸다.
     주소(URL)나 외부 요청에는 싣지 않는다. 읽자마자 지우므로 새로고침하면 초기화된다. */
  var HANDOFF_KEY = "np_search_handoff";
  function takeHandoff() {
    try {
      var raw = sessionStorage.getItem(HANDOFF_KEY);
      if (!raw) return null;
      sessionStorage.removeItem(HANDOFF_KEY);
      var d = JSON.parse(raw);
      if (!d || d.v !== 1 || typeof d.t !== "number") return null;
      if (new Date().getTime() - d.t > 120000) return null;
      return d;
    } catch (e) { return null; }
  }

  /* ── 데이터 준비 ───────────────────────────────────────── */
  function boot(data) {
    DATA = data;
    data.items.forEach(function (it) {
      if (it && typeof it.id === "string") items[it.id] = it;
    });
    sidos = (data.meta && data.meta.sidos) || [];

    if (data.meta && data.meta.sample_mode) showSampleBar();
    if (el.stamp && data.meta) {
      var ds = (data.meta.standard_dates && data.meta.standard_dates.length)
        ? data.meta.standard_dates.slice().sort()
        : [data.meta.standard_date];
      var pretty = function (d) {
        if (!d) return "—";
        var p = d.split("-");
        return p.length === 3 ? p[0] + ". " + parseInt(p[1], 10) + ". " + parseInt(p[2], 10) + "." : d;
      };
      var first = ds[0] || "", last = ds[ds.length - 1] || "";
      var lp = last ? last.split("-") : [];
      var tail = lp.length === 3 ? parseInt(lp[1], 10) + ". " + parseInt(lp[2], 10) + "." : "—";
      var datesTxt = first === last ? pretty(first) : pretty(first) + " ~ " + tail;
      if (el.stamp) el.stamp.textContent = "기준일 " + datesTxt;
      if (el.stdDates) el.stdDates.textContent = datesTxt;
    }
    /* 신고 가격 적용일·수집일 — 빌드가 심은 원시값(같은 데이터에서 계산)을 그대로 다시 그린다. */
    var rawAmin = $("#home-adt-min"), rawAmax = $("#home-adt-max"), rawCollected = $("#home-collected");
    if (el.adtRange && rawAmin && rawAmax) {
      el.adtRange.textContent = rawAmin.textContent.trim() + " ~ " + rawAmax.textContent.trim();
    }
    if (el.collectedDate && rawCollected) el.collectedDate.textContent = rawCollected.textContent.trim();
    if (el.count) el.count.textContent = data.items.length;
    if (el.sdCount) el.sdCount.textContent = sidos.length;
    /* 의료기관 수(ykiho 기준)·신고 자료 건수 — 빌드가 심은 값을 같은 숫자로 다시 그린다. */
    var rawH = $("#home-hospitals"), rawR = $("#home-rows");
    if (el.hospCount && rawH) {
      var hv = parseInt(rawH.textContent.replace(/[^0-9]/g, ""), 10);
      if (isFinite(hv)) el.hospCount.textContent = hv.toLocaleString("ko-KR");
    }
    if (el.rowCount && rawR) {
      var rv = parseInt(rawR.textContent.replace(/[^0-9]/g, ""), 10);
      if (isFinite(rv)) el.rowCount.textContent = rv.toLocaleString("ko-KR");
    }

    readUrl();
    buildItemSelect();
    buildSidoSelect();
    /* 첫 상태는 빌드 시점에 HTML 로 그려 두었다(scripts/static_home.py).
       그 마크업이 있으면 첫 렌더를 건너뛰어 레이아웃 이동(CLS)을 만들지 않고,
       항목·지역을 바꿀 때만 다시 그린다. */
    var hasStatic = !!(el.summary && el.summary.querySelector(".stat"));
    if (!hasStatic) {
      buildQuick();
      buildAllTable();
    }
    bind();
    /* 정적 첫 화면은 기본 항목(전주·요천추 MRI)·전국 기준일 때만 맞다.
       주소에 다른 항목·지역이 있으면 정적 마크업을 그대로 두면 안 되므로 다시 그린다. */
    if (hasStatic && state.item === DEFAULT_ITEM && !state.sido) {
      renderQuickState();
      updateHospLink(own(items, state.item));
    } else {
      render();
    }
    /* 다른 페이지에서 지역 결과로 넘어온 경우 비교 영역으로 내려 준다(주소에는 해시를 남기지 않는다). */
    if (state.handoff) {
      var hsec = document.getElementById("compare");
      if (hsec && hsec.scrollIntoView) hsec.scrollIntoView({ block: "start" });
    }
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
    var first = has(items, DEFAULT_ITEM) ? DEFAULT_ITEM
      : (has(items, DATA.items[0] && DATA.items[0].id) ? DATA.items[0].id : "");
    var q = p.get("item");
    state.item = has(items, q) ? q : first;
    state.variant = null;
    var s = p.get("sido") || p.get("region") || "";
    state.sido = sidos.indexOf(s) >= 0 ? s : "";
    state.handoff = false;
    var handed = takeHandoff();
    if (!state.sido && handed && typeof handed.sido === "string" && sidos.indexOf(handed.sido) >= 0) {
      state.sido = handed.sido;
      state.handoff = true;   // 검색에서 온 지역 조건은 주소에 남기지 않는다
    }
    /* P3-01 A2: 다른 페이지에서 지역 검색 결과를 눌러 넘어온 경우, 이동 직전에 보내지 못한(유실된)
       np_search_click 을 도착 페이지에서 1회 보낸다. 담는 값은 enum result_type 뿐이다. */
    if (handed && handed.result_type === "region") {
      track("np_search_click", { result_type: "region", source: "header" });
    }
  }

  function writeUrl() {
    var p = new URLSearchParams();
    if (state.item) p.set("item", state.item);
    if (state.sido && !state.handoff) p.set("sido", state.sido);
    /* 카테고리 칩으로 들어온 ?cat= 값은 항목을 바꿔도 유지한다. */
    var cat = new URLSearchParams(location.search).get("cat");
    if (cat) p.set("cat", cat);
    try {
      history.replaceState(null, "", p.toString() ? "?" + p.toString() : location.pathname);
    } catch (err) {
      /* file:// 로 열면 주소 변경이 막힐 수 있습니다. 화면은 그대로 동작합니다. */
    }
  }

  /* ── 컨트롤 ───────────────────────────────────────────── */
  function buildItemSelect() {
    if (!el.item) return;
    var groups = Object.create(null), order = [];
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
    el.quick.innerHTML = picks.filter(function (id) { return has(items, id); }).map(function (id) {
      return '<button type="button" data-item="' + esc(id) + '" aria-pressed="false">' +
        esc(items[id].name) + "</button>";
    }).join("");
  }

  function buildAllTable() {
    if (!el.table) return;
    var groups = Object.create(null), order = [];
    DATA.items.forEach(function (it) {
      if (!groups[it.category]) { groups[it.category] = []; order.push(it.category); }
      groups[it.category].push(it);
    });
    var varN = DATA.items.filter(isVariant).length;
    el.table.innerHTML = '<thead><tr><th scope="col">항목</th><th scope="col">전국 중간값(‘대표값’ 배지 ' + varN + '개 항목)</th>' +
      '<th scope="col">전국 평균</th><th scope="col">전국 신고 최저~최고</th></tr></thead>' +
      order.map(function (cat) {
      var body = groups[cat].map(function (it) {
        var s = it.stats || {};
        var cap = capFor(it);
        var itemCell = '<button type="button" class="linkish" data-item="' + esc(it.id) + '">' + esc(it.name) + "</button>" +
          (cap ? ' <span class="cap-ref">고시 상한 ' + money(cap.cap) + "</span>" : "");
        var rng = (s.min != null ? money(s.min) + " ~ " + money(s.max)
          : (s.max != null ? "전국 최고 " + money(s.max) : "–"));
        if (cap && s.max != null && s.max > cap.cap) rng += " " + capBadgeHtml();
        return "<tr><td>" + itemCell + "</td>" +
          '<td class="num">' + (isConverted(it) ? "관리급여" : money(s.median) +
            (isVariant(it) ? ' <span class="badge mid">대표값</span>' : "")) + "</td>" +
          '<td class="num">' + (isConverted(it) || isVariant(it) ? "–" : money(s.avg)) + "</td>" +
          '<td class="num range">' + rng + "</td></tr>";
      }).join("");
      return "<tbody><tr class=\"grp\"><th scope=\"colgroup\" colspan=\"4\">" + esc(cat) + "</th></tr>" +
        body + "</tbody>";
    }).join("");
    var noteEl = document.getElementById("cap-home-note");
    var reg = capReg();
    if (noteEl && reg) noteEl.textContent = reg.home_note_prefix + reg.notice_text;
  }

  function bind() {
    el.item && el.item.addEventListener("change", function () {
      state.item = el.item.value;
      state.quote = null;
      state.variant = null;
      if (el.quote) el.quote.value = "";
      track("hospital_list_filter", { control: "item" });
      render();
      scrollToCompare();
    });
    el.sido && el.sido.addEventListener("change", function () {
      state.sido = el.sido.value;
      state.handoff = false;
      track("hospital_list_filter", { control: "sido" });
      render();
    });
    el.quick && el.quick.addEventListener("click", function (e) {
      var b = e.target.closest("button[data-item]");
      if (b) pickItem(b.getAttribute("data-item"), "quick");
    });
    el.table && el.table.addEventListener("click", function (e) {
      var b = e.target.closest("button[data-item]");
      if (b) pickItem(b.getAttribute("data-item"), "table");
    });
    el.detail && el.detail.addEventListener("click", function (e) {
      var b = e.target.closest("button[data-item]");
      if (b) pickItem(b.getAttribute("data-item"), "related");
    });
    el.region && el.region.addEventListener("click", function (e) {
      var row = e.target.closest("[data-sido]");
      if (!row) return;
      var s = row.getAttribute("data-sido");
      state.sido = state.sido === s ? "" : s;
      state.handoff = false;
      if (el.sido) el.sido.value = state.sido;
      track("hospital_list_filter", { control: "region" });
      render();
    });
    el.regionToggle && el.regionToggle.addEventListener("click", function () {
      regionExpanded = !regionExpanded;
      var current = own(items, state.item);
      if (current) renderRegion(current);
    });
    el.quote && el.quote.addEventListener("input", function () {
      var digits = el.quote.value.replace(/[^\d]/g, "").slice(0, 12);
      state.quote = digits ? parseInt(digits, 10) : null;
      // 입력 중에 값을 다시 쓰면 커서가 끝으로 튄다. 커서 앞 숫자 개수를 기준으로 자리를 되찾는다.
      var pos = el.quote.selectionStart || 0;
      var before = el.quote.value.slice(0, pos).replace(/[^\d]/g, "").length;
      var text = digits ? won.format(parseInt(digits, 10)) : "";
      if (text !== el.quote.value) {
        el.quote.value = text;
        var i = 0, seen = 0;
        while (i < text.length && seen < before) {
          if (/\d/.test(text.charAt(i))) seen++;
          i++;
        }
        try { el.quote.setSelectionRange(i, i); } catch (e) {}
      }
      renderQuote();
    });
    el.quoteClear && el.quoteClear.addEventListener("click", function () {
      state.quote = null;
      if (el.quote) { el.quote.value = ""; el.quote.focus(); }
      renderQuote();
    });
    /* 홈에서 고른 시·도를 '병원별 신고 가격 조회' 착지 페이지에도 넘긴다(URL·서버·GA 로 보내지 않고 sessionStorage 1회 전달). */
    el.hospLink && el.hospLink.addEventListener("click", function () {
      if (!state.sido) return;
      var cur = own(items, state.item);
      try {
        sessionStorage.setItem(HANDOFF_KEY, JSON.stringify({
          v: 1, t: new Date().getTime(), slug: cur ? (cur.slug || cur.id) : "", sido: state.sido
        }));
      } catch (e) {}
    });
    /* 홈 상단 주요 기능 타일(병원별 신고 가격 조회·지역별 비교·총비용 계산기·세액공제 계산기) 이용 기록.
       어느 타일인지는 상수 enum(np_route)만 보낸다. 검색어·병원명·금액은 보내지 않는다. */
    var ftBox = document.querySelector(".feature-tiles");
    ftBox && ftBox.addEventListener("click", function (e) {
      var a = e.target && e.target.closest ? e.target.closest("a.ft") : null;
      if (!a) return;
      var route = own(FT_ROUTE, a.id) || "other";
      track("np_quick_access", { place: "home_tile", np_route: route });
    });
    el.quoteOut && el.quoteOut.addEventListener("click", function (e) {
      var vb = e.target.closest("[data-variant]");
      if (vb) {
        var idx = parseInt(vb.getAttribute("data-variant"), 10);
        if (!isFinite(idx) || state.variant === idx) return;
        state.variant = idx;
        state.quote = null;
        if (el.quote) el.quote.value = "";
        renderQuote();
        return;
      }
      var b = e.target.closest("[data-quote]");
      if (!b || !el.quote) return;
      var v = parseInt(b.getAttribute("data-quote"), 10);
      state.quote = v || null;
      el.quote.value = v ? won.format(v) : "";
      renderQuote();
    });
  }

  function pickItem(id, control) {
    if (!has(items, id)) return;
    state.item = id;
    state.quote = null;
    state.variant = null;
    if (el.item) el.item.value = id;
    if (el.quote) el.quote.value = "";
    /* A6: 퀵버튼·전체 항목 표·같은 분류 항목에서 고른 경로도 hospital_list_filter 로 센다.
       항목명·지역명 값은 파라미터로 보내지 않는다(control enum 만). */
    var okControl = control === "quick" || control === "table" || control === "related";
    if (okControl) track("hospital_list_filter", { control: control });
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
  function setSectionTitles(it) {
    var vari = isVariant(it);
    var rt = document.getElementById("region-title");
    if (rt) rt.textContent = vari ? "시·도별 대표값" : "시·도별 중간값";
    var rs = document.getElementById("region-sub");
    if (rs) rs.textContent = vari
      ? "같은 항목을 지역별로 세운 표입니다. 막대는 지역 간 차이를 보여 주고, 오른쪽 %는 전국 대표값 대비 차이입니다. 코드가 여러 개인 항목은 지역 대표값(코드별 중간값의 중앙값)을 쓰며, 재료·백신·제품·렌즈별 전국 중간값과는 다른 값입니다."
      : "같은 항목을 지역별로 세운 표입니다. 막대는 지역 간 차이를 보여 주고, 오른쪽 %는 전국 중간값 대비 차이입니다.";
    var ct = document.getElementById("cl-title");
    if (ct) ct.textContent = vari ? "병원 종별 대표값" : "병원 종별 중간값";
    var cs = document.getElementById("cl-sub");
    if (cs) cs.textContent = vari
      ? "상급종합·종합병원·병원의 차이입니다. 코드가 여러 개인 항목은 종별 대표값(코드별 중간값의 중앙값)을 씁니다."
      : "상급종합·종합병원·병원의 차이입니다.";
  }

  function render() {
    var it = own(items, state.item);
    if (!it) return;
    setSectionTitles(it);
    renderSummary(it);
    renderRegion(it);
    renderCl(it);
    renderDetail(it);
    renderQuote();
    renderQuickState();
    updateHospLink(it);
    writeUrl();
  }

  /* '병원별 신고 가격 조회' 바로가기 — 현재 선택한 항목의 항목 페이지 #hosp 섹션으로 연결 */
  function updateHospLink(it) {
    if (!it || !el.hospLink) return;
    el.hospLink.setAttribute("href", "items/" + (it.slug || it.id) + ".html#hosp");
    el.hospLink.setAttribute("aria-label", "병원별 신고 가격 조회 — " + it.name + " 병원별 신고 가격 표로 이동");
    if (el.hospLinkItem) el.hospLinkItem.textContent = it.name;
  }

  function renderQuickState() {
    if (!el.quick) return;
    Array.prototype.forEach.call(el.quick.querySelectorAll("[data-item]"), function (b) {
      b.setAttribute("aria-pressed", b.getAttribute("data-item") === state.item ? "true" : "false");
    });
  }

  function renderSummary(it) {
    if (!el.summary) return;
    var s = it.stats || {};
    var row = currentSidoRow(it);
    var regionMed = row ? row.median : null;
    var diff = regionMed != null && s.median ? ((regionMed - s.median) / s.median) * 100 : null;
    var natWord = isVariant(it) ? "전국 대표값" : "전국 중간값";
    var regionHint;
    if (!state.sido) regionHint = sidos.length + "개 시·도 중 선택";
    else if (!row) regionHint = "이 지역 자료 없음";
    else if (diff == null) regionHint = "비교 불가";
    else if (Math.abs(diff) < 1) regionHint = natWord + "과 같은 수준";
    else regionHint = natWord + "보다 " + Math.round(Math.abs(diff)) + "% " + (diff > 0 ? "높음" : "낮음");

    var clRows = (it.by_cl || []).slice().sort(function (a, b) { return b.median - a.median; });
    var spread = clRows.length > 1 && clRows[clRows.length - 1].median
      ? (clRows[0].median / clRows[clRows.length - 1].median) : null;
    var spreadHint = clRows.length > 1
      ? clRows[0].cl + " ↔ " + clRows[clRows.length - 1].cl
      : (clRows.length ? clRows[0].cl + " 통계만 공개" : "자료 없음");

    if (isConverted(it)) {
      el.summary.innerHTML = [
        stat("관리급여", "2026. 7. 1. 전환", "비급여 가격 비교를 중단했습니다"),
        stat("본인부담", "수가·부담률", "항목 페이지에서 확인"),
        stat("인정 기준", "주 2회", "연 15회(예외 인정 시 24회)"),
        stat("비급여 신고 중간값", money(s.median), "참고자료 · 급여 본인부담과 다름")
      ].join("");
      return;
    }
    var kind = own(VAR_KIND, it.id) || "제품·재료";
    var vari = isVariant(it);
    var third = vari
      ? stat("대표값 계산", kind + "별 중간값", "코드 " + ((s.code_count || (it.variants || []).length)) + "개의 중앙값")
      : stat("전국 평균", money(s.avg), "평균은 비싼 병원 쪽으로 끌립니다");
    el.summary.innerHTML = [
      stat(vari ? "전국 대표값" : "전국 중간값", money(s.median), vari ? kind + "별 중간값의 중앙값" : "병원급 이상 신고값의 중간"),
      state.sido
        ? stat(state.sido + (vari ? " 대표값" : " 중간값"), regionMed != null ? money(regionMed) : "–", regionHint)
        : stat(vari ? "시·도별 대표값" : "시·도 중간값", sidos.length + "개 지역", "지역을 고르면 전국과 비교"),
      third,
      stat("종별 격차", spread ? "약 " + spread.toFixed(1) + "배" : "–", spreadHint)
    ].join("");
  }

  function stat(label, value, hint) {
    return '<div class="stat"><span class="s-label">' + esc(label) + "</span>" +
      '<span class="s-value">' + value + "</span>" +
      '<span class="hint">' + esc(hint || "") + "</span></div>";
  }

  function regionRowHtml(r, s, max, natWord, c) {
    var d = s.median ? ((r.median - s.median) / s.median) * 100 : null;
    var on = r.sido === state.sido;
    var tip = (natWord || "전국 중간값") + " 대비 " + pct(d);
    var small = !!(c && c.hospitals > 0 && c.hospitals <= SMALL_SAMPLE_MAX);
    var fullTip = tip + (c ? " · 신고 의료기관 " + c.hospitals + "곳 · 신고 " + c.rows + "건" + (small ? " · 표본 적음(" + SMALL_SAMPLE_MAX + "곳 이하)" : "") : "");
    var cnt = c ? '<span class="scount">' + c.hospitals.toLocaleString("ko-KR") + "곳" +
      (small ? '<span class="ss-badge">표본 적음</span>' : "") + "</span>" : "";
    return '<button type="button" class="srow' + (on ? " on" : "") + (small ? " is-small" : "") + '" data-sido="' + esc(r.sido) +
      '" aria-pressed="' + (on ? "true" : "false") + '" title="' + esc(fullTip) + '" aria-label="' + esc(r.sido + " " + fullTip) + '">' +
      '<span class="sname"><span class="sname-t">' + esc(r.sido) + "</span>" + cnt + "</span>" +
      '<span class="sbar"><i style="width:' + Math.max(3, (r.median / max) * 100).toFixed(1) + '%"></i></span>' +
      '<span class="sval">' + money(r.median) + "</span>" +
      '<span class="sdelta ' + deltaClass(d) + '">' + pct(d) + "</span>" +
      "</button>";
  }

  function renderRegion(it) {
    if (!el.region) return;
    var s = it.stats || {};
    var rows = (it.by_sido || []).slice().sort(function (a, b) { return b.median - a.median; });
    if (el.regionToggle) el.regionToggle.hidden = true;
    if (!rows.length) {
      el.region.innerHTML = '<p class="plain">이 항목은 지역별 통계가 없습니다.</p>';
      if (el.regionNote) el.regionNote.textContent = "";
      return;
    }
    var max = Math.max.apply(null, rows.map(function (r) { return r.median; }));

    var visible = rows.slice(0, TOP_REGIONS);
    if (state.sido) {
      var sel = rows.filter(function (r) { return r.sido === state.sido; })[0];
      if (sel && visible.indexOf(sel) < 0) visible = visible.concat([sel]);
    }
    var list = regionExpanded ? rows : visible;

    var natWord = isVariant(it) ? "전국 대표값" : "전국 중간값";
    el.region.innerHTML = list.map(function (r) { return regionRowHtml(r, s, max, natWord, regionCount(it, r.sido)); }).join("");

    var hiddenCount = rows.length - visible.length;
    if (el.regionToggle && rows.length > TOP_REGIONS && hiddenCount > 0) {
      el.regionToggle.hidden = false;
      el.regionToggle.textContent = regionExpanded
        ? "상위 " + TOP_REGIONS + "개 지역만 보기"
        : rows.length + "개 지역 전체 보기";
      el.regionToggle.setAttribute("aria-expanded", regionExpanded ? "true" : "false");
    } else if (el.regionToggle) {
      el.regionToggle.hidden = true;
    }

    if (el.regionNote) {
      var missing = sidos.filter(function (name) {
        return !rows.some(function (r) { return r.sido === name; });
      });
      var parts = [];
      if (rows.length > 1 && rows[0].median && rows[rows.length - 1].median) {
        parts.push((isVariant(it) ? "시·도 대표값" : "시·도 중간값") + "이 가장 높은 곳은 " + rows[0].sido + " " + money(rows[0].median) + ", 가장 낮은 곳은 " +
          rows[rows.length - 1].sido + " " + money(rows[rows.length - 1].median) + " (" +
          (rows[0].median / rows[rows.length - 1].median).toFixed(1) + "배).");
      }
      if (missing.length) {
        parts.push("표시되지 않은 지역: " + missing.join(", "));
      }
      parts.push("지역 이름 아래 숫자는 그 항목을 신고한 병원급 이상 의료기관 수(ykiho 기준)이고, " + SMALL_SAMPLE_MAX + "곳 이하는 ‘표본 적음’으로 표시합니다.");
      var smallSidos = rows.filter(function (r) {
        var c = regionCount(it, r.sido);
        return !!(c && c.hospitals > 0 && c.hospitals <= SMALL_SAMPLE_MAX);
      });
      if (smallSidos.length) {
        parts.push("이 항목의 ‘표본 적음’ 지역: " + smallSidos.map(function (r) {
          return r.sido + " " + regionCount(it, r.sido).hospitals + "곳";
        }).join(", ") + ".");
      }
      if (isVariant(it)) {
        var vkind = own(VAR_KIND, it.id) || "제품·재료";
        var vs = (it.variants || []).slice(0, 3).map(function (v) { return v.name + " " + money(v.median); }).join(" · ");
        parts.push("이 항목은 코드가 여러 개라 ‘시·도 대표값’은 그 지역에서 공개된 코드별 중간값의 중앙값입니다. " + vkind +
          "별 전국 중간값(" + vs + ((it.variants || []).length > 3 ? " 등 " + it.variants.length + "개" : "") + ")과는 계산 범위가 다릅니다.");
      }
      parts.push(state.sido
        ? state.sido + josaEul(state.sido) + " 기준으로 요약과 신고 가격 기준선 비교가 바뀌었습니다. 다시 누르면 전국 기준으로 돌아갑니다."
        : "지역 이름을 누르면 그 지역 기준으로 요약과 신고 가격 기준선 비교가 바뀝니다.");
      var capS = capSentence(capFor(it));
      if (capS) parts.push(capS);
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
        '<span class="cl-note">' + (isVariant(it) ? "전국 대표값 대비" : "전국 중간값 대비") + "</span></div>" +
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
        el.clInsight.textContent = "공개된 종별 " + (isVariant(it) ? "대표값" : "중간값") + "이 모두 " + money(hi.median) + "으로 같습니다.";
      } else if (hi.min != null && hi.min === hi.max && hi.median === hi.avg) {
        el.clInsight.textContent = hi.cl + " 통계가 한 가지 값(" + money(hi.median) +
          ")으로만 모여 있어 참고용입니다.";
      } else {
        el.clInsight.textContent = hi.cl + subject(hi.cl) + " " + lo.cl + "보다 약 " +
          (hi.median / lo.median).toFixed(1) + "배 높습니다. " +
          money(hi.median) + " vs " + money(lo.median);
      }
      var capS = capSentence(capFor(it));
      if (capS) el.clInsight.textContent += " " + capS;
    }
  }

  function renderDetail(it) {
    if (!el.detail) return;
    var s = it.stats || {};
    var guide = guideFor(it);

    var parts = ['<div class="detail-grid"><div class="detail-main">'];
    parts.push('<div class="detail-title"><h3>' + esc(it.name) + "</h3>" +
      "<span>" + esc(it.category) + " · " + esc(it.unit) + " 기준</span></div>");
    parts.push('<dl class="kv">');
    parts.push("<dt>심평원 항목명</dt><dd>" + esc(it.official_name) + "</dd>");
    var sd = (it.standard_date || "").split("-");
    parts.push("<dt>통계 기준일</dt><dd>" + esc(sd.length === 3 ? sd[0] + ". " + parseInt(sd[1], 10) + ". " + parseInt(sd[2], 10) + "." : (it.standard_date || "")) + "</dd>");
    parts.push('<dt>통계 코드</dt><dd class="code">' + it.codes.map(esc).join(", ") + "</dd>");
    if (s.basis === "variant_median") {
      parts.push("<dt>대표값 계산</dt><dd>대표값은 코드별 신고 중간값의 중앙값(코드 " +
        (s.code_count || it.codes.length) + "개)</dd>");
    }
    var cap = capFor(it);
    if (cap) {
      var creg = capReg();
      parts.push("<dt>고시 상한</dt><dd><strong>" + money(cap.cap) + "</strong> · " +
        esc(creg.notice_no) + ' <a class="cap-src-link" href="' + esc(creg.source_url) +
        '" target="_blank" rel="noopener">고시 원문</a></dd>');
    }
    parts.push("</dl>");
    var noteText = (cap && cap.display_note) ? cap.display_note : it.note;
    if (noteText) parts.push('<p class="detail-note">' + esc(noteText) + "</p>");
    if (cap && s.max != null && s.max > cap.cap) {
      var dreg = capReg();
      parts.push('<p class="cap-note">' + capBadgeHtml() +
        ' <span class="cap-note-text">전국 최고 신고액 ' + money(s.max) +
        "은 고시 상한 " + money(cap.cap) + "을 초과한 신고값입니다. " +
        esc(capNoticeBody()) + "</span></p>");
    }

    if (it.variants && it.variants.length) {
      var vkind = own(VAR_KIND, it.id) || "제품·재료";
      parts.push('<details class="variants"><summary>' + esc(vkind) + '별 전국 중간값 ' +
        it.variants.length + "개 보기</summary><div class=\"table-wrap\"><table>" +
        '<thead><tr><th scope="col">구분</th><th scope="col">코드별 전국 중간값</th>' +
        '<th scope="col">코드별 평균</th><th scope="col">코드별 전국 신고 최저~최고</th></tr></thead><tbody>' +
        it.variants.map(function (v) {
          return '<tr><th scope="row">' + esc(v.name) + '</th><td class="num">' + money(v.median) +
            '</td><td class="num">' + money(v.avg) + '</td><td class="num range">' +
            (v.min != null ? money(v.min) + " ~ " + money(v.max) : "–") + "</td></tr>";
        }).join("") + "</tbody></table></div></details>");
    }

    var sibs = DATA.items.filter(function (x) {
      return x.category === it.category && x.id !== it.id;
    });
    if (sibs.length) {
      parts.push('<div class="related"><span class="related-label">같은 분류 다른 항목</span>' +
        '<div class="quick">' + sibs.map(function (x) {
          return '<button type="button" data-item="' + esc(x.id) + '">' + esc(x.name) + "</button>";
        }).join("") + "</div></div>");
    }
    parts.push("</div>");

    parts.push('<aside class="detail-guide">' +
      '<span class="kicker">이 항목 더 알아보기</span>' +
      '<a class="guide-card" href="' + guide.file + '">' +
        '<span class="g-title">' + esc(guide.title) + "</span>" +
        '<span class="g-desc">' + esc(guide.desc) + "</span>" +
        '<span class="g-more">가이드 읽기 →</span>' +
      "</a>" +
      '<a class="guide-alt" href="guides/insurance-claim.html"><span>실손보험 청구</span><b>서류와 기한 →</b></a>' +
      "</aside></div>");

    el.detail.innerHTML = parts.join("");
  }

  /* ── 신고 가격 기준선 비교 ────────────────────────────── */
  function gaugeHtml(o) {
    var loTxt = o.loLabel != null ? o.loLabel : money(o.lo);
    var hiTxt = o.hiLabel != null ? o.hiLabel : money(o.hi);
    var medTxt = o.medLabel != null ? o.medLabel : "전국 중간값";
    return '<div class="q-gauge" aria-hidden="true">' +
      '<div class="q-track">' +
        '<span class="q-zone" style="width:' + o.medPos.toFixed(1) + '%"></span>' +
        '<span class="q-zone q-zone--high" style="left:' + o.medPos.toFixed(1) + '%"></span>' +
        '<span class="q-med" style="left:' + o.medPos.toFixed(1) + '%"></span>' +
        (o.avgPos != null ? '<span class="q-avg" style="left:' + o.avgPos.toFixed(1) + '%"></span>' : "") +
        (o.dotPos != null ? '<span class="q-dot ' + o.tone + '" style="left:' + o.dotPos.toFixed(1) + '%"></span>' : "") +
      "</div>" +
      '<div class="q-scale"><span>전국 신고 최저 <b>' + loTxt + "</b></span>" +
        "<span>전국 신고 최고 <b>" + hiTxt + "</b></span></div>" +
      '<div class="q-legend"><span><i class="lg-med"></i>' + esc(medTxt) + " " + money(o.med) + "</span>" +
        (o.avg != null ? '<span><i class="lg-avg"></i>전국 평균 ' + money(o.avg) + "</span>" : "") +
      "</div>" +
      "</div>";
  }

  function renderQuote() {
    if (!el.quoteOut) return;
    var it = own(items, state.item);
    if (!it) return;
    if (el.quote) el.quote.disabled = false;

    if (isConverted(it)) {
      if (el.quote) { el.quote.value = ""; el.quote.disabled = true; }
      el.quoteOut.innerHTML =
        '<p class="q-lead">' + esc(it.name) + josaEunNeun(it.name) + " 2026년 7월 1일부터 <strong>관리급여</strong>로 전환되어 " +
        "비급여 가격 비교를 제공하지 않습니다. 1회 수가와 본인부담률, 인정 기준은 " +
        '<a href="items/' + esc(it.slug || it.id) + '.html">항목 페이지</a>에서 확인하세요.</p>';
      return;
    }
    if (isVariant(it)) { renderVariantQuote(it); return; }
    renderPlainQuote(it);
  }

  /* 다중 코드 항목 — 재료를 고르기 전에는 비교하지 않는다. */
  function renderVariantQuote(it) {
    var kind = own(VAR_KIND, it.id) || "제품·재료";
    var variants = it.variants || [];
    if (!variants.length) {
      el.quoteOut.innerHTML = '<p class="q-lead">이 항목은 코드별 값이 공개되지 않아 금액 비교를 제공하지 않습니다.</p>';
      if (el.quote) { el.quote.value = ""; el.quote.disabled = true; }
      return;
    }
    var cur = (state.variant != null && state.variant >= 0 && state.variant < variants.length)
      ? variants[state.variant] : null;
    if (!cur) {
      if (el.quote) { el.quote.value = ""; el.quote.disabled = true; }
      el.quoteOut.innerHTML =
        '<p class="q-lead">' + esc(it.name) + josaEunNeun(it.name) + " " + esc(kind) + "마다 중간값이 달라 하나의 대표값으로 비교하면 결과가 달라질 수 있습니다. " +
        esc(kind) + josaEul(kind) + " 고르면 그 " + esc(kind) + "의 전국 중간값과 비교합니다.</p>" +
        '<div class="q-presets">' + variants.map(function (v, i) {
          return '<button type="button" data-variant="' + i + '">' + esc(v.name) + " " + money(v.median) + "</button>";
        }).join("") + "</div>" +
        '<p class="q-caveat">이 사이트는 ' + esc(kind) + "별 시·도 통계를 표시하지 않아 전국 값과만 비교합니다.</p>";
      return;
    }
    if (el.quote) el.quote.disabled = false;

    var base = cur.median;
    var lo = cur.min != null ? cur.min : Math.round(base * 0.5);
    var hi = cur.max != null ? cur.max : Math.round(base * 1.8);
    if (hi <= lo) hi = lo + 1;
    var medPos = clamp(((base - lo) / (hi - lo)) * 100);
    var loLabel = cur.min != null ? money(cur.min) : "미공개";
    var hiLabel = cur.max != null ? money(cur.max) : "미공개";
    var head =
      '<p class="q-lead">' + esc(it.name) + " · " + esc(cur.name) + "의 전국 중간값은 <strong>" + money(base) +
      "</strong>입니다.</p>" +
      '<div class="q-presets">' + variants.map(function (v, i) {
        return '<button type="button" data-variant="' + i + '"' + (i === state.variant ? ' aria-pressed="true"' : "") +
          ">" + esc(v.name) + " " + money(v.median) + "</button>";
      }).join("") + "</div>";

    if (state.quote == null) {
      el.quoteOut.innerHTML = head +
        gaugeHtml({ lo: lo, hi: hi, loLabel: loLabel, hiLabel: hiLabel, med: base, medLabel: "전국 중간값", avg: null, medPos: medPos, avgPos: null, dotPos: null, tone: "mid" });
      return;
    }
    if (!quoteStarted) {
      quoteStarted = true;
      track("quote_compare_start");
    }
    clearTimeout(quoteTimer);
    quoteTimer = setTimeout(function () { track("quote_compare_result"); }, 600);

    var v = state.quote;
    var dMed = base ? ((v - base) / base) * 100 : null;
    var pct1 = function (d) {
      if (d == null || !isFinite(d)) return "–";
      var r = Math.round(d * 10) / 10;
      if (r === 0) return "0%";
      return (r > 0 ? "+" : "\u2212") + Math.abs(r).toFixed(1).replace(".0", "") + "%";
    };
    var absTxt = pct1(dMed == null ? null : Math.abs(dMed)).replace("+", "");
    var diffv = v - base;
    var rel = diffv === 0 ? "과 같습니다" : (diffv > 0 ? "보다 " + money(diffv) + "(" + absTxt + ") 높습니다" : "보다 " + money(-diffv) + "(" + absTxt + ") 낮습니다");
    var badge = "전국 중간값 " + pct1(dMed);

    var pos = ((v - lo) / (hi - lo)) * 100;
    el.quoteOut.innerHTML = head +
      '<div class="q-verdict-row">' +
        '<span class="q-badge mid">' + esc(badge) + "</span>" +
        '<p class="q-verdict mid">' + money(v) + "은 " + esc(cur.name) + "의 전국 중간값 " + money(base) + rel + ".</p>" +
      "</div>" +
      gaugeHtml({ lo: lo, hi: hi, loLabel: loLabel, hiLabel: hiLabel, med: base, medLabel: "전국 중간값", avg: null, medPos: medPos, avgPos: null, dotPos: clamp(pos), tone: "mid" }) +
      (pos < 0 || pos > 100 ? '<p class="q-out">입력한 금액이 ' + esc(cur.name) + "의 전국 신고 범위(" + loLabel + "~" + hiLabel + ") 밖에 있습니다.</p>" : "") +
      '<dl class="q-compare"><div><dt>' + esc(cur.name) + " 전국 중간값</dt><dd>" + money(base) +
        ' <span class="q-delta ' + deltaClass(dMed) + '">' + pct1(dMed) + "</span></dd></div></dl>" +
      '<p class="q-caveat">' + esc(kind) + "를 바꾸면 입력 금액과 결과가 초기화됩니다. 이 비교는 심평원 신고 통계와의 상대 위치 비교이며, 가격의 적정성·불법 여부를 판단하지 않습니다.</p>";
  }

  function renderPlainQuote(it) {
    var s = it.stats || {};
    var row = currentSidoRow(it);
    var hasRegion = !!(row && row.median != null);
    var med = hasRegion ? row.median : s.median;
    var medLabel = hasRegion ? state.sido + " 중간값" : "전국 중간값";
    var cap = capFor(it);
    var creg = capReg();
    var capLine = cap ? ('<p class="q-cap"><strong>고시 상한 ' + money(cap.cap) + "</strong> · " +
      esc(creg.notice_no) + " 별표 연번 " + cap.schedule_no + " ‘" + esc(cap.schedule_name) +
      "’ · " + '<a href="' + esc(creg.source_url) + '" target="_blank" rel="noopener">고시 원문</a></p>') : "";

    var lo = s.min != null ? s.min : Math.round(med * 0.5);
    var hi = s.max != null ? s.max : Math.round(med * 1.8);
    if (hi <= lo) hi = lo + 1;
    var loLabel = s.min != null ? money(s.min) : "미공개";
    var hiLabel = s.max != null ? money(s.max) : "미공개";
    var medPos = clamp(((med - lo) / (hi - lo)) * 100);
    var avgPos = s.avg != null ? clamp(((s.avg - lo) / (hi - lo)) * 100) : null;

    var rangeLine = "";
    if (hasRegion) {
      var rlo = row.min != null ? money(row.min) : "미공개";
      var rhi = row.max != null ? money(row.max) : "미공개";
      rangeLine = '<p class="q-range">' + esc(state.sido) + " 신고 최저 " + rlo + " ~ " + esc(state.sido) + " 신고 최고 " + rhi + " (심평원 시·도 통계)</p>";
    }

    if (state.quote == null) {
      var presets = [[med, medLabel], [s.avg, "전국 평균"], [s.max, "전국 최고가"]]
        .filter(function (p) { return p[0]; });
      el.quoteOut.innerHTML = capLine +
        '<p class="q-lead">' + esc(it.name) + "의 " + esc(medLabel) + "은 <strong>" + money(med) +
          "</strong>입니다. 안내받은 금액을 넣으면 전국 신고 최저 " + loLabel + "~전국 신고 최고 " + hiLabel +
          " 범위에서 어디쯤인지 " + esc(medLabel) + " 기준으로 표시해 드립니다.</p>" +
        '<div class="q-presets">' + presets.map(function (p) {
          return '<button type="button" data-quote="' + p[0] + '">' + esc(p[1]) + " " + money(p[0]) + "</button>";
        }).join("") + "</div>" +
        gaugeHtml({ lo: lo, hi: hi, loLabel: loLabel, hiLabel: hiLabel, med: med, medLabel: medLabel, avg: s.avg, medPos: medPos, avgPos: avgPos, dotPos: null, tone: "mid" }) +
        rangeLine;
      return;
    }
    if (!quoteStarted) {
      quoteStarted = true;
      track("quote_compare_start");
    }
    clearTimeout(quoteTimer);
    quoteTimer = setTimeout(function () { track("quote_compare_result"); }, 600);

    var v = state.quote;
    var dMed = med ? ((v - med) / med) * 100 : null;
    var dNat = s.median ? ((v - s.median) / s.median) * 100 : null;
    var dAvg = s.avg ? ((v - s.avg) / s.avg) * 100 : null;
    var diffv = v - med;
    var absRound = dMed == null ? 0 : Math.abs(Math.round(dMed));
    var rel = diffv === 0 ? "과 같습니다" : (diffv > 0 ? "보다 " + money(diffv) + "(" + absRound + "%) 높습니다" : "보다 " + money(-diffv) + "(" + absRound + "%) 낮습니다");
    var badge = medLabel + " " + pct(dMed);
    var sentence = money(v) + "은 " + esc(medLabel) + " " + money(med) + rel;
    if (hasRegion && dNat != null) sentence += " (전국 중간값 " + money(s.median) + " 대비 " + pct(dNat) + ")";
    sentence += ".";

    var pos = ((v - lo) / (hi - lo)) * 100;
    var clamped = clamp(pos);

    var rows = [];
    if (hasRegion) rows.push('<div><dt>' + esc(medLabel) + "</dt><dd>" + money(med) + cmp(dMed) + "</dd></div>");
    rows.push('<div><dt>전국 중간값</dt><dd>' + money(s.median) + cmp(dNat) + "</dd></div>");
    rows.push('<div><dt>전국 평균</dt><dd>' + money(s.avg) + cmp(dAvg) + "</dd></div>");
    if (cap) rows.push('<div><dt>고시 상한</dt><dd>' + money(cap.cap) + "</dd></div>");

    var capWarn = (cap && v > cap.cap) ? ('<div class="cap-warn q-cap-warn" role="note">' + capBadgeHtml() +
      '<p class="cap-warn-text">' + esc(creg.notice_text) + "</p></div>") : "";

    el.quoteOut.innerHTML = capLine +
      '<div class="q-verdict-row">' +
        '<span class="q-badge mid">' + esc(badge) + "</span>" +
        '<p class="q-verdict mid">' + sentence + "</p>" +
      "</div>" +
      capWarn +
      gaugeHtml({ lo: lo, hi: hi, loLabel: loLabel, hiLabel: hiLabel, med: med, medLabel: medLabel, avg: s.avg, medPos: medPos, avgPos: avgPos, dotPos: clamped, tone: "mid" }) +
      (pos < 0 || pos > 100 ? '<p class="q-out">입력한 금액이 전국 신고 범위(' + loLabel + "~" + hiLabel + ") 밖에 있습니다.</p>" : "") +
      '<dl class="q-compare">' + rows.join("") + "</dl>" +
      rangeLine +
      '<p class="q-caveat">이 비교는 심평원 신고 통계와의 상대 위치 비교이며, 가격의 적정성·불법 여부를 판단하지 않습니다.</p>';

    function cmp(d) {
      return d == null ? "" : ' <span class="q-delta ' + deltaClass(d) + '">' + pct(d) + "</span>";
    }
  }

  /* ── 시작 ─────────────────────────────────────────────── */
  // 통합 검색에서 지역 결과를 눌렀을 때(홈 안이면 페이지를 다시 열지 않고 바로 적용)
  window.NP = window.NP || {};
  window.NP.applyRegion = function (sido) {
    if (typeof sido !== "string" || sidos.indexOf(sido) < 0) return false;
    state.sido = sido;
    state.handoff = true;
    if (el.sido) el.sido.value = sido;
    render();
    var sec = document.getElementById("compare");
    if (sec && sec.scrollIntoView) sec.scrollIntoView({ block: "start" });
    return true;
  };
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
