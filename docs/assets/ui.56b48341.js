/* 진료비 지도 — 4번 시안(검색·비교 앱형) 공통 동작
   검색(항목명·동의어 → 41개 항목, 클라이언트 전용) · 카테고리 칩 필터 ·
   항목 페이지 섹션 탭 표시 · 가이드 표 좌우 넘김 안내.
   입력한 검색어는 어디로도 보내지 않으며 URL 에도 쓰지 않는다(GA4 이벤트 없음). */
(function () {
  "use strict";

  var INDEX = [["도수치료 (1회)", "dose-therapy", "재활·물리치료", "도수치료 (1회) 이학요법료/도수치료 재활·물리치료 도수 도수치료 물리치료 재활 운동치료"], ["체외충격파치료 (1회)", "shockwave-therapy", "재활·물리치료", "체외충격파치료 (1회) 처치 및 수술료(근골)/체외충격파치료[근골격계질환] 재활·물리치료 체외충격파 충격파 도자기 재활"], ["증식치료 (척추부위)", "prolotherapy-spine", "재활·물리치료", "증식치료 (척추부위) 이학요법료/증식치료/척추부위 재활·물리치료 증식치료 프롤로 프롤로테라피 척추 주사"], ["MRI (뇌)", "mri-brain", "영상검사", "MRI (뇌) 자기공명영상진단료(MRI-기본검사)/뇌/일반 영상검사 MRI 뇌 머리 뇌MRI 자기공명 영상검사"], ["MRI (허리·요천추)", "mri-lumbar", "영상검사", "MRI (허리·요천추) 자기공명영상진단료(MRI-기본검사)/척추-요천추/일반 영상검사 MRI 허리 요천추 허리디스크 디스크 척추 자기공명 영상검사"], ["MRI (목·경추)", "mri-neck", "영상검사", "MRI (목·경추) 자기공명영상진단료(MRI-기본검사)/척추-경추/일반 영상검사 MRI 목 경추 목디스크 거북목 자기공명 영상검사"], ["복부 초음파 (상복부)", "ultrasound-abdomen", "영상검사", "복부 초음파 (상복부) 초음파검사료(진단초음파)/복부-복부 초음파/간·담낭·담도·비장·췌장-일반 영상검사 초음파 복부 상복부 배 간 담낭 담도 췌장 초음파검사"], ["갑상선 초음파", "ultrasound-thyroid", "영상검사", "갑상선 초음파 초음파검사료(진단초음파)/두경부-경부 초음파/갑상선·부갑상선 영상검사 초음파 갑상선 목초음파 경부 초음파검사"], ["유방 초음파 (일반)", "ultrasound-breast", "영상검사", "유방 초음파 (일반) 초음파검사료(진단초음파)/흉부-유방·액와부 초음파 /일반 영상검사 초음파 유방 가슴 액와부 일반 초음파검사"], ["수면 위내시경 (진정관리료)", "endoscopy-sedation", "내시경·검사", "수면 위내시경 (진정관리료) 내시경, 천자 및 생검료 /진정내시경환자관리료 /Ⅲ 내시경·검사 수면내시경 내시경 위내시경 진정 진정관리료 수면 진정내시경"], ["임플란트 (1치아)", "dental-implant", "치과", "임플란트 (1치아) 치과의 보철료/치과임플란트(1치당) 치과 임플란트 치아 치과 뼈이식 보철"], ["크라운 (지르코니아)", "dental-crown", "치과", "크라운 (지르코니아) 치과의 보철료/크라운/Zirconia 치과 크라운 지르코니아 치과 보철 치아"], ["상급병실료 차액 (1인실·1일)", "hospital-room-1p", "입원·병실", "상급병실료 차액 (1인실·1일) 상급병실료/1인실 입원·병실 1인실 병실 상급병실 상급병실료 입원 차액"], ["상급병실료 차액 (2인실·1일)", "hospital-room-2p", "입원·병실", "상급병실료 차액 (2인실·1일) 상급병실료/2인실 입원·병실 2인실 병실 상급병실 상급병실료 입원 차액"], ["대상포진 예방접종 (1회)", "shingles-vaccine", "예방접종", "대상포진 예방접종 (1회) 예방접종료/대상포진 예방접종 대상포진 예방접종 백신 싱그릭스 조스타박스 스카이조스터"], ["독감(인플루엔자) 예방접종 (1회)", "flu-vaccine", "예방접종", "독감(인플루엔자) 예방접종 (1회) 예방접종료/인플루엔자(독감) 예방접종 독감 인플루엔자 예방접종 백신 독감주사"], ["진단서 (일반)", "medical-certificate", "제증명", "진단서 (일반) 제증명수수료/진단서/일반 제증명 진단서 제증명 증명서 서류"], ["영문 진단서", "english-medical-certificate", "제증명", "영문 진단서 제증명수수료/영문진단서/일반 제증명 영문진단서 영문 진단서 제증명 서류"], ["추나요법 (복잡추나)", "chuna-complex", "한방", "추나요법 (복잡추나) 한방 시술 및 처치료/추나요법/복잡추나 한방 추나 추나요법 복잡추나 한의원 한방"], ["라식 (시력교정술)", "lasik", "안과", "라식 (시력교정술) 시력교정술료/레이저각막절삭성형술(라식) 안과 라식 시력교정 시력교정술 안과 눈"], ["라섹 (시력교정술)", "lasek", "안과", "라섹 (시력교정술) 시력교정술료/레이저각막상피절삭성형술(라섹) 안과 라섹 시력교정 시력교정술 안과 눈"], ["추나요법 (단순추나)", "chuna-simple", "한방", "추나요법 (단순추나) 한방 시술 및 처치료/추나요법/단순추나 한방 추나 추나요법 단순추나 한의원 한방"], ["추나요법 (특수추나·탈구)", "chuna-special", "한방", "추나요법 (특수추나·탈구) 한방 시술 및 처치료/추나요법/특수(탈구)추나 한방 추나 추나요법 특수추나 탈구 한의원 한방"], ["약침술 (경혈)", "pharmacopuncture", "한방", "약침술 (경혈) 한방 시술 및 처치료/약침술/경혈 한방 약침 약침술 경혈 한의원 한방"], ["상급병실료 차액 (3인실·1일)", "hospital-room-3p", "입원·병실", "상급병실료 차액 (3인실·1일) 상급병실료/3인실 입원·병실 3인실 병실 상급병실 상급병실료 입원 차액"], ["HPV 백신 (가다실9·1회)", "hpv-vaccine", "예방접종", "HPV 백신 (가다실9·1회) 예방접종료/사람유두종바이러스 감염증(HPV 백신)/가다실9프리필드시린지 예방접종 HPV 가다실 가다실9 자궁경부암 예방접종 백신"], ["폐렴구균 예방접종 (1회)", "pneumococcal-vaccine", "예방접종", "폐렴구균 예방접종 (1회) 예방접종료/폐렴구균 예방접종 폐렴 폐렴구균 예방접종 백신 프리베나"], ["모발이식 (500~1,000모)", "hair-transplant", "수술·시술", "모발이식 (500~1,000모) 모발이식술료/모발이식술/500모~1,000모 미만 수술·시술 모발이식 탈모 머리 모발 M자 수술"], ["드림렌즈 (각막교정렌즈)", "dreamlens", "안과", "드림렌즈 (각막교정렌즈) 보장구/굴절교정렌즈 안과 드림렌즈 렌즈 각막교정 각막교정렌즈 안과 소아 근시"], ["A형간염 예방접종 (1회)", "hepatitis-a-vaccine", "예방접종", "A형간염 예방접종 (1회) 예방접종료/A형간염 예방접종 A형간염 간염 예방접종 백신"], ["수두 예방접종 (1회)", "chickenpox-vaccine", "예방접종", "수두 예방접종 (1회) 예방접종료/수두 예방접종 수두 예방접종 백신"], ["증식치료 (사지관절)", "prolotherapy-limb", "재활·물리치료", "증식치료 (사지관절) 이학요법료/증식치료/사지관절부위 재활·물리치료 증식치료 프롤로 프롤로테라피 사지관절 어깨 무릎 팔꿈치"], ["MRI (어깨·견관절)", "mri-shoulder", "영상검사", "MRI (어깨·견관절) 자기공명영상진단료(MRI-기본검사)/근골격계-견관절/일반 영상검사 MRI 어깨 견관절 회전근개 오십견 자기공명 영상검사"], ["MRI (무릎·슬관절)", "mri-knee", "영상검사", "MRI (무릎·슬관절) 자기공명영상진단료(MRI-기본검사)/근골격계-슬관절/일반 영상검사 MRI 무릎 슬관절 십자인대 반월상연골 자기공명 영상검사"], ["MRA (뇌혈관)", "mra-brain", "영상검사", "MRA (뇌혈관) 영상진단 및 방사선 치료료/뇌혈관 정량적 자기공명혈관조영술 [동 행위를 위해 실시한 MRA 포함] 영상검사 MRA 뇌혈관 뇌MRA 혈관 자기공명 영상검사"], ["유방 정밀초음파", "ultrasound-breast-detail", "영상검사", "유방 정밀초음파 초음파검사료(진단초음파)/흉부-유방·액와부 초음파 /정밀 영상검사 초음파 유방 정밀 정밀초음파 가슴 초음파검사"], ["상해진단서 (3주 이상)", "injury-certificate", "제증명", "상해진단서 (3주 이상) 제증명수수료/상해진단서/3주 이상 제증명 상해진단서 상해 진단서 제증명 교통사고 서류"], ["채용신체검사서 (일반)", "employment-checkup-certificate", "제증명", "채용신체검사서 (일반) 제증명수수료/채용신체 검사서/일반 제증명 채용신체검사서 채용 신체검사 검사서 제증명 취업 서류"], ["레진 충전 (충치 1면)", "resin-filling", "치과", "레진 충전 (충치 1면) 치과 처치· 수술료/광중합형 복합레진 충전/우식-1면 치과 레진 충전 충치 치과 떼움"], ["인레이 (재료별)", "dental-inlay", "치과", "인레이 (재료별) 치과 처치· 수술료/인레이(Inlay) 및 온레이(Onlay) 간접충전(금 등을 사용한 충전치료)-인레이 치과 인레이 온레이 치과 충치 간접충전"], ["조절성 인공수정체 (다초점·난시교정 등)", "cataract-multifocal", "안과", "조절성 인공수정체 (다초점·난시교정 등) 치료재료/조절성 인공수정체 안과 백내장 인공수정체 다초점 난시 난시교정 렌즈 안과 조절성 인공수정체"]];

  function norm(s) {
    return String(s == null ? "" : s).toLowerCase().replace(/\s+/g, "");
  }
  var own = Object.prototype.hasOwnProperty;

  /* ── 통합 검색 ─────────────────────────────────────────── */
  var q = document.getElementById("site-q");
  var dd = document.getElementById("site-q-list");
  var clr = document.getElementById("site-q-clear");
  if (q && dd) {
    var base = q.getAttribute("data-base") || "";
    var prep = INDEX.map(function (it) {
      return { name: it[0], slug: it[1], cat: it[2], key: norm(it[3]), nkey: norm(it[0]) };
    });
    var rows = [];
    var active = -1;

    function find(term) {
      var t = norm(term);
      if (!t) return [];
      var out = [];
      for (var i = 0; i < prep.length; i++) {
        var r = prep[i];
        if (r.nkey.indexOf(t) === 0) out.push([0, r]);
        else if (r.nkey.indexOf(t) >= 0) out.push([1, r]);
        else if (r.key.indexOf(t) >= 0) out.push([2, r]);
      }
      out.sort(function (a, b) { return a[0] - b[0]; });
      return out.slice(0, 8).map(function (x) { return x[1]; });
    }
    function close() {
      dd.hidden = true;
      dd.textContent = "";
      q.setAttribute("aria-expanded", "false");
      q.removeAttribute("aria-activedescendant");
      rows = [];
      active = -1;
    }
    function go(slug) {
      close();
      location.href = base + "items/" + slug + ".html";
    }
    function setActive(i) {
      active = i;
      var opts = dd.querySelectorAll(".ah-opt");
      for (var j = 0; j < opts.length; j++) opts[j].classList.toggle("is-act", j === i);
      if (opts[i]) q.setAttribute("aria-activedescendant", opts[i].id);
    }
    function render(list) {
      dd.textContent = "";
      rows = list;
      active = -1;
      if (!list.length) {
        var p = document.createElement("p");
        p.className = "ah-empty";
        p.textContent = "검색 결과가 없습니다. 병원명은 항목 페이지의 ‘병원별 신고 가격’에서 찾을 수 있어요.";
        dd.appendChild(p);
      } else {
        list.forEach(function (r, i) {
          var a = document.createElement("a");
          a.className = "ah-opt";
          a.id = "site-q-opt-" + i;
          a.href = base + "items/" + r.slug + ".html";
          a.setAttribute("role", "option");
          var sp = document.createElement("span");
          sp.textContent = r.name;
          a.appendChild(sp);
          var sm = document.createElement("small");
          sm.textContent = r.cat;
          a.appendChild(sm);
          a.addEventListener("mousemove", function () { setActive(i); });
          dd.appendChild(a);
        });
      }
      dd.hidden = false;
      q.setAttribute("aria-expanded", "true");
    }
    q.addEventListener("input", function () {
      if (clr) clr.hidden = !q.value;
      if (!q.value.trim()) { close(); return; }
      render(find(q.value));
    });
    q.addEventListener("keydown", function (e) {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        if (!rows.length && q.value.trim()) { render(find(q.value)); return; }
        if (rows.length) setActive((active + 1) % rows.length);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        if (rows.length) setActive((active - 1 + rows.length) % rows.length);
      } else if (e.key === "Enter") {
        e.preventDefault();
        var pick = active >= 0 ? rows[active] : rows[0];
        if (pick) go(pick.slug);
      } else if (e.key === "Escape") {
        close();
      }
    });
    if (clr) clr.addEventListener("click", function () {
      q.value = "";
      clr.hidden = true;
      close();
      q.focus();
    });
    q.addEventListener("focus", function () { if (q.value.trim()) render(find(q.value)); });
    document.addEventListener("click", function (e) {
      if (!e.target || !e.target.closest || !e.target.closest(".ah-search")) close();
    });
  }

  /* ── 카테고리 칩 ───────────────────────────────────────── */
  var chips = document.querySelectorAll(".cat-chip");
  var isHome = !!document.getElementById("item-pages");
  function filterCat(cat) {
    if (!isHome) return;
    for (var i = 0; i < chips.length; i++) {
      chips[i].classList.toggle("is-on", (chips[i].getAttribute("data-cat") || "") === cat);
    }
    var groups = document.querySelectorAll("#item-pages .item-group");
    for (var g = 0; g < groups.length; g++) {
      var h = groups[g].querySelector("h3");
      var gname = h && h.firstChild ? h.firstChild.textContent.trim() : "";
      groups[g].hidden = !!cat && gname !== cat;
    }
    var tbodies = document.querySelectorAll("#all-items tbody");
    for (var t = 0; t < tbodies.length; t++) {
      var th = tbodies[t].querySelector("tr.grp th");
      var tname = th ? th.textContent.trim() : "";
      tbodies[t].hidden = !!cat && tname !== cat;
    }
  }
  if (isHome) {
    var known = {};
    for (var c = 0; c < chips.length; c++) known[chips[c].getAttribute("data-cat") || ""] = true;
    var cat0 = new URLSearchParams(location.search).get("cat") || "";
    if (!own.call(known, cat0)) cat0 = "";
    filterCat(cat0);
    if (cat0 && location.hash === "#item-pages") {
      setTimeout(function () {
        var sec0 = document.getElementById("item-pages");
        if (sec0) sec0.scrollIntoView({ block: "start" });
      }, 60);
    }
    for (var k = 0; k < chips.length; k++) {
      chips[k].addEventListener("click", function (e) {
        e.preventDefault();
        var c2 = this.getAttribute("data-cat") || "";
        filterCat(c2);
        if (c2) {
          var sec = document.getElementById("item-pages");
          if (sec) sec.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      });
    }
  }

  /* ── 항목 페이지 섹션 탭 ───────────────────────────────── */
  var tabs = document.querySelectorAll(".ah-tab");
  if (tabs.length) {
    var targets = [];
    var lockUntil = 0;
    for (var ti = 0; ti < tabs.length; ti++) {
      var id = (tabs[ti].getAttribute("href") || "").replace(/^#/, "");
      var el = id && document.getElementById(id);
      if (el) targets.push({ tab: tabs[ti], el: el });
      tabs[ti].addEventListener("click", function () {
        for (var x = 0; x < tabs.length; x++) tabs[x].classList.remove("is-on");
        this.classList.add("is-on");
        /* 부드러운 스크롤이 끝날 때까지 스크롤 추적이 탭 표시를 되돌리지 않게 잠근다. */
        lockUntil = Date.now() + 1600;
      });
    }
    var spy = function () {
      if (!targets.length || Date.now() < lockUntil) return;
      var bar = document.querySelector(".ah-tabs-bar");
      var line = (bar ? bar.getBoundingClientRect().height : 0) + 40;
      var cur = targets[0];
      for (var i = 0; i < targets.length; i++) {
        if (targets[i].el.getBoundingClientRect().top <= line) cur = targets[i];
      }
      for (var j = 0; j < targets.length; j++) targets[j].tab.classList.toggle("is-on", targets[j] === cur);
    };
    var ticking = false;
    window.addEventListener("scroll", function () {
      if (ticking) return;
      ticking = true;
      requestAnimationFrame(function () { ticking = false; spy(); });
    }, { passive: true });
  }

  /* ── 가이드 표 좌우 넘김 안내 ──────────────────────────── */
  function markTables() {
    var wraps = document.querySelectorAll(".prose .table-wrap, .ic-doc .table-wrap");
    for (var i = 0; i < wraps.length; i++) {
      var w = wraps[i];
      var t = w.querySelector("table");
      if (!t) continue;
      var over = t.scrollWidth > w.clientWidth + 2;
      w.classList.toggle("is-scroll", over);
      var next = w.nextElementSibling;
      var hasHint = !!(next && next.classList && next.classList.contains("tscroll-hint"));
      if (over && !hasHint) {
        var p = document.createElement("p");
        p.className = "tscroll-hint";
        p.textContent = "↔ 표가 화면보다 넓어 좌우로 넘겨 볼 수 있습니다.";
        w.parentNode.insertBefore(p, w.nextSibling);
      } else if (!over && hasHint) {
        next.parentNode.removeChild(next);
      }
    }
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", markTables);
  else markTables();
  window.addEventListener("load", function () { setTimeout(markTables, 60); });
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(function () { markTables(); });
  }
  var rt = null;
  window.addEventListener("resize", function () {
    clearTimeout(rt);
    rt = setTimeout(markTables, 150);
  });
})();
