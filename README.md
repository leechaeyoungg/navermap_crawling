# naver_map_scrape.py

네이버 지도에서 고속도로 휴게소의 **메뉴**와 **입점 브랜드(음식)** 정보를 자동으로 크롤링하는 스크립트입니다.

## 동작 방식

1. 입력 CSV에서 `휴게소명` 컬럼을 읽어 검색 쿼리로 변환
   - `안성휴게소(서울)` → `안성휴게소 서울방향`
   - `덕평` → `덕평휴게소`
2. Selenium(Chrome)으로 네이버 지도에 접속하여 각 휴게소를 검색
3. 검색 결과 첫 번째 항목을 클릭한 뒤 **메뉴 탭**과 **내부시설 > 음식 탭**에서 데이터 수집
4. 수집한 메뉴와 브랜드명을 `메뉴_naver`, `브랜드명_naver` 컬럼에 추가하여 출력 CSV로 저장

## 사전 준비

- Python 3.9+
- Chrome 브라우저 설치
- ChromeDriver (selenium 4.x는 자동 관리)

## 설치

```bash
py -3.11 -m venv venv_sel
venv_sel\Scripts\activate        # Windows
pip install -r requirements.txt
```

핵심 의존성은 `selenium==4.40.0` 입니다.

## 실행

```bash
python naver_map_scrape.py --input data/입력파일.csv --output data/출력파일.csv
```

### 옵션

| 옵션 | 설명 | 기본값 |
|---|---|---|
| `--input` | 입력 CSV 경로 | `data/merged_dedup_filtered_plus_filled_with_truck_cleaned_manual.csv` |
| `--output` | 출력 CSV 경로 | `data/..._with_menu.csv` |
| `--headless` | 브라우저 창 없이 실행 | 미사용 (창 표시) |
| `--limit N` | 처리할 행 수 제한 | 전체 |

### 예시

```bash
# 앞 10개만 테스트
python naver_map_scrape.py --input data/input.csv --output data/output.csv --limit 10

# 헤드리스 모드로 전체 실행
python naver_map_scrape.py --headless
```

## 입력 CSV 형식

`휴게소명` 컬럼이 반드시 포함되어야 합니다.

```
휴게소명,...
안성휴게소(서울),...
덕평휴게소,...
```

## 출력

입력 CSV의 모든 컬럼을 유지하면서 아래 두 컬럼이 추가됩니다.

| 추가 컬럼 | 내용 | 예시 |
|---|---|---|
| `메뉴_naver` | 메뉴 항목 (쉼표 구분) | `우동,돈까스,비빔밥` |
| `브랜드명_naver` | 입점 음식 브랜드 (쉼표 구분) | `버거킹,파리바게뜨` |

## 프로젝트 구조

```
navermap_crawling/
├── naver_map_scrape.py      # 메인 크롤링 스크립트
├── requirements.txt         # Python 의존성
├── data/                    # 입출력 CSV 파일
└── venv_sel/                # Python 가상환경
```

## 참고 사항

- 네이버 지도 UI 변경 시 CSS 셀렉터/XPath 업데이트가 필요할 수 있습니다.
- 각 휴게소마다 페이지를 새로 로드하므로 전체 처리에 시간이 걸립니다.
- 결과는 행 단위로 즉시 파일에 기록되므로 중간에 중단해도 그때까지의 결과가 보존됩니다.
