# 유통산업부 공동취재데스크 · 실제 공개 API 연동 패키지

**상태: 연동 코드·자동 갱신·배포 워크플로·검증 테스트 작성 완료.**
**실제 API 인증/서버 배포는 아직 시작되지 않았음.** 이 파일을 받은 사람의 NAVER API HUB / 공공데이터포털 / KAMIS 키와 GitHub 저장소 접근 권한이 없기 때문입니다. API 인증키와 배포 계정을 이 채팅에 올리지 마세요.

## 갖춘 기능

- **NAVER API HUB** 공식 뉴스 검색 연결 (`NAVER_HUB_CLIENT_ID` / `NAVER_HUB_CLIENT_SECRET`). 검색 결과는 네이버 **유통 섹션 101/310 자체와 별도**로 표시. 공식 서비스 이관에 대응. 2026년에 기존 개발자센터에서 *이미 발급받은* 키가 있으면 `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET`로 유예기간 동안 사용 가능.
- **네이버 경제 > 유통 (101/310)** 원문 바로가기. 해당 섹션에 한정된 공개 검색 API는 확인되지 않았으므로 **검색 결과를 섹션 기사라고 표기하지 않음**. 직접 페이지 수집은 이용조건 검토 후 `NAVER_SECTION_FETCH=1`로 별도 활성화 가능(기본 OFF).
- **[단독]/[특종] 표시 별도 목록**, 중복 기사 URL 제거. '최초 보도'는 확인된 사실이 아니며 제목 표기만 반영.
- **관세청 공식 API** `관세청_품목별 수출입실적(GW)`에서 HS 3304, HS 1905, HS 0901 월간 수출금액(F​​OB·USD)과 **같은 HS·같은 월의 전년 대비**를 수집. `DATA_GO_KR_SERVICE_KEY` 필요. 국가별·전체 화장품 산업 수출액으로 무단 확대 해석 금지. 공식 API: https://www.data.go.kr/data/15101609/openapi.do
- **aT KAMIS 공식 API**에서 서울 당근/토마토/김의 도매·소매 가격 및 동일 행의 전년·평년 가격을 조회. `KAMIS_CERT_KEY` + `KAMIS_CERT_ID` 필요. 동일 단위/품질 내 값만 비교. 공식 API: https://www.kamis.or.kr/customer/reference/openapi_list.do?action=detail&boardno=1
- **오전 보고 후보**: KST 전날 18:00~당일 07:55, 네이버 **제공 시각**을 기준으로 제목 1차 분류. 원문 검증·최초 보도 확인·후속 질문은 기자가 수행. 기존 ChatGPT 08시 기사 브리핑과 **별개**임.
- **자동 수집/배포**: GitHub Actions에서 2시간마다 수집 + 평일 KST 07:58 수집을 추가. 갱신 파일 `public_feed.json` → GitHub Pages 배포. 브라우저에서 약 20분 간격으로 새 데이터 확인. GitHub Actions 스케줄은 지연 가능(실제 08시 완료 보장 X).
- 데이터 결측, API 인증 실패, 시각 불명확, 통계 기준 확인 불가 시 **임의 수치·기사를 만들지 않고 출처별 오류 상태로 표시**.

## ① 실제로 자동 업데이트 사이트 열기 (GitHub Pages)

1. GitHub에 새 저장소를 만들고 이 압축파일의 내용을 **그대로 최상위 경로**에 업로드. **내부 보도계획/엠바고/취재원 개인 연락처는 절대로 업로드 금지**. GitHub Pages는 저장소가 private이어도 게시 웹사이트는 공개될 수 있음.
2. GitHub **Settings → Secrets and variables → Actions → New repository secret** 에 `NAVER_HUB_CLIENT_ID`, `NAVER_HUB_CLIENT_SECRET`, `DATA_GO_KR_SERVICE_KEY`, `KAMIS_CERT_KEY`, `KAMIS_CERT_ID` 입력. 실제 발급받은 키만 등록. 키 값은 `public_feed.json`에 저장되지 않음.
3. GitHub **Settings → Pages → Build and deployment → Source: GitHub Actions** 선택. 저장소 권한에서 Actions의 읽기/쓰기 권한과 Pages 배포 허용을 확인.
4. GitHub **Actions → Update and publish public retail desk → Run workflow** 클릭. 첫 실행이 성공하면 **Settings → Pages**에 사이트 주소가 표시됨. 이후 추가 조작 없이 2시간마다 실행하도록 스케줄됨. 화면에 **각 출처 ok/partial/needs_key/error**가 표시되는지 확인.

> NAVER API HUB 발급: https://console.ncloud.com/ → NAVER API HUB 이용 신청/애플리케이션 생성. 공식 안내: https://api.ncloud-docs.com/docs/naver-api-hub-search-news
>
> 공공데이터포털 관세청: https://www.data.go.kr/data/15101609/openapi.do (활용 신청/키)
>
> KAMIS: https://www.kamis.or.kr/customer/reference/openapi_list.do (인증키/ID)

## ② 수집기를 로컬에서 실행·검증

```bash
python3 -m pip install -r requirements.txt
python3 -m unittest discover -s tests -v
# 환경변수는 OS/CI에 넣고, 비밀키를 파일에 기록하지 마세요.
python3 collector.py --output public_feed.json
python3 -m http.server 8000
# http://localhost:8000 열기
```

실제 네트워크 연결 및 API 키 없이 테스트하면 결과는 0건이고 `source_status`에 `needs_key`가 남습니다. 통계는 공식 API가 새로운 숫자를 공표할 때만 달라지며 2시간마다 원자료 자체가 갱신되는 것은 아닙니다.

## ③ 보안 경계: 공개 뉴스 vs 미공개 취재 자료

현재 GitHub Pages 버전은 **공개 뉴스/공공통계 데이터 전용**입니다. 내부 취재 계획, 엠바고, 개인 연락처, 회의자료를 이 저장소, GitHub Actions 로그, `public_feed.json`에 넣지 마세요. `index.html`의 샘플 보드/계정은 브라우저 안의 체험 데이터이며 팀 공유 저장소가 아닙니다.

옵션인 `supabase_schema.sql`은 승인된 팀원만 내부 자료를 읽도록 RLS를 켠 별도 Supabase 프로젝트의 시작점입니다. 반드시 사내 보안 정책·계정 권한을 검토한 뒤 **접근 제어된 비공개 호스팅**에서만 `config.example.js`를 `config.js`로 바꾸어 사용하세요. `config.js`와 서비스키를 GitHub Pages에 배포하지 않도록 워크플로에 제한되어 있습니다.

## 운영 시 주의할 점

- Naver API HUB 뉴스 검색의 `pubDate`는 원문 최초 발행시각이 아니라 **네이버에 제공된 시간**일 수 있습니다. 사이트는 이를 명시합니다.
- NAVER API HUB 및 콘텐츠 제공자의 이용조건(표시·정렬·저장기간, 전재 금지 등)은 담당자 확인 필요. 수집기는 최근 **4일**의 뉴스 메타데이터만 유지하며 기사 전문을 복제하지 않습니다.
- `stats`는 관세청 HS 코드 범위/FOB·CIF, KAMIS 도매·소매/등급/단위를 엄격히 구분합니다. `전년비`가 비교 불가능하면 공란으로 둡니다.
- 네이버 섹션 크롤링은 기본 해제. HTML 수집을 켜려면 네이버 이용조건과 robots 정책을 직접 확인해야 하며 사이트 구조 변경에 따라 실패할 수 있습니다.
- GitHub Actions가 07:58에 시작하더라도 네트워크·대기·배포 지연이 있을 수 있으니 **08시 보고의 최종 확인은 ChatGPT 브리핑 및 직접 원자료 확인으로 보완**하세요.
