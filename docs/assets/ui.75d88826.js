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
  var SGGU = [["경기","가평군",["가평군","가평"]],["서울","강남구",["강남구","강남","코엑스"]],["서울","강동구",["강동구","강동"]],["강원","강릉시",["강릉시","강릉"]],["서울","강북구",["강북구","강북"]],["서울","강서구",["강서구","강서","마곡"]],["전남광주","강진군",["강진군","강진"]],["경남","거제시",["거제시","거제"]],["경남","거창군",["거창군","거창"]],["경북","경산시",["경산시","경산"]],["경북","경주시",["경주시","경주"]],["충남","계룡시",["계룡시","계룡"]],["경북","고령군",["고령군","고령"]],["경남","고성군",["고성군","고성"]],["경기","고양덕양구",["고양덕양구","고양덕양","고양"]],["경기","고양일산동구",["고양일산동구","고양일산동","일산","고양"]],["경기","고양일산서구",["고양일산서구","고양일산서","일산","고양"]],["전북","고창군",["고창군","고창"]],["전남광주","고흥군",["고흥군","고흥"]],["전남광주","곡성군",["곡성군","곡성"]],["충남","공주시",["공주시","공주"]],["경기","과천시",["과천시","과천"]],["서울","관악구",["관악구","관악"]],["경기","광명시",["광명시","광명"]],["전남광주","광양시",["광양시","광양"]],["전남광주","광주광산구",["광주광산구","광주광산"]],["전남광주","광주남구",["광주남구","광주남"]],["전남광주","광주동구",["광주동구","광주동"]],["전남광주","광주북구",["광주북구","광주북"]],["전남광주","광주서구",["광주서구","광주서"]],["경기","광주시",["광주시","광주"]],["서울","광진구",["광진구","광진","건대"]],["충북","괴산군",["괴산군","괴산"]],["전남광주","구례군",["구례군","구례"]],["서울","구로구",["구로구","구로"]],["경기","구리시",["구리시","구리"]],["경북","구미시",["구미시","구미"]],["전북","군산시",["군산시","군산"]],["경기","군포시",["군포시","군포"]],["충남","금산군",["금산군","금산"]],["서울","금천구",["금천구","금천"]],["전북","김제시",["김제시","김제"]],["경북","김천시",["김천시","김천"]],["경기","김포시",["김포시","김포"]],["경남","김해시",["김해시","김해"]],["전남광주","나주시",["나주시","나주"]],["경기","남양주시",["남양주시","남양주"]],["전북","남원시",["남원시","남원"]],["경남","남해군",["남해군","남해"]],["서울","노원구",["노원구","노원"]],["충남","논산시",["논산시","논산"]],["충북","단양군",["단양군","단양"]],["전남광주","담양군",["담양군","담양"]],["충남","당진시",["당진시","당진"]],["대구","남구",["대구남구","남구"]],["대구","달서구",["대구달서구","달서구","달서"]],["대구","달성군",["대구달성군","달성군","달성"]],["대구","동구",["대구동구","동구"]],["대구","북구",["대구북구","북구"]],["대구","서구",["대구서구","서구"]],["대구","수성구",["대구수성구","수성구","수성"]],["대구","중구",["대구중구","중구"]],["대전","대덕구",["대전대덕구","대덕구","대덕"]],["대전","동구",["대전동구","동구"]],["대전","서구",["대전서구","서구"]],["대전","유성구",["대전유성구","유성구","유성"]],["대전","중구",["대전중구","중구"]],["서울","도봉구",["도봉구","도봉"]],["서울","동대문구",["동대문구","동대문"]],["경기","동두천시",["동두천시","동두천"]],["서울","동작구",["동작구","동작"]],["강원","동해시",["동해시","동해"]],["서울","마포구",["마포구","마포","홍대"]],["전남광주","목포시",["목포시","목포"]],["전남광주","무안군",["무안군","무안"]],["전북","무주군",["무주군","무주"]],["경북","문경시",["문경시","문경"]],["경남","밀양시",["밀양시","밀양"]],["충남","보령시",["보령시","보령"]],["전남광주","보성군",["보성군","보성"]],["충북","보은군",["보은군","보은"]],["경북","봉화군",["봉화군","봉화"]],["부산","강서구",["부산강서구","강서구","강서"]],["부산","금정구",["부산금정구","금정구","금정"]],["부산","기장군",["부산기장군","기장군","기장"]],["부산","남구",["부산남구","남구"]],["부산","동구",["부산동구","동구"]],["부산","동래구",["부산동래구","동래구","동래"]],["부산","북구",["부산북구","북구"]],["부산","사상구",["부산사상구","사상구","사상"]],["부산","사하구",["부산사하구","사하구","사하"]],["부산","서구",["부산서구","서구"]],["부산","수영구",["부산수영구","수영구","수영"]],["부산","연제구",["부산연제구","연제구","연제"]],["부산","영도구",["부산영도구","영도구","영도"]],["부산","중구",["부산중구","중구"]],["부산","진구",["부산진구","진구","서면"]],["부산","해운대구",["부산해운대구","해운대구","해운대","센텀"]],["전북","부안군",["부안군","부안"]],["충남","부여군",["부여군","부여"]],["경기","부천소사구",["부천소사구","부천소사","부천"]],["경기","부천오정구",["부천오정구","부천오정","부천"]],["경기","부천원미구",["부천원미구","부천원미","부천"]],["경남","사천시",["사천시","사천"]],["경남","산청군",["산청군","산청"]],["강원","삼척시",["삼척시","삼척"]],["경북","상주시",["상주시","상주"]],["제주","서귀포시",["서귀포시","서귀포"]],["서울","서대문구",["서대문구","서대문","신촌"]],["충남","서산시",["서산시","서산"]],["충남","서천군",["서천군","서천"]],["서울","서초구",["서초구","서초"]],["경기","성남분당구",["성남분당구","성남분당","분당","판교","야탑","성남"]],["경기","성남수정구",["성남수정구","성남수정","성남"]],["경기","성남중원구",["성남중원구","성남중원","성남"]],["서울","성동구",["성동구","성동"]],["서울","성북구",["성북구","성북"]],["경북","성주군",["성주군","성주"]],["세종","세종시",["세종시","세종"]],["강원","속초시",["속초시","속초"]],["서울","송파구",["송파구","송파","잠실"]],["경기","수원권선구",["수원권선구","수원권선","수원"]],["경기","수원영통구",["수원영통구","수원영통","영통","수원"]],["경기","수원장안구",["수원장안구","수원장안","수원"]],["경기","수원팔달구",["수원팔달구","수원팔달","수원"]],["전북","순창군",["순창군","순창"]],["전남광주","순천시",["순천시","순천"]],["경기","시흥시",["시흥시","시흥"]],["전남광주","신안군",["신안군","신안"]],["충남","아산시",["아산시","아산"]],["경북","안동시",["안동시","안동"]],["경기","안산단원구",["안산단원구","안산단원","안산"]],["경기","안산상록구",["안산상록구","안산상록","안산"]],["경기","안성시",["안성시","안성"]],["경기","안양동안구",["안양동안구","안양동안","평촌","안양"]],["경기","안양만안구",["안양만안구","안양만안","안양"]],["강원","양구군",["양구군","양구"]],["경남","양산시",["양산시","양산"]],["경기","양주시",["양주시","양주"]],["서울","양천구",["양천구","양천","목동"]],["경기","양평군",["양평군","양평"]],["전남광주","여수시",["여수시","여수"]],["경기","여주시",["여주시","여주"]],["경기","연천군",["연천군","연천"]],["전남광주","영광군",["영광군","영광"]],["경북","영덕군",["영덕군","영덕"]],["충북","영동군",["영동군","영동"]],["서울","영등포구",["영등포구","영등포","여의도"]],["전남광주","영암군",["영암군","영암"]],["경북","영양군",["영양군","영양"]],["강원","영월군",["영월군","영월"]],["경북","영주시",["영주시","영주"]],["경북","영천시",["영천시","영천"]],["충남","예산군",["예산군","예산"]],["경북","예천군",["예천군","예천"]],["경기","오산시",["오산시","오산"]],["충북","옥천군",["옥천군","옥천"]],["전남광주","완도군",["완도군","완도"]],["전북","완주군",["완주군","완주"]],["서울","용산구",["용산구","용산"]],["경기","용인기흥구",["용인기흥구","용인기흥","용인"]],["경기","용인수지구",["용인수지구","용인수지","수지","용인"]],["경기","용인처인구",["용인처인구","용인처인","용인"]],["울산","남구",["울산남구","남구"]],["울산","동구",["울산동구","동구"]],["울산","북구",["울산북구","북구"]],["울산","울주군",["울산울주군","울주군","울주"]],["울산","중구",["울산중구","중구"]],["경북","울진군",["울진군","울진"]],["강원","원주시",["원주시","원주"]],["서울","은평구",["은평구","은평"]],["충북","음성군",["음성군","음성"]],["경남","의령군",["의령군","의령"]],["경북","의성군",["의성군","의성"]],["경기","의왕시",["의왕시","의왕"]],["경기","의정부시",["의정부시","의정부"]],["경기","이천시",["이천시","이천"]],["전북","익산시",["익산시","익산"]],["강원","인제군",["인제군","인제"]],["인천","강화군",["인천강화군","강화군","강화"]],["인천","검단구",["인천검단구","검단구","검단"]],["인천","계양구",["인천계양구","계양구","계양"]],["인천","남동구",["인천남동구","남동구","남동","구월"]],["인천","미추홀구",["인천미추홀구","미추홀구","미추홀"]],["인천","부평구",["인천부평구","부평구","부평"]],["인천","서해구",["인천서해구","서해구","서해"]],["인천","연수구",["인천연수구","연수구","연수","송도"]],["인천","영종구",["인천영종구","영종구","영종"]],["인천","옹진군",["인천옹진군","옹진군","옹진"]],["인천","제물포구",["인천제물포구","제물포구","제물포"]],["전북","임실군",["임실군","임실"]],["전남광주","장성군",["장성군","장성"]],["전남광주","장흥군",["장흥군","장흥"]],["전북","전주덕진구",["전주덕진구","전주덕진","전주"]],["전북","전주완산구",["전주완산구","전주완산","전주"]],["강원","정선군",["정선군","정선"]],["전북","정읍시",["정읍시","정읍"]],["제주","제주시",["제주시","제주"]],["충북","제천시",["제천시","제천"]],["서울","종로구",["종로구","종로"]],["서울","중구",["중구"]],["서울","중랑구",["중랑구","중랑"]],["충북","증평군",["증평군","증평"]],["전남광주","진도군",["진도군","진도"]],["전북","진안군",["진안군","진안"]],["경남","진주시",["진주시","진주"]],["충북","진천군",["진천군","진천"]],["경남","창녕군",["창녕군","창녕"]],["경남","창원마산합포구",["창원마산합포구","창원마산합포","창원"]],["경남","창원마산회원구",["창원마산회원구","창원마산회원","창원"]],["경남","창원성산구",["창원성산구","창원성산","창원"]],["경남","창원의창구",["창원의창구","창원의창","창원"]],["경남","창원진해구",["창원진해구","창원진해","창원"]],["충남","천안동남구",["천안동남구","천안동남","천안"]],["충남","천안서북구",["천안서북구","천안서북","천안"]],["강원","철원군",["철원군","철원"]],["경북","청도군",["청도군","청도"]],["경북","청송군",["청송군","청송"]],["충남","청양군",["청양군","청양"]],["충북","청주상당구",["청주상당구","청주상당","청주"]],["충북","청주서원구",["청주서원구","청주서원","청주"]],["충북","청주청원구",["청주청원구","청주청원","청주"]],["충북","청주흥덕구",["청주흥덕구","청주흥덕","청주"]],["강원","춘천시",["춘천시","춘천"]],["충북","충주시",["충주시","충주"]],["경북","칠곡군",["칠곡군","칠곡"]],["강원","태백시",["태백시","태백"]],["충남","태안군",["태안군","태안"]],["경남","통영시",["통영시","통영"]],["경기","파주시",["파주시","파주"]],["강원","평창군",["평창군","평창"]],["경기","평택시",["평택시","평택"]],["경기","포천시",["포천시","포천"]],["경북","포항남구",["포항남구","포항남","포항"]],["경북","포항북구",["포항북구","포항북","포항"]],["경기","하남시",["하남시","하남"]],["경남","하동군",["하동군","하동"]],["경남","함안군",["함안군","함안"]],["경남","함양군",["함양군","함양"]],["전남광주","함평군",["함평군","함평"]],["경남","합천군",["합천군","합천"]],["전남광주","해남군",["해남군","해남"]],["충남","홍성군",["홍성군","홍성"]],["강원","홍천군",["홍천군","홍천"]],["경기","화성동탄구",["화성동탄구","화성동탄","동탄","화성"]],["경기","화성만세구",["화성만세구","화성만세","화성"]],["경기","화성병점구",["화성병점구","화성병점","화성"]],["경기","화성효행구",["화성효행구","화성효행","화성"]],["전남광주","화순군",["화순군","화순"]],["강원","횡성군",["횡성군","횡성"]]];
  var HOSP_ALIAS = {"snuh":"서울대학교병원","서울대":"서울대학교","서울대병원":"서울대학교병원","아산병원":"서울아산병원","서울아산":"서울아산병원","고대":"고려대학교","고려대":"고려대학교","고대안암":"고려대학교의과대학부속병원","고대구로":"고려대학교의과대학부속구로병원","고대안산":"고려대학교의과대학부속안산병원","신촌세브란스":"연세대학교의과대학세브란스병원","세브란스":"세브란스","이대목동":"이화여자대학교의과대학부속목동병원","이대서울":"이화여자대학교의과대학부속서울병원","서울성모":"가톨릭대학교서울성모병원","여의도성모":"가톨릭대학교여의도성모병원","은평성모":"가톨릭대학교은평성모병원","인천성모":"가톨릭대학교인천성모병원","부천성모":"가톨릭대학교부천성모병원","의정부성모":"가톨릭대학교의정부성모병원","대전성모":"가톨릭대학교대전성모병원","성빈센트":"가톨릭대학교성빈센트병원","용인세브란스":"연세대학교의과대학용인세브란스병원","원주세브란스":"연세대학교원주세브란스기독병원","분당차":"차의과학대학교분당차병원","강남차":"차의과학대학교강남차병원"};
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

    var prep = INDEX.map(function (it, i) {
      return { name: it[0], slug: it[1], cat: it[2], key: norm(it[3]), nkey: norm(it[0]), idx: i,
               words: String(it[3] || "").toLowerCase().split(/[^a-z0-9]+/) };
    });
    var prepBySlug = Object.create(null);
    prep.forEach(function (p) { prepBySlug[p.slug] = p; });
    var REG = REGIONS.map(function (r) {
      return { name: r[0], aliases: r[1].map(norm) };
    });
    function regIndex(name) {
      for (var i = 0; i < REG.length; i++) if (REG[i].name === name) return i;
      return 99;
    }
    /* 시군구 색인 — [시·도, 시군구 라벨, [별칭...]]. 시·도(16개) 아래 시군구와 흔한 지명 별칭을 함께 찾는다. */
    var SG = SGGU.map(function (r) {
      return { sido: r[0], sg: r[1], aliases: r[2].map(norm) };
    });
    var SG_BY_ALIAS = Object.create(null);
    var SG_ALIASES = [];
    SG.forEach(function (g) {
      g.aliases.forEach(function (a) {
        if (!SG_BY_ALIAS[a]) { SG_BY_ALIAS[a] = []; SG_ALIASES.push(a); }
        if (SG_BY_ALIAS[a].indexOf(g) < 0) SG_BY_ALIAS[a].push(g);
      });
    });
    SG_ALIASES.sort(function (a, b) { return b.length - a.length; });

    /* 수식어(불용어) — 토큰 전체가 이 단어면 검색 조건에서 뺀다. 예: "서울 MRI 비용" → "서울"+"MRI" */
    var STOP_WORDS = { "비용": 1, "가격": 1, "얼마": 1, "얼마나": 1, "얼마예요": 1, "얼마인가요": 1, "얼마죠": 1,
      "조회": 1, "병원비": 1, "견적": 1, "금액": 1, "진료비": 1, "비급여": 1, "비교": 1, "정보": 1, "순위": 1,
      "가격표": 1, "통증": 1, "치료": 1, "시술": 1, "수술": 1, "검사": 1, "추천": 1 };
    /* 한 토큰에 붙여 쓴 수식어 꼬리 — 뗀 나머지가 항목에 걸릴 때만 뗀다. 예: "도수치료비용" → "도수치료" */
    var SUFFIX_WORDS = ["병원비", "진료비", "시술비", "수술비", "비용", "가격", "금액", "견적", "조회", "얼마",
      "이식", "수술", "시술", "치료", "검사"];
    function stripSuffix(tok) {
      for (var i = 0; i < SUFFIX_WORDS.length; i++) {
        var s = SUFFIX_WORDS[i];
        if (tok.length > s.length + 1 && tok.slice(-s.length) === s) {
          var stem = tok.slice(0, tok.length - s.length);
          if (itemLookup(stem).length) return stem;
        }
      }
      return null;
    }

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
          var k = [], len = [];
          for (var i = 0; i < d.hosp.length; i++) {
            var nk = norm(d.hosp[i][0]);
            var sk = nk.replace(/대학교/g, "대").replace(/의과대학/g, "").replace(/학교법인/g, "").replace(/재단법인/g, "");
            k.push({ nk: nk, sk: sk });
            len.push(sk.length);
          }
          d._k = k;
          d._len = len;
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
    /* 3자 이하 라틴 약어(CT 등)는 단어 경계 일치만 허용 — pharmacopuncture·cataract 안의 'ct' 오탐 방지 */
    function isShortLatin(tok) { return /^[a-z0-9]{2,3}$/.test(tok); }
    function itemLookup(tok) {
      var out = [], short = isShortLatin(tok);
      for (var i = 0; i < prep.length; i++) {
        var r = prep[i];
        if (short) {
          if (r.nkey.indexOf(tok) === 0 || r.words.indexOf(tok) >= 0) out.push([0, r]);
          continue;
        }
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
    // 붙여 쓴 "인천mri"·"MRI인천"·"강남mri"·"mri강남" → 지역 + 항목 토큰(나머지가 항목에 걸릴 때만).
    function regionSplit(nt) {
      var i, j, al, rest;
      for (i = 0; i < REG.length; i++) {
        for (j = 0; j < REG[i].aliases.length; j++) {
          al = REG[i].aliases[j];
          if (al.length < 2 || al.length >= nt.length) continue;
          rest = "";
          if (nt.indexOf(al) === 0) rest = nt.slice(al.length);
          else if (nt.lastIndexOf(al) === nt.length - al.length) rest = nt.slice(0, nt.length - al.length);
          if (rest.length >= 2 && itemLookup(rest).length) return { regs: [REG[i].name], sggus: [], rest: rest };
        }
      }
      for (i = 0; i < SG_ALIASES.length; i++) {
        al = SG_ALIASES[i];
        if (al.length < 2 || al.length >= nt.length) continue;
        rest = "";
        if (nt.indexOf(al) === 0) rest = nt.slice(al.length);
        else if (nt.lastIndexOf(al) === nt.length - al.length) rest = nt.slice(0, nt.length - al.length);
        if (rest.length >= 2 && itemLookup(rest).length) return { regs: [], sggus: SG_BY_ALIAS[al], rest: rest };
      }
      return null;
    }

    /* ── 찾기: 의료기관 ───────────────────────────────────── */
    function sgguLabel(H) {
      var sido = hosp.sido[H[1]], sg = hosp.sggu[H[2]];
      if (sg === sido || sg === sido + "시") return sg;
      if (sg.indexOf(sido) === 0) return sg.slice(sido.length);
      return sg;
    }
    function hospRegionText(H) {
      var sido = hosp.sido[H[1]], sggu = sgguLabel(H);
      if (sggu === sido || sggu === sido + "시") return sido;
      if (sggu.indexOf(sido) === 0) return sido + " " + sggu.slice(sido.length);
      return sido + " " + sggu;
    }
    var GENERIC_TOKENS = { "병원": 1, "의원": 1, "대학교": 1, "대학": 1, "학교": 1, "재단": 1, "법인": 1, "의료원": 1, "센터": 1, "클리닉": 1 };
    /* 병원명 약칭 — 토큰을 정규화한 이름 조각으로 바꿔 매칭한다(없는 약칭은 그대로 둔다). */
    function aliasToken(tok) { return has(HOSP_ALIAS, tok) ? HOSP_ALIAS[tok] : tok; }
    /* 순위: 완전 일치(0) → 접두 일치(1) → 전체 토큰 일치(2) → 짧은 이름 순. */
    function hospMatching(toks) {
      if (!hosp || !toks.length) return [];
      var mapped = toks.map(aliasToken);
      var onlyGeneric = true;
      for (var g = 0; g < mapped.length; g++) if (!has(GENERIC_TOKENS, mapped[g])) onlyGeneric = false;
      if (onlyGeneric) return [];
      var joined = mapped.join("");
      var out = [], H = hosp.hosp, K = hosp._k, LEN = hosp._len;
      for (var i = 0; i < H.length; i++) {
        var nk = K[i].nk, sk = K[i].sk, rank = 2;
        if (nk === joined || sk === joined) rank = 0;
        else if (nk.indexOf(joined) === 0 || sk.indexOf(joined) === 0) rank = 1;
        else {
          for (var t = 0; t < mapped.length; t++) {
            var tok = mapped[t];
            if (nk.indexOf(tok) < 0 && sk.indexOf(tok) < 0) { rank = -1; break; }
          }
        }
        if (rank >= 0) out.push([rank, i]);
      }
      out.sort(function (a, b) {
        if (a[0] !== b[0]) return a[0] - b[0];
        if (LEN[a[1]] !== LEN[b[1]]) return LEN[a[1]] - LEN[b[1]];
        return H[a[1]][0] < H[b[1]][0] ? -1 : (H[a[1]][0] > H[b[1]][0] ? 1 : a[1] - b[1]);
      });
      return out;
    }

    /* 입력 해석 — 지역(시·도) · 시군구 · 나머지 토큰(앞뒤 붙여쓴 수식어 제거). */
    function analyze(query) {
      var raw = String(query || "").trim().split(/\s+/);
      var regs = [], sggus = [], tokens = [], stops = [];
      function addReg(r) { if (regs.indexOf(r) < 0) regs.push(r); }
      function addSg(g) { if (sggus.indexOf(g) < 0) sggus.push(g); }
      for (var i = 0; i < raw.length; i++) {
        var nt = norm(raw[i]);
        if (!nt) continue;
        var rg = regionOf(nt);
        if (rg) { addReg(rg); continue; }
        var sgs = SG_BY_ALIAS[nt];
        if (sgs && sgs.length) { sgs.forEach(addSg); continue; }
        var sp = regionSplit(nt);
        if (sp) {
          sp.regs.forEach(addReg);
          sp.sggus.forEach(addSg);
          if (tokens.indexOf(sp.rest) < 0) tokens.push(sp.rest);
          continue;
        }
        if (has(STOP_WORDS, nt)) { stops.push(nt); continue; }
        var t = nt;
        if (!itemLookup(t).length) {
          var st = stripSuffix(t);
          if (st) t = st;
        }
        if (tokens.indexOf(t) < 0) tokens.push(t);
      }
      /* 시·도와 시군구가 서로 다른 시·도면 시군구는 버린다(예: "서울 해운대"). */
      if (regs.length && sggus.length) {
        sggus = sggus.filter(function (g) { return regs.indexOf(g.sido) >= 0; });
      }
      if (sggus.length) {
        sggus.sort(function (x, y) {
          var ix = regIndex(x.sido), iy = regIndex(y.sido);
          if (ix !== iy) return ix - iy;
          return x.sg < y.sg ? -1 : (x.sg > y.sg ? 1 : 0);
        });
        for (var s = 0; s < sggus.length; s++) addReg(sggus[s].sido);
      }
      /* 수식어만 입력했으면(예: "비용") 수식어를 그대로 검색어로 쓴다. */
      if (!tokens.length && stops.length) tokens = stops.slice();
      return { regs: regs, sggus: sggus, tokens: tokens };
    }

    /* 병원명+항목 조합 — 토큰을 '항목 토큰'과 '병원 토큰'으로 나눈다.
       예: "서울대병원 MRI" → 항목 [mri] · 병원 [서울대병원]. */
    function splitTokens(tokens) {
      var n = tokens.length;
      if (n < 2 || n > 6) return null;
      var best = null;
      for (var mask = 1; mask < (1 << n) - 1; mask++) {
        var A = [], B = [];
        for (var i = 0; i < n; i++) { if (mask & (1 << i)) A.push(tokens[i]); else B.push(tokens[i]); }
        var items = itemsMatching(A);
        if (!items.length) continue;
        var hres = hospMatching(B);
        if (!hres.length) continue;
        var score = A.length * 10000 + items.length;
        if (!best || score > best.score) best = { A: A, B: B, items: items, hospitals: hres, score: score };
      }
      return best;
    }
    function hospHasItem(hIdx, it) {
      var p = prepBySlug[it.slug];
      return !!(p && hosp.hosp[hIdx][4].indexOf(p.idx) >= 0);
    }
    function hospInSggu(sggus) {
      if (!hosp || !sggus.length) return [];
      var out = [], list = hosp.hosp;
      for (var i = 0; i < list.length && out.length < 5; i++) {
        var h = list[i], sd = hosp.sido[h[1]], lb = sgguLabel(h);
        for (var j = 0; j < sggus.length; j++) {
          if (sggus[j].sido === sd && sggus[j].sg === lb) { out.push([2, i]); break; }
        }
      }
      return out;
    }

    function buildResults(query) {
      var a = analyze(query);
      var tokens = a.tokens;
      var out = {
        combo: false, regs: a.regs, sggus: a.sggus, tokens: tokens, items: [], hospitals: [],
        hospCombo: null, moreItems: 0, moreHosp: 0, primary: "", total: 0,
        regionText: "", regionSido: "", regionSggu: "", noHospItem: ""
      };
      if (a.sggus.length) {
        var labs = a.sggus.map(function (g) { return g.sido + " " + g.sg; });
        out.regionText = labs.length <= 2 ? labs.join(" · ") : labs.slice(0, 2).join(" · ") + " 외 " + (labs.length - 2) + "곳";
        out.regionSido = a.sggus[0].sido;
        out.regionSggu = a.sggus[0].sg;
      } else if (a.regs.length) {
        out.regionText = a.regs.join(" · ");
        out.regionSido = a.regs[0];
      }
      var itemRes = tokens.length ? itemsMatching(tokens) : [];
      var hospRes = (hosp && tokens.length) ? hospMatching(tokens) : [];
      var split = (hosp && tokens.length >= 2 && !itemRes.length) ? splitTokens(tokens) : null;
      var chosen = null, hlist = [];
      if (split) {
        hlist = split.hospitals.slice();
        if (a.regs.length || a.sggus.length) {
          var filtered = hlist.filter(function (pair) {
            var H = hosp.hosp[pair[1]], sd = hosp.sido[H[1]], lb = sgguLabel(H);
            if (a.sggus.length) {
              for (var i = 0; i < a.sggus.length; i++) if (a.sggus[i].sido === sd && a.sggus[i].sg === lb) return true;
              return false;
            }
            return a.regs.indexOf(sd) >= 0;
          });
          if (filtered.length) hlist = filtered;
        }
        for (var hi = 0; hi < hlist.length && !chosen; hi++) {
          var hIdx = hlist[hi][1];
          var avail = split.items.filter(function (it) { return hospHasItem(hIdx, it); });
          if (avail.length) chosen = { idx: hIdx, H: hosp.hosp[hIdx], items: avail };
        }
      }
      if (chosen) {
        out.hospCombo = chosen;
        out.items = chosen.items.slice(0, 8);
        out.moreItems = Math.max(0, chosen.items.length - 8);
        out.hospitals = hlist.slice(0, 5);
        out.moreHosp = Math.max(0, hlist.length - 5);
        out.primary = "hospital";
      } else if (split && hlist.length) {
        /* 병원은 찾았지만 그 병원의 해당 항목 신고 자료가 없을 때 — 병원 결과를 보여 준다. */
        out.hospitals = hlist.slice(0, 5);
        out.moreHosp = Math.max(0, hlist.length - 5);
        out.noHospItem = tokens.length ? "선택한 병원에는 이 항목의 병원별 신고 자료가 없습니다. 병원을 눌러 조회 가능한 항목을 확인하세요." : "";
        out.primary = "hospital";
      } else if (itemRes.length) {
        out.items = itemRes.slice(0, 8);
        out.moreItems = Math.max(0, itemRes.length - 8);
        out.combo = a.regs.length > 0 || a.sggus.length > 0;
        out.primary = out.combo ? "combo" : "item";
      } else if (hospRes.length) {
        out.hospitals = hospRes.slice(0, 5);
        out.moreHosp = Math.max(0, hospRes.length - 5);
        out.primary = "hospital";
      } else if (a.sggus.length) {
        out.hospitals = hospInSggu(a.sggus);
        out.primary = "region";
      }
      out.total = out.items.length + out.regs.length + out.hospitals.length + out.moreItems;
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
      var joined = toks.join("");
      /* 짧은 라틴 약어(CT·snuh 등)는 우연한 글자 겹침으로 무관 항목을 추천하지 않는다. */
      if (out.length < 4 && (/[가-힣]/.test(joined) ? joined.length >= 2 : joined.length >= 4)) {
        var qb = bigrams(joined);
        var scored = [];
        for (var i = 0; i < prep.length; i++) {
          var kb = bigrams(prep[i].key + prep[i].nkey);
          var score = 0;
          for (var g in qb) if (has(qb, g) && has(kb, g)) score += qb[g];
          if (score >= 2) scored.push([score, i]);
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
    function addItemOpt(it, regionText, sido, sggu) {
      wire(optEl("a", it.name, regionText ? it.cat + " · " + regionText : it.cat, base + "items/" + it.slug + ".html"),
        { kind: "item", slug: it.slug, name: it.name, region: regionText || null,
          sido: sido || null, sggu: sggu || null });
    }
    function addRegionOpt(name) {
      wire(optEl("a", name, "지역별 진료비 비교", base ? base + "#compare" : "#compare"), { kind: "region", name: name });
    }
    function addSgguOpt(g) {
      wire(optEl("a", g.sido + " " + g.sg, "지역별 진료비 비교", base ? base + "#compare" : "#compare"),
        { kind: "region", name: g.sido });
    }
    function addHospComboOpt(idx, it) {
      var H = hosp.hosp[idx];
      wire(optEl("a", it.name, it.cat + " · " + H[0], base + "items/" + it.slug + ".html"),
        { kind: "hitem", slug: it.slug, name: it.name, q: H[0], sido: hosp.sido[H[1]] });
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
      } else if (res.hospCombo) {
        /* 병원명+항목 조합 — 해당 병원에서 조회 가능한 항목을 hitem 경로로 바로 연결한다. */
        var hc = res.hospCombo;
        addGroup("비급여 항목 · " + hc.H[0]);
        res.items.forEach(function (it) { addHospComboOpt(hc.idx, it); });
        if (res.moreItems) addNote("항목이 " + res.moreItems + "개 더 있습니다. 검색어를 좁혀 보세요.");
        if (res.hospitals.length > 1) {
          addGroup("의료기관" + (res.moreHosp ? " · " + (res.hospitals.length + res.moreHosp) + "곳 중 " + res.hospitals.length + "곳" : ""));
          res.hospitals.forEach(function (pair) { addHospitalOpt(pair[1]); });
        }
      } else {
        if (res.combo && res.items.length) {
          addGroup("비급여 항목 · " + res.regionText);
          res.items.forEach(function (it) { addItemOpt(it, res.regionText, res.regionSido, res.regionSggu); });
        } else if (res.items.length) {
          addGroup("비급여 항목");
          res.items.forEach(function (it) { addItemOpt(it, null, "", ""); });
        }
        if (res.moreItems) addNote("항목이 " + res.moreItems + "개 더 있습니다. 검색어를 좁혀 보세요.");
        if (res.sggus.length && !res.items.length) {
          addGroup("지역");
          res.sggus.forEach(function (g) { addSgguOpt(g); });
        } else if (res.regs.length) {
          addGroup(res.combo ? "지역 비교" : "지역");
          res.regs.forEach(function (rn) { addRegionOpt(rn); });
        }
        if (res.hospitals.length) {
          if (res.noHospItem) addNote(res.noHospItem);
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
        if (desc.region) {
          payload = desc.sggu ? { slug: desc.slug, sido: desc.sido, sggu: desc.sggu, result_type: "combo" }
                              : { slug: desc.slug, sido: desc.sido || desc.region, result_type: "combo" };
        } else {
          payload = { slug: desc.slug, result_type: "item" };
        }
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
