/* 진료비 지도 — 4번 시안(검색·비교 앱형) 공통 동작
   통합 검색(항목·지역·의료기관·항목+지역) · 카테고리 칩 · 섹션 탭 · 가이드 표 안내.
   · 항목(41)·지역(16) 색인은 내장, 병원 색인은 검색창 포커스·입력 시 1회 지연 로드.
   · 검색어·병원명은 서버·URL·GA4 로 보내지 않는다(조건 연결은 sessionStorage 1회 전달).
   · GA4 는 np_search_use · np_search_click · np_search_empty · np_guide_click 4종, 파라미터는 enum 만.
   · np_search_click 은 페이지 이동으로 유실되지 않게 sessionStorage handoff 의 enum(result_type)만
     넘겨 목적 페이지 로드 뒤 1회 전송한다(검색어·병원명은 GA4 로 보내지 않는다). */
(function () {
  "use strict";

  var INDEX = [["도수치료 (1회)", "dose-therapy", "재활·물리치료", "도수치료 (1회) 이학요법료/도수치료 재활·물리치료 도수 도수치료 물리치료 재활 운동치료 도수치료1회 physical therapy physiotherapy manual therapy"], ["체외충격파치료 (1회)", "shockwave-therapy", "재활·물리치료", "체외충격파치료 (1회) 처치 및 수술료(근골)/체외충격파치료[근골격계질환] 재활·물리치료 체외충격파 충격파 집중형 방사형 재활 체외충격파치료 shockwave eswt"], ["증식치료 (척추부위)", "prolotherapy-spine", "재활·물리치료", "증식치료 (척추부위) 이학요법료/증식치료/척추부위 재활·물리치료 증식치료 프롤로 프롤로테라피 척추 주사 증식치료술 prolotherapy"], ["MRI (뇌)", "mri-brain", "영상검사", "MRI (뇌) 자기공명영상진단료(MRI-기본검사)/뇌/일반 영상검사 MRI 뇌 머리 뇌MRI 자기공명 영상검사 엠알아이 뇌자기공명 brain brainmri 뇌mri"], ["MRI (허리·요천추)", "mri-lumbar", "영상검사", "MRI (허리·요천추) 자기공명영상진단료(MRI-기본검사)/척추-요천추/일반 영상검사 MRI 허리 요천추 요추 허리디스크 디스크 척추 자기공명 영상검사 엠알아이 허리mri 요추mri 허리mri검사 lumbar spine mri"], ["MRI (목·경추)", "mri-neck", "영상검사", "MRI (목·경추) 자기공명영상진단료(MRI-기본검사)/척추-경추/일반 영상검사 MRI 목 경추 목디스크 거북목 자기공명 영상검사 엠알아이 목mri 경추mri neck cervical spine mri"], ["복부 초음파 (상복부)", "ultrasound-abdomen", "영상검사", "복부 초음파 (상복부) 초음파검사료(진단초음파)/복부-복부 초음파/간·담낭·담도·비장·췌장-일반 영상검사 초음파 복부 상복부 배 간 담낭 담도 췌장 초음파검사 복부초음파 abdomen abdominal ultrasound usg sonography"], ["갑상선 초음파", "ultrasound-thyroid", "영상검사", "갑상선 초음파 초음파검사료(진단초음파)/두경부-경부 초음파/갑상선·부갑상선 영상검사 초음파 갑상선 목초음파 경부 초음파검사 갑상선초음파 thyroid ultrasound"], ["유방 초음파 (일반)", "ultrasound-breast", "영상검사", "유방 초음파 (일반) 초음파검사료(진단초음파)/흉부-유방·액와부 초음파 /일반 영상검사 초음파 유방 가슴 액와부 일반 초음파검사 유방초음파 breast ultrasound"], ["수면 위내시경 (진정관리료)", "endoscopy-sedation", "내시경·검사", "수면 위내시경 (진정관리료) 내시경, 천자 및 생검료 /진정내시경환자관리료 /Ⅲ 내시경·검사 수면내시경 내시경 위내시경 진정 진정관리료 수면 진정내시경 수면위내시경 위내시경검사 endoscopy gastroscopy sedation"], ["임플란트 (1치아)", "dental-implant", "치과", "임플란트 (1치아) 치과의 보철료/치과임플란트(1치당) 치과 임플란트 치아 치과 뼈이식 보철 임플란트보철 dental implant 임플란트1치아"], ["크라운 (지르코니아)", "dental-crown", "치과", "크라운 (지르코니아) 치과의 보철료/크라운/Zirconia 치과 크라운 지르코니아 치과 보철 치아 지르코니아크라운 zirconia dental crown 크라운보철"], ["상급병실료 차액 (1인실·1일)", "hospital-room-1p", "입원·병실", "상급병실료 차액 (1인실·1일) 상급병실료/1인실 입원·병실 1인실 병실 상급병실 상급병실료 입원 차액 1인실병실 hospital room"], ["상급병실료 차액 (2인실·1일)", "hospital-room-2p", "입원·병실", "상급병실료 차액 (2인실·1일) 상급병실료/2인실 입원·병실 2인실 병실 상급병실 상급병실료 입원 차액 2인실병실 hospital room"], ["대상포진 예방접종 (1회)", "shingles-vaccine", "예방접종", "대상포진 예방접종 (1회) 예방접종료/대상포진 예방접종 대상포진 예방접종 백신 싱그릭스 조스타박스 스카이조스터 대상포진백신 shingles vaccine"], ["독감(인플루엔자) 예방접종 (1회)", "flu-vaccine", "예방접종", "독감(인플루엔자) 예방접종 (1회) 예방접종료/인플루엔자(독감) 예방접종 독감 인플루엔자 예방접종 백신 독감주사 독감백신 flu influenza vaccine"], ["진단서 (일반)", "medical-certificate", "제증명", "진단서 (일반) 제증명수수료/진단서/일반 제증명 진단서 제증명 증명서 서류 진단서발급 medical certificate"], ["영문 진단서", "english-medical-certificate", "제증명", "영문 진단서 제증명수수료/영문진단서/일반 제증명 영문진단서 영문 진단서 제증명 서류 english medical certificate"], ["추나요법 (복잡추나)", "chuna-complex", "한방", "추나요법 (복잡추나) 한방 시술 및 처치료/추나요법/복잡추나 한방 추나 추나요법 복잡추나 한의원 한방 복잡추나 chuna"], ["라식 (시력교정술)", "lasik", "안과", "라식 (시력교정술) 시력교정술료/레이저각막절삭성형술(라식) 안과 라식 시력교정 시력교정술 안과 눈 라식수술 레이저시력교정 lasik"], ["라섹 (시력교정술)", "lasek", "안과", "라섹 (시력교정술) 시력교정술료/레이저각막상피절삭성형술(라섹) 안과 라섹 시력교정 시력교정술 안과 눈 라섹수술 lasek"], ["추나요법 (단순추나)", "chuna-simple", "한방", "추나요법 (단순추나) 한방 시술 및 처치료/추나요법/단순추나 한방 추나 추나요법 단순추나 한의원 한방 chuna"], ["추나요법 (특수추나·탈구)", "chuna-special", "한방", "추나요법 (특수추나·탈구) 한방 시술 및 처치료/추나요법/특수(탈구)추나 한방 추나 추나요법 특수추나 탈구 한의원 한방 chuna"], ["약침술 (경혈)", "pharmacopuncture", "한방", "약침술 (경혈) 한방 시술 및 처치료/약침술/경혈 한방 약침 약침술 경혈 한의원 한방 약침술 pharmacopuncture"], ["상급병실료 차액 (3인실·1일)", "hospital-room-3p", "입원·병실", "상급병실료 차액 (3인실·1일) 상급병실료/3인실 입원·병실 3인실 병실 상급병실 상급병실료 입원 차액 3인실병실 hospital room"], ["HPV 백신 (가다실9·1회)", "hpv-vaccine", "예방접종", "HPV 백신 (가다실9·1회) 예방접종료/사람유두종바이러스 감염증(HPV 백신)/가다실9프리필드시린지 예방접종 HPV 가다실 가다실9 자궁경부암 예방접종 백신 에이치피브이 hpv백신 가다실9가 gardasil"], ["폐렴구균 예방접종 (1회)", "pneumococcal-vaccine", "예방접종", "폐렴구균 예방접종 (1회) 예방접종료/폐렴구균 예방접종 폐렴 폐렴구균 예방접종 백신 프리베나 폐렴구균백신 pneumococcal vaccine"], ["모발이식 (500~1,000모)", "hair-transplant", "수술·시술", "모발이식 (500~1,000모) 모발이식술료/모발이식술/500모~1,000모 미만 수술·시술 모발이식 탈모 머리 모발 M자 수술 모발이식수술 hair transplant"], ["드림렌즈 (각막교정렌즈)", "dreamlens", "안과", "드림렌즈 (각막교정렌즈) 보장구/굴절교정렌즈 안과 드림렌즈 렌즈 각막교정 각막교정렌즈 안과 소아 근시 dreamlens dream lens"], ["A형간염 예방접종 (1회)", "hepatitis-a-vaccine", "예방접종", "A형간염 예방접종 (1회) 예방접종료/A형간염 예방접종 A형간염 간염 예방접종 백신 a형간염백신 hepatitis a vaccine"], ["수두 예방접종 (1회)", "chickenpox-vaccine", "예방접종", "수두 예방접종 (1회) 예방접종료/수두 예방접종 수두 예방접종 백신 수두백신 chickenpox varicella vaccine"], ["증식치료 (사지관절)", "prolotherapy-limb", "재활·물리치료", "증식치료 (사지관절) 이학요법료/증식치료/사지관절부위 재활·물리치료 증식치료 프롤로 프롤로테라피 사지관절 어깨 무릎 팔꿈치 prolotherapy"], ["MRI (어깨·견관절)", "mri-shoulder", "영상검사", "MRI (어깨·견관절) 자기공명영상진단료(MRI-기본검사)/근골격계-견관절/일반 영상검사 MRI 어깨 견관절 회전근개 오십견 자기공명 영상검사 엠알아이 어깨mri shoulder mri"], ["MRI (무릎·슬관절)", "mri-knee", "영상검사", "MRI (무릎·슬관절) 자기공명영상진단료(MRI-기본검사)/근골격계-슬관절/일반 영상검사 MRI 무릎 슬관절 십자인대 반월상연골 자기공명 영상검사 엠알아이 무릎mri knee mri"], ["MRA (뇌혈관)", "mra-brain", "영상검사", "MRA (뇌혈관) 영상진단 및 방사선 치료료/뇌혈관 정량적 자기공명혈관조영술 [동 행위를 위해 실시한 MRA 포함] 영상검사 MRA 뇌혈관 뇌MRA 혈관 자기공명 영상검사 엠알에이 뇌mra 뇌혈관mra brain mra"], ["유방 정밀초음파", "ultrasound-breast-detail", "영상검사", "유방 정밀초음파 초음파검사료(진단초음파)/흉부-유방·액와부 초음파 /정밀 영상검사 초음파 유방 정밀 정밀초음파 가슴 초음파검사 유방정밀초음파 breast ultrasound detail"], ["상해진단서 (3주 이상)", "injury-certificate", "제증명", "상해진단서 (3주 이상) 제증명수수료/상해진단서/3주 이상 제증명 상해진단서 상해 진단서 제증명 교통사고 서류 상해진단서발급 injury certificate"], ["채용신체검사서 (일반)", "employment-checkup-certificate", "제증명", "채용신체검사서 (일반) 제증명수수료/채용신체 검사서/일반 제증명 채용신체검사서 채용 신체검사 검사서 제증명 취업 서류 채용신체검사 employment checkup certificate"], ["레진 충전 (충치 1면)", "resin-filling", "치과", "레진 충전 (충치 1면) 치과 처치· 수술료/광중합형 복합레진 충전/우식-1면 치과 레진 충전 충치 치과 떼움 레진충전 resin filling"], ["인레이 (재료별)", "dental-inlay", "치과", "인레이 (재료별) 치과 처치· 수술료/인레이(Inlay) 및 온레이(Onlay) 간접충전(금 등을 사용한 충전치료)-인레이 치과 인레이 온레이 치과 충치 간접충전 인레이온레이 inlay onlay"], ["조절성 인공수정체 (다초점·난시교정 등)", "cataract-multifocal", "안과", "조절성 인공수정체 (다초점·난시교정 등) 치료재료/조절성 인공수정체 안과 백내장 인공수정체 다초점 난시 난시교정 렌즈 안과 조절성 인공수정체 백내장수술 수술 인공수정체렌즈 cataract iol multifocal"]];
  var REGIONS = [["서울", ["서울", "서울시", "서울특별시"]], ["부산", ["부산", "부산시", "부산광역시"]], ["대구", ["대구", "대구시", "대구광역시"]], ["인천", ["인천", "인천시", "인천광역시"]], ["대전", ["대전", "대전시", "대전광역시"]], ["울산", ["울산", "울산시", "울산광역시"]], ["세종", ["세종", "세종시", "세종특별자치시"]], ["경기", ["경기", "경기도"]], ["강원", ["강원", "강원도", "강원특별자치도"]], ["충북", ["충북", "충청북도"]], ["충남", ["충남", "충청남도"]], ["전북", ["전북", "전라북도", "전북특별자치도"]], ["전남광주", ["전남광주", "광주", "광주시", "전남", "전라남도", "전남광주시", "전남광주통합특별시", "광주특별시", "전남광주특별시"]], ["경북", ["경북", "경상북도"]], ["경남", ["경남", "경상남도"]], ["제주", ["제주", "제주도", "제주특별자치도"]]];
  var VERIFY_URL = "https://www.hira.or.kr/npay/index.do?pgmid=HIRAA030009000000";

  function norm(s) {
    return String(s == null ? "" : s).toLowerCase().replace(/\s+/g, "");
  }
  var own = Object.prototype.hasOwnProperty;
  function has(obj, key) { return obj != null && own.call(obj, key); }

  /* ── 통합 검색 ─────────────────────────────────────────── */
  var q = document.getElementById("site-q");
  var dd = document.getElementById("site-q-list");
  var clr = document.getElementById("site-q-clear");
  if (q && dd) {
    var base = q.getAttribute("data-base") || "";
    var hospUrl = q.getAttribute("data-hosp-index") || "";
    var HANDOFF_KEY = "np_search_handoff";
    var HANDOFF_TTL = 120000;

    var prep = INDEX.map(function (it) {
      return { name: it[0], slug: it[1], cat: it[2], key: norm(it[3]), nkey: norm(it[0]) };
    });
    var prepBySlug = Object.create(null);
    prep.forEach(function (p) { prepBySlug[p.slug] = p; });
    var REG = REGIONS.map(function (r) {
      return { name: r[0], aliases: r[1].map(norm) };
    });

    var hosp = null;          // 지연 로드한 병원 색인 { sido, sggu, cl, items, hosp, _k }
    var hospLoading = null;
    var hospFailed = false;
    var rows = [];
    var active = -1;
    var openHosp = null;      // 병원 결과를 눌러 항목 목록을 펼친 상태
    var lastTracked = "";     // 마지막으로 GA 에 보낸 검색어(메모리에만 둔다)
    var trackTimer = null;

    function trackEvt(name, params) {
      if (typeof window.gtag === "function") window.gtag("event", name, params || {});
    }
    function storeHandoff(payload) {
      try {
        payload.v = 1;
        payload.t = new Date().getTime();
        sessionStorage.setItem(HANDOFF_KEY, JSON.stringify(payload));
      } catch (e) {}
    }

    /* ── 병원 색인 — 포커스·입력 시 1회 지연 로드 ─────────── */
    function loadHosp() {
      if (hosp || hospLoading) return hospLoading;
      hospFailed = false;
      if (typeof window.fetch !== "function" || !hospUrl) {
        hospFailed = true;
        return null;
      }
      hospLoading = fetch(hospUrl, { credentials: "omit" })
        .then(function (res) {
          if (!res.ok) throw new Error("HTTP " + res.status);
          return res.json();
        })
        .then(function (d) {
          if (!d || !d.hosp || !d.sido || !d.sggu || !d.cl || !d.items || !d.hosp.length) throw new Error("index");
          var k = [];
          for (var i = 0; i < d.hosp.length; i++) {
            var nk = norm(d.hosp[i][0]);
            k.push({ nk: nk, sk: nk.replace(/대학교/g, "대").replace(/의과대학/g, "").replace(/학교법인/g, "").replace(/재단법인/g, "") });
          }
          d._k = k;
          hosp = d;
          hospLoading = null;
          if (q.value.trim() && !dd.hidden) render(q.value);
          if (q.value.trim()) scheduleTrack();
          return hosp;
        })
        .catch(function () {
          hospFailed = true;
          hospLoading = null;
          if (q.value.trim() && !dd.hidden) render(q.value);
          if (q.value.trim()) scheduleTrack();
          return null;
        });
      return hospLoading;
    }

    /* ── 찾기: 항목 ───────────────────────────────────────── */
    function itemLookup(tok) {
      var out = [];
      for (var i = 0; i < prep.length; i++) {
        var r = prep[i];
        if (r.nkey.indexOf(tok) === 0) out.push([0, r]);
        else if (r.nkey.indexOf(tok) >= 0) out.push([1, r]);
        else if (r.key.indexOf(tok) >= 0) out.push([2, r]);
      }
      return out;
    }
    // 토큰 AND — 모든 토큰이 같은 항목에 들어 있어야 한다.
    function itemsMatching(toks) {
      if (!toks.length) return [];
      var cur = Object.create(null), n = 0;
      itemLookup(toks[0]).forEach(function (x) { cur[x[1].slug] = [x[0], x[1]]; n++; });
      if (!n) return [];
      for (var t = 1; t < toks.length; t++) {
        var hits = itemLookup(toks[t]);
        if (!hits.length) return [];
        var next = Object.create(null), m = 0;
        for (var h = 0; h < hits.length; h++) {
          var slug = hits[h][1].slug;
          if (has(cur, slug)) {
            next[slug] = [Math.max(cur[slug][0], hits[h][0]), cur[slug][1]];
            m++;
          }
        }
        cur = next; n = m;
        if (!n) return [];
      }
      var out = [];
      for (var key in cur) if (has(cur, key)) out.push(cur[key]);
      out.sort(function (a, b) { return a[0] - b[0]; });
      return out.map(function (x) { return x[1]; });
    }

    /* ── 찾기: 지역 ───────────────────────────────────────── */
    function regionOf(nt) {
      for (var i = 0; i < REG.length; i++) {
        if (REG[i].aliases.indexOf(nt) >= 0) return REG[i].name;
      }
      return null;
    }
    // 붙여 쓴 "인천mri" → 지역 + 항목 토큰(나머지가 항목에 걸릴 때만).
    function regionSplit(nt) {
      for (var i = 0; i < REG.length; i++) {
        for (var j = 0; j < REG[i].aliases.length; j++) {
          var al = REG[i].aliases[j];
          if (nt.length > al.length && nt.indexOf(al) === 0) {
            var rest = nt.slice(al.length);
            if (rest.length >= 2 && itemLookup(rest).length) return [REG[i].name, rest];
          }
        }
      }
      return null;
    }

    /* ── 찾기: 의료기관 ───────────────────────────────────── */
    function hospRegionText(H) {
      var sido = hosp.sido[H[1]], sggu = hosp.sggu[H[2]];
      if (sggu === sido || sggu === sido + "시") return sido;
      if (sggu.indexOf(sido) === 0) return sido + " " + sggu.slice(sido.length);
      return sido + " " + sggu;
    }
    var GENERIC_TOKENS = { "병원": 1, "의원": 1, "대학교": 1, "대학": 1, "학교": 1, "재단": 1, "법인": 1, "의료원": 1, "센터": 1, "클리닉": 1 };
    function hospMatching(toks) {
      if (!hosp || !toks.length) return [];
      var onlyGeneric = true;
      for (var g = 0; g < toks.length; g++) if (!has(GENERIC_TOKENS, toks[g])) onlyGeneric = false;
      if (onlyGeneric) return [];
      var out = [], H = hosp.hosp, K = hosp._k;
      for (var i = 0; i < H.length; i++) {
        var nk = K[i].nk, sk = K[i].sk, ok = true, best = 0;
        for (var t = 0; t < toks.length; t++) {
          var tok = toks[t], r = -1;
          if (nk === tok || sk === tok) r = 0;
          else if (nk.indexOf(tok) === 0 || sk.indexOf(tok) === 0) r = 1;
          else if (nk.indexOf(tok) >= 0 || sk.indexOf(tok) >= 0) r = 2;
          if (r < 0) { ok = false; break; }
          if (r > best) best = r;
        }
        if (ok) out.push([best, i]);
      }
      // 중립 정렬: 일치도 → 병원명 가나다순.
      out.sort(function (a, b) {
        if (a[0] !== b[0]) return a[0] - b[0];
        return H[a[1]][0] < H[b[1]][0] ? -1 : (H[a[1]][0] > H[b[1]][0] ? 1 : a[1] - b[1]);
      });
      return out;
    }

    function analyze(query) {
      var raw = String(query || "").trim().split(/\s+/);
      var regs = [], itemToks = [], restToks = [];
      for (var i = 0; i < raw.length; i++) {
        var nt = norm(raw[i]);
        if (!nt) continue;
        var rg = regionOf(nt);
        if (rg) { if (regs.indexOf(rg) < 0) regs.push(rg); continue; }
        var sp = regionSplit(nt);
        if (sp) {
          if (regs.indexOf(sp[0]) < 0) regs.push(sp[0]);
          if (itemToks.indexOf(sp[1]) < 0) itemToks.push(sp[1]);
          continue;
        }
        if (restToks.indexOf(nt) < 0) restToks.push(nt);
      }
      var all = itemToks.concat(restToks);
      var itemRes = itemsMatching(all);
      var hospRes = all.length ? hospMatching(all) : [];
      return { regs: regs, itemRes: itemRes, hospRes: hospRes };
    }
    function buildResults(query) {
      var a = analyze(query);
      var out = {
        combo: a.regs.length > 0 && a.itemRes.length > 0,
        regs: a.regs, items: a.itemRes.slice(0, 8), hospitals: a.hospRes.slice(0, 5),
        moreItems: Math.max(0, a.itemRes.length - 8), moreHosp: Math.max(0, a.hospRes.length - 5),
        primary: "", total: 0
      };
      out.total = out.items.length + out.regs.length + out.hospitals.length + out.moreItems;
      out.primary = out.combo ? "combo"
        : (out.items.length ? "item" : (out.hospitals.length ? "hospital" : (out.regs.length ? "region" : "")));
      return out;
    }

    /* 검색 결과가 없을 때 보여 줄 관련 항목·대체 검색어 (2026-12-25, 9번) */
    var SUGGEST_WORDS = ["허리 MRI", "요추 MRI", "지르코니아", "Zirconia", "임플란트", "도수치료", "MRI", "진단서"];
    function bigrams(s) {
      var b = Object.create(null);
      for (var i = 0; i + 1 < s.length; i++) { var g = s.slice(i, i + 2); b[g] = (b[g] || 0) + 1; }
      return b;
    }
    function suggestItems(query) {
      var toks = String(query || "").toLowerCase().split(/\s+/).map(norm).filter(function (t) { return !!t; });
      var out = [], seen = Object.create(null);
      function add(r) { if (!r || has(seen, r.slug)) return; seen[r.slug] = 1; out.push(r); }
      for (var t = 0; t < toks.length; t++) {
        var hits = itemLookup(toks[t]);
        for (var h = 0; h < hits.length && h < 2; h++) add(hits[h][1]);
      }
      if (out.length < 4) {
        var qb = bigrams(toks.join(""));
        var scored = [];
        for (var i = 0; i < prep.length; i++) {
          var kb = bigrams(prep[i].key + prep[i].nkey);
          var score = 0;
          for (var g in qb) if (has(qb, g) && has(kb, g)) score += qb[g];
          if (score > 0) scored.push([score, i]);
        }
        scored.sort(function (a, b) { return b[0] - a[0] || a[1] - b[1]; });
        for (var s = 0; s < scored.length && out.length < 4; s++) add(prep[scored[s][1]]);
      }
      return out.slice(0, 4);
    }

    /* ── 그리기 ───────────────────────────────────────────── */
    function setActive(i) {
      active = i;
      var opts = dd.querySelectorAll(".ah-opt");
      for (var j = 0; j < opts.length; j++) opts[j].classList.toggle("is-act", j === i);
      if (opts[i]) {
        if (opts[i].id) q.setAttribute("aria-activedescendant", opts[i].id);
        if (opts[i].scrollIntoView) opts[i].scrollIntoView({ block: "nearest" });
      }
    }
    function close() {
      dd.hidden = true;
      dd.textContent = "";
      q.setAttribute("aria-expanded", "false");
      q.removeAttribute("aria-activedescendant");
      rows = [];
      active = -1;
      openHosp = null;
    }
    function addGroup(text) {
      var g = document.createElement("div");
      g.className = "ah-grp";
      g.setAttribute("role", "presentation");
      g.textContent = text;
      dd.appendChild(g);
    }
    function addNote(text) {
      var p = document.createElement("p");
      p.className = "ah-note";
      p.textContent = text;
      dd.appendChild(p);
    }
    function optEl(tag, label, sub, href) {
      var el = document.createElement(tag);
      el.className = "ah-opt";
      el.id = "site-q-opt-" + rows.length;
      el.setAttribute("role", "option");
      if (tag === "a") el.href = href; else el.type = "button";
      var sp = document.createElement("span");
      sp.className = "ah-opt-t";
      sp.textContent = label;
      el.appendChild(sp);
      if (sub != null) {
        var sm = document.createElement("small");
        sm.textContent = sub;
        el.appendChild(sm);
      }
      return el;
    }
    function wire(el, desc, parent) {
      el.addEventListener("mousemove", function () { setActive(rows.indexOf(desc)); });
      el.addEventListener("click", function (e) { e.preventDefault(); e.stopPropagation(); pick(desc); });
      rows.push(desc);
      if (parent) parent.appendChild(el); else dd.appendChild(el);
      return el;
    }
    function addItemOpt(it, region) {
      wire(optEl("a", it.name, region ? it.cat + " · " + region : it.cat, base + "items/" + it.slug + ".html"),
        { kind: "item", slug: it.slug, name: it.name, region: region || null });
    }
    function addRegionOpt(name) {
      wire(optEl("a", name, "지역별 진료비 비교", base ? base + "#compare" : "#compare"), { kind: "region", name: name });
    }
    function addHospitalOpt(idx) {
      var H = hosp.hosp[idx];
      var b = optEl("button", H[0], hospRegionText(H) + " · " + hosp.cl[H[3]], null);
      b.className = "ah-opt ah-opt--hosp";
      wire(b, { kind: "hospital", idx: idx });
    }
    function addHospitalItemOpt(hdesc, it) {
      var H = hosp.hosp[hdesc.idx];
      wire(optEl("a", it.name, it.cat, base + "items/" + it.slug + ".html"),
        { kind: "hitem", slug: it.slug, name: it.name, q: H[0], sido: hosp.sido[H[1]] });
    }
    function renderHospitalPanel(hdesc) {
      var H = hosp.hosp[hdesc.idx];
      var top = document.createElement("div");
      top.className = "ah-hosp-head";
      dd.appendChild(top);
      var back = optEl("button", "← 검색 결과", null, null);
      back.className = "ah-opt ah-back";
      wire(back, { kind: "back" }, top);
      var ttl = document.createElement("strong");
      ttl.className = "ah-hosp-title";
      ttl.textContent = H[0];
      top.appendChild(ttl);

      var meta = document.createElement("p");
      meta.className = "ah-hosp-meta";
      meta.textContent = hospRegionText(H) + " · " + hosp.cl[H[3]] + " · 조회 가능한 비급여 항목 " + H[4].length + "개 (가나다순)";
      dd.appendChild(meta);

      var list = [];
      for (var i = 0; i < H[4].length; i++) {
        var p = prepBySlug[hosp.items[H[4][i]]];
        if (p) list.push(p);
      }
      list.sort(function (a, b) { return a.name < b.name ? -1 : (a.name > b.name ? 1 : 0); });
      if (!list.length) addNote("이 의료기관에서 조회할 수 있는 항목이 색인에 없습니다.");
      for (var j = 0; j < list.length; j++) addHospitalItemOpt(hdesc, list[j]);
    }
    function renderEmpty(query) {
      var box = document.createElement("div");
      box.className = "ah-empty";
      var p = document.createElement("p");
      p.className = "ah-empty-t";
      p.textContent = "‘" + String(query || "").trim().slice(0, 30) + "’에 대한 검색 결과가 없습니다.";
      box.appendChild(p);
      /* 관련 항목 — 검색어의 일부 토큰이나 글자가 겹치는 항목 (입력값은 화면 안에서만 쓴다). */
      var sug = suggestItems(query);
      if (sug.length) {
        var gh = document.createElement("div");
        gh.className = "ah-grp";
        gh.textContent = "관련 항목";
        box.appendChild(gh);
        sug.forEach(function (r) {
          var a = document.createElement("a");
          a.className = "ah-opt ah-sug";
          a.href = base + "items/" + r.slug + ".html";
          var st = document.createElement("span");
          st.className = "ah-opt-t";
          st.textContent = r.name;
          a.appendChild(st);
          var sm = document.createElement("small");
          sm.textContent = r.cat;
          a.appendChild(sm);
          wire(a, { kind: "suggest", slug: r.slug, name: r.name }, box);
        });
      }
      var words = document.createElement("p");
      words.className = "ah-words";
      var wl = document.createElement("span");
      wl.className = "ah-words-l";
      wl.textContent = "이런 검색어로 찾아보세요";
      words.appendChild(wl);
      SUGGEST_WORDS.forEach(function (word) {
        var b = document.createElement("button");
        b.type = "button";
        b.className = "ah-word";
        b.textContent = word;
        b.addEventListener("click", function (e) {
          e.preventDefault();
          e.stopPropagation();
          q.value = word;
          openHosp = null;
          loadHosp();
          render(word);
          scheduleTrack();
          q.focus();
        });
        words.appendChild(b);
      });
      box.appendChild(words);
      var ul = document.createElement("ul");
      ul.className = "ah-tips";
      ["항목명이나 지역명을 줄여서 입력해 보세요. 예: MRI, 인천",
       "띄어쓰기를 빼거나 이름 일부만 입력해 보세요. 예: 서울대병원, 엠알아이",
       "한글·영문 표기 모두 찾습니다. 예: 지르코니아, Zirconia, 요추 MRI, lumbar",
       "병원별 신고 가격은 항목 페이지의 ‘병원별 신고 가격’에서도 확인할 수 있습니다."
      ].forEach(function (t) {
        var li = document.createElement("li");
        li.textContent = t;
        ul.appendChild(li);
      });
      box.appendChild(ul);
      var links = document.createElement("p");
      links.className = "ah-empty-links";
      var a1 = document.createElement("a");
      a1.href = VERIFY_URL;
      a1.target = "_blank";
      a1.rel = "noopener noreferrer";
      a1.textContent = "심평원 ‘병·의원으로 조회하기’ ↗";
      links.appendChild(a1);
      links.appendChild(document.createTextNode(" · "));
      var a2 = document.createElement("a");
      a2.href = base + "#item-pages";
      a2.textContent = "전체 비급여 항목 보기";
      links.appendChild(a2);
      box.appendChild(links);
      if (hospFailed) {
        var w = document.createElement("p");
        w.className = "ah-empty-warn";
        w.textContent = "병원 검색 자료를 지금 불러오지 못했습니다. 잠시 후 다시 입력해 주세요.";
        box.appendChild(w);
      }
      dd.appendChild(box);
    }
    function render(query) {
      dd.textContent = "";
      rows = [];
      active = -1;
      var v = String(query || "").trim();
      if (!v) { dd.hidden = true; q.setAttribute("aria-expanded", "false"); return; }
      if (openHosp && hosp) {
        renderHospitalPanel(openHosp);
        dd.hidden = false;
        q.setAttribute("aria-expanded", "true");
        return;
      }
      var res = buildResults(v);
      if (!res.total) {
        if (!hosp && !hospFailed) {
          addNote("병원 검색 자료를 불러오는 중…");
          dd.hidden = false;
          q.setAttribute("aria-expanded", "true");
          loadHosp();
          return;
        }
        renderEmpty(v);
      } else {
        if (res.combo) {
          addGroup("비급여 항목 · " + res.regs.join(" · "));
          res.items.forEach(function (it) { addItemOpt(it, res.regs[0]); });
        } else if (res.items.length) {
          addGroup("비급여 항목");
          res.items.forEach(function (it) { addItemOpt(it, null); });
        }
        if (res.moreItems) addNote("항목이 " + res.moreItems + "개 더 있습니다. 검색어를 좁혀 보세요.");
        if (res.regs.length) {
          addGroup(res.combo ? "지역 비교" : "지역");
          res.regs.forEach(function (rn) { addRegionOpt(rn); });
        }
        if (res.hospitals.length) {
          addGroup("의료기관" + (res.moreHosp ? " · " + (res.hospitals.length + res.moreHosp) + "곳 중 " + res.hospitals.length + "곳" : ""));
          res.hospitals.forEach(function (pair) { addHospitalOpt(pair[1]); });
          if (res.moreHosp) addNote("병원 이름을 더 입력하면 결과가 좁혀집니다.");
        }
      }
      dd.hidden = false;
      q.setAttribute("aria-expanded", "true");
    }

    /* ── 선택 · 이동 · GA4 이벤트 ─────────────────────────── */
    function flushUse() {
      clearTimeout(trackTimer);
      var v = q.value.trim();
      if (!v || v === lastTracked) return;
      var res = buildResults(v);
      lastTracked = v;
      if (res.total) trackEvt("np_search_use", { result_type: res.primary, source: "header" });
      else trackEvt("np_search_empty", { source: "header" });
    }
    function pick(desc) {
      if (!desc) return;
      if (desc.kind === "back") { openHosp = null; render(q.value); return; }
      if (desc.kind === "hospital") {
        openHosp = desc;
        render(q.value);
        if (rows.length > 1) setActive(1);
        q.focus();
        return;
      }
      flushUse();
      if (desc.kind === "region") {
        /* 홈에서 고른 지역은 같은 페이지에서 바로 반영·전송한다. 다른 페이지에서 고르면 홈으로
           이동하므로 enum result_type 만 handoff 로 넘겨 도착 페이지(app.js)에서 1회 전송한다. */
        if (base === "" && window.NP && typeof window.NP.applyRegion === "function" &&
            window.NP.applyRegion(desc.name)) {
          trackEvt("np_search_click", { result_type: "region", source: "header" });
          close();
          return;
        }
        storeHandoff({ sido: desc.name, result_type: "region" });
        close();
        location.href = (base || "./") + "#compare";
        return;
      }
      var payload, href;
      if (desc.kind === "item") {
        /* 이동 직전에 gtag 를 부르면 배치 전송 전에 페이지가 바뀌어 유실된다(P3-01 A2).
           목적 페이지가 handoff 를 읽은 뒤 np_search_click 을 1회 보낸다. 검색어 값은 싣지 않는다. */
        payload = desc.region ? { slug: desc.slug, sido: desc.region, result_type: "combo" }
                              : { slug: desc.slug, result_type: "item" };
      } else if (desc.kind === "hitem") {
        payload = { slug: desc.slug, sido: desc.sido, q: desc.q, result_type: "hospital" };
      } else if (desc.kind === "suggest") {
        payload = { slug: desc.slug, result_type: "suggest" };
      } else {
        return;
      }
      storeHandoff(payload);
      href = base + "items/" + desc.slug + ".html";
      close();
      location.href = href;
    }
    function scheduleTrack() {
      clearTimeout(trackTimer);
      trackTimer = setTimeout(runTrack, 700);
    }
    function runTrack() {
      var v = q.value.trim();
      if (!v) { lastTracked = ""; return; }
      if (v === lastTracked) return;
      var res = buildResults(v);
      // 병원 색인 도착 전에는 빈 결과로 단정하지 않는다.
      if (!res.total && !hosp && !hospFailed) return;
      lastTracked = v;
      if (!res.total) trackEvt("np_search_empty", { source: "header" });
      else trackEvt("np_search_use", { result_type: res.primary, source: "header" });
    }

    q.addEventListener("input", function () {
      if (clr) clr.hidden = !q.value;
      loadHosp();
      if (!q.value.trim()) {
        lastTracked = "";
        clearTimeout(trackTimer);
        close();
        return;
      }
      openHosp = null;
      render(q.value);
      scheduleTrack();
    });
    q.addEventListener("keydown", function (e) {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        if (!rows.length && q.value.trim()) render(q.value);
        if (rows.length) setActive((active + 1) % rows.length);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        if (rows.length) setActive((active - 1 + rows.length) % rows.length);
      } else if (e.key === "Enter") {
        e.preventDefault();
        if (!rows.length && q.value.trim()) render(q.value);
        var pickRow = active >= 0 ? rows[active] : rows[0];
        if (pickRow) pick(pickRow);
      } else if (e.key === "Escape") {
        e.preventDefault();
        if (openHosp) { openHosp = null; render(q.value); }
        else close();
      }
    });
    if (clr) clr.addEventListener("click", function () {
      q.value = "";
      clr.hidden = true;
      lastTracked = "";
      clearTimeout(trackTimer);
      close();
      q.focus();
    });
    q.addEventListener("focus", function () {
      loadHosp();
      if (q.value.trim()) render(q.value);
    });
    document.addEventListener("click", function (e) {
      if (!e.target || !e.target.closest || !e.target.closest(".ah-search")) close();
    });
  }

  /* ── 카테고리 칩 ───────────────────────────────────────── */
  var chips = document.querySelectorAll(".cat-chip");
  var isHome = !!document.getElementById("item-pages");

  /* ── 관련 가이드 이동 (np_guide_click) ─────────────────
     가이드 링크를 누르면 곧바로 페이지가 바뀌어 gtag 배치 전송 전에 이벤트가 유실된다.
     클릭 위치(place enum)만 sessionStorage handoff 에 남기고, 도착한 가이드 페이지에서 1회 전송한다.
     가이드 경로·제목·검색어는 전송하지 않는다. */
  var GUIDE_HANDOFF_KEY = "np_guide_handoff";
  var GUIDE_PLACES = { item_p3_card: 1, item_rel: 1, home_card: 1 };
  function gaTrack(name, params) {
    if (typeof window.gtag === "function") window.gtag("event", name, params || {});
  }
  try {
    var guideRaw = sessionStorage.getItem(GUIDE_HANDOFF_KEY);
    if (guideRaw) {
      sessionStorage.removeItem(GUIDE_HANDOFF_KEY);
      var guideH = JSON.parse(guideRaw);
      if (guideH && guideH.v === 1 && typeof guideH.t === "number" &&
          new Date().getTime() - guideH.t <= 120000 && has(GUIDE_PLACES, guideH.place)) {
        gaTrack("np_guide_click", { place: guideH.place });
      }
    }
  } catch (e) {}
  document.addEventListener("click", function (e) {
    var a = e.target && e.target.closest ? e.target.closest('a[href*="guides/"]') : null;
    if (!a) return;
    var place = "";
    if (a.classList.contains("p3-calc-card")) place = "item_p3_card";
    else if (a.classList.contains("ic-rel-link")) place = "item_rel";
    else if (isHome && (a.classList.contains("guide-card") || a.classList.contains("guide-alt") || a.classList.contains("card"))) place = "home_card";
    if (!place) return;
    try {
      sessionStorage.setItem(GUIDE_HANDOFF_KEY, JSON.stringify({ v: 1, t: new Date().getTime(), place: place }));
    } catch (err) {}
  });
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
    /* P1-04 F-08: 항목 페이지 병원별 표(.ic-rows)도 넓을 때 좌우 넘김 안내를 붙인다. */
    var wraps = document.querySelectorAll(".prose .table-wrap, .ic-doc .table-wrap, .ic-rows");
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
