#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse
import csv
import re
import sys
import time
from typing import List, Optional, Tuple, Set

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

NAVER_MAP_URL = "https://map.naver.com/p?c=15.00,0,0,0,dh"


def normalize_query(rest_area_name: str) -> str:
    """휴게소명을 검색 쿼리로 정규화"""
    name = rest_area_name.strip()
    match = re.match(r"^(?P<base>[^()]+)\((?P<direction>[^()]+)\)$", name)
    if match:
        base = match.group("base").strip()
        direction = match.group("direction").strip()
        if base.endswith("휴게소"):
            base = base[:-3].strip()
        return f"{base}휴게소 {direction}방향"
    if not name.endswith("휴게소"):
        return f"{name}휴게소"
    return name


def build_query_variants(query: str) -> List[str]:
    """
    1차: 방향 포함 검색
    2차: 실패 시 기본 휴게소명만으로 재검색
    예) '황전휴게소 완주방향' -> ['황전휴게소 완주방향', '황전휴게소']
    """
    variants = [query]

    m = re.search(r"^(.*?휴게소)\s+\S+방향$", query)
    if m:
        base_query = m.group(1).strip()
        if base_query and base_query not in variants:
            variants.append(base_query)

    return variants


def switch_to_frame(driver, frame_id: str, timeout: int = 5) -> bool:
    """iframe으로 전환 (searchIframe용)"""
    driver.switch_to.default_content()
    try:
        WebDriverWait(driver, timeout).until(
            EC.frame_to_be_available_and_switch_to_it((By.ID, frame_id))
        )
        return True
    except Exception:
        try:
            WebDriverWait(driver, timeout).until(
                EC.frame_to_be_available_and_switch_to_it((By.NAME, frame_id))
            )
            return True
        except Exception:
            return False


def wait_and_switch_to_entry_frame(driver, timeout: int = 15) -> bool:
    """
    entryIframe이 실제 place 상세 src를 가진 상태가 될 때까지 기다린 뒤 전환
    """
    try:
        driver.switch_to.default_content()

        WebDriverWait(driver, timeout).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "iframe#entryIframe"))
        )

        WebDriverWait(driver, timeout).until(
            lambda d: "/place/" in (
                d.find_element(By.CSS_SELECTOR, "iframe#entryIframe").get_attribute("src") or ""
            )
        )

        frame_el = driver.find_element(By.CSS_SELECTOR, "iframe#entryIframe")
        driver.switch_to.frame(frame_el)

        WebDriverWait(driver, timeout).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "body"))
        )
        return True

    except Exception:
        # 재시도 1회
        try:
            driver.switch_to.default_content()
            time.sleep(1)
            frame_el = WebDriverWait(driver, 5).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, "iframe#entryIframe"))
            )
            driver.switch_to.frame(frame_el)
            WebDriverWait(driver, 5).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, "body"))
            )
            return True
        except Exception:
            return False


def parse_query_parts(query: str) -> Tuple[str, str]:
    """
    query를 base / direction 으로 분리
    예) '횡성휴게소 인천방향' -> ('횡성휴게소', '인천방향')
    """
    m = re.match(r"^(.*?휴게소)(?:\s+(\S+방향))?$", query)
    if m:
        base = (m.group(1) or "").strip()
        direction = (m.group(2) or "").strip()
        return base, direction
    return query.strip(), ""


def choose_target_from_results(items, query: str):
    """
    검색 결과에서 '고속도로휴게소' 본체 카드만 후보로 수집
    - 방향명 후보가 맞는 경우 우선
    - 방향명이 없으면 본체 후보 중 첫 번째 선택
    """
    base, direction = parse_query_parts(query)
    base_stem = base.replace("휴게소", "").replace(" ", "")
    direction_cmp = direction.replace(" ", "")

    candidates = []

    for item in items:
        try:
            name = item.find_element(By.CSS_SELECTOR, "span.YwYLL").text.strip()
            category = item.find_element(By.CSS_SELECTOR, "span.YzBgS").text.strip()
            link = item.find_element(By.CSS_SELECTOR, "a.U70Fj.k4f_J")
        except Exception:
            continue

        if category != "고속도로휴게소":
            continue

        name_cmp = name.replace(" ", "")
        score = 0

        if base_stem and base_stem in name_cmp:
            score += 3
        if "휴게소" in name:
            score += 1
        if direction_cmp and direction_cmp in name_cmp:
            score += 5

        candidates.append((score, name, link, name_cmp))

    if not candidates:
        return None, None, None

    # 방향명까지 일치하는 후보 우선
    if direction_cmp:
        direction_candidates = [c for c in candidates if direction_cmp in c[3]]
        if direction_candidates:
            direction_candidates.sort(key=lambda x: x[0], reverse=True)
            _, target_name, target_link, _ = direction_candidates[0]
            return target_link, target_name, "direction_match"

    # 방향명 일치 후보가 없으면 본체 후보 중 첫 번째(점수순) 선택
    candidates.sort(key=lambda x: x[0], reverse=True)
    _, target_name, target_link, _ = candidates[0]
    return target_link, target_name, "base_fallback"


def search_and_click(driver, query: str) -> bool:
    """
    검색 후 휴게소 본체 결과를 클릭하고 entryIframe으로 진입
    """
    for idx, current_query in enumerate(build_query_variants(query), start=1):
        if idx == 1:
            print(f"[LOG] 검색: {current_query}")
        else:
            print(f"[LOG] 검색 재시도: {current_query}")

        driver.switch_to.default_content()

        try:
            search_input = WebDriverWait(driver, 8).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, "input.input_search"))
            )
            search_input.clear()
            search_input.send_keys(current_query)
            search_input.send_keys(Keys.ENTER)
        except Exception as e:
            print(f"[LOG] 검색 입력 실패: {e}")
            continue

        if not switch_to_frame(driver, "searchIframe", timeout=10):
            print("[LOG] searchIframe 전환 실패")
            continue

        try:
            WebDriverWait(driver, 10).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, "li.VLTHu"))
            )

            items = driver.find_elements(By.CSS_SELECTOR, "li.VLTHu")
            target_link, target_name, reason = choose_target_from_results(items, current_query)

            if target_link is None:
                print("[LOG] 검색 결과에서 조건에 맞는 고속도로휴게소를 찾지 못함")
                driver.switch_to.default_content()
                continue

            if reason == "base_fallback":
                print(f"[LOG] 방향 일치 후보 미검출, 본체 후보 우선 선택: {target_name}")
            else:
                print(f"[LOG] 클릭: {target_name}")

            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", target_link)
            time.sleep(0.2)
            driver.execute_script("arguments[0].click();", target_link)

            if wait_and_switch_to_entry_frame(driver, timeout=15):
                return True

            print("[LOG] entryIframe 전환 실패")
            driver.switch_to.default_content()

        except Exception as e:
            print(f"[LOG] 검색 결과 클릭 실패: {e}")
            driver.switch_to.default_content()
            continue

    return False


def click_expand_buttons(driver, max_clicks: int = 10):
    """
    '펼쳐서 더보기' 버튼 반복 클릭
    """
    for _ in range(max_clicks):
        clicked = False
        try:
            spans = driver.find_elements(
                By.XPATH,
                "//span[contains(normalize-space(.), '펼쳐서 더보기')]"
            )
            for span in spans:
                try:
                    btn = span.find_element(By.XPATH, "./ancestor::a[1]")
                    if btn.is_displayed():
                        driver.execute_script("arguments[0].click();", btn)
                        time.sleep(0.3)
                        clicked = True
                        break
                except Exception:
                    try:
                        if span.is_displayed():
                            driver.execute_script("arguments[0].click();", span)
                            time.sleep(0.3)
                            clicked = True
                            break
                    except Exception:
                        pass
        except Exception:
            pass

        if not clicked:
            break


def collect_texts(driver, selectors: List[str]) -> List[str]:
    seen: Set[str] = set()
    results: List[str] = []

    for selector in selectors:
        try:
            elems = driver.find_elements(By.CSS_SELECTOR, selector)
            for elem in elems:
                text = (elem.text or "").strip()
                if text and text not in seen:
                    seen.add(text)
                    results.append(text)
        except Exception:
            pass

    return results


def extract_menu(driver) -> List[str]:
    """
    메뉴 추출
    1) 메뉴 탭이 있으면 먼저 클릭
    2) 메뉴 탭이 없으면 스크롤하여 메뉴 섹션 탐색
    3) 펼쳐서 더보기 클릭
    4) bXGCq / A_cdD 유형 모두 수집
    """
    driver.switch_to.default_content()
    if not wait_and_switch_to_entry_frame(driver, timeout=10):
        return []

    menu_clicked = False

    # 1) 메뉴 탭 우선 시도
    try:
        menu_tabs = driver.find_elements(
            By.XPATH,
            "//span[normalize-space(.)='메뉴']"
        )
        for tab in menu_tabs:
            try:
                if tab.is_displayed():
                    driver.execute_script("arguments[0].click();", tab)
                    time.sleep(0.5)
                    menu_clicked = True
                    break
            except Exception:
                pass
    except Exception:
        pass

    # 2) 메뉴 탭이 없거나 클릭 실패 시 메뉴 섹션 헤더로 이동
    if not menu_clicked:
        try:
            menu_headers = driver.find_elements(
                By.XPATH,
                "//div[contains(@class,'place_section_header_title') and contains(., '메뉴')]"
            )
            if menu_headers:
                driver.execute_script("arguments[0].scrollIntoView({block:'center'});", menu_headers[0])
                time.sleep(0.5)
                menu_clicked = True
        except Exception:
            pass

    # 3) 그래도 못 찾으면 아래로 스크롤하며 로딩 유도
    if not menu_clicked:
        try:
            for _ in range(6):
                driver.execute_script("window.scrollBy(0, 700);")
                time.sleep(0.25)
        except Exception:
            pass

    # 4) 더보기 버튼 클릭
    click_expand_buttons(driver, max_clicks=10)

    # 5) 메뉴명 수집 (두 유형 대응)
    menu_items = collect_texts(
        driver,
        [
            "li.XrYhw span.bXGCq",   # 강천산/죽전 유형
            "span.A_cdD",            # 횡성/강릉 일부 유형
        ]
    )

    print(f"[LOG] 메뉴: {len(menu_items)}개")
    return menu_items


def extract_brands(driver) -> List[str]:
    """
    브랜드 추출
    - 내부시설 탭이 있고
    - 그 안에 음식 탭이 있는 경우에만 수집
    - 음식 탭이 없으면 빈 값 반환
    """
    driver.switch_to.default_content()
    if not wait_and_switch_to_entry_frame(driver, timeout=10):
        return []

    names: List[str] = []
    seen: Set[str] = set()

    try:
        # 1) 내부시설 탭 클릭
        facility_tabs = driver.find_elements(
            By.XPATH,
            "//span[normalize-space(.)='내부시설' or normalize-space(.)='내부 시설']"
        )
        if not facility_tabs:
            print("[LOG] 브랜드: 0개")
            return []

        driver.execute_script("arguments[0].click();", facility_tabs[0])
        time.sleep(0.5)

        # 2) 음식 탭이 있는 경우에만 진행
        food_tabs = driver.find_elements(
            By.XPATH,
            "//span[normalize-space(.)='음식']"
        )
        if not food_tabs:
            print("[LOG] 브랜드: 0개")
            return []

        driver.execute_script("arguments[0].click();", food_tabs[0])
        time.sleep(0.5)

        # 3) 더보기 버튼 클릭
        click_expand_buttons(driver, max_clicks=5)

        # 4) 브랜드명 수집
        brand_elems = driver.find_elements(By.CSS_SELECTOR, "span.YhYGw")
        for elem in brand_elems:
            text = (elem.text or "").strip()
            if text and text not in seen:
                seen.add(text)
                names.append(text)

    except Exception:
        pass

    print(f"[LOG] 브랜드: {len(names)}개")
    return names


def run(input_path: str, output_path: str, headless: bool, limit: Optional[int]):
    with open(input_path, newline="", encoding="utf-8-sig") as infile, \
         open(output_path, "w", newline="", encoding="utf-8-sig") as outfile:

        reader = csv.DictReader(infile)
        if not reader.fieldnames:
            raise RuntimeError("CSV 파일에 컬럼이 없습니다.")

        fieldnames = list(reader.fieldnames)
        if "메뉴_naver" not in fieldnames:
            fieldnames.append("메뉴_naver")
        if "브랜드명_naver" not in fieldnames:
            fieldnames.append("브랜드명_naver")

        writer = csv.DictWriter(outfile, fieldnames=fieldnames)
        writer.writeheader()

        options = Options()
        if headless:
            options.add_argument("--headless=new")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--disable-gpu")
        options.add_argument("--disable-extensions")
        options.add_argument("--disable-infobars")
        options.add_argument("--disable-notifications")
        options.add_argument("--blink-settings=imagesEnabled=false")
        options.add_argument("--window-size=1920,1080")
        options.page_load_strategy = "eager"

        driver = webdriver.Chrome(options=options)
        driver.implicitly_wait(2)

        try:
            driver.get(NAVER_MAP_URL)
            time.sleep(2)

            for idx, row in enumerate(reader, start=1):
                if limit and idx > limit:
                    break

                rest_name = row.get("휴게소명") or row.get("\ufeff휴게소명") or ""
                query = normalize_query(rest_name)
                print(f"\n[{idx}] {rest_name}")

                if not query:
                    writer.writerow(row)
                    continue

                try:
                    driver.get(NAVER_MAP_URL)
                    time.sleep(1.5)

                    if not search_and_click(driver, query):
                        writer.writerow(row)
                        outfile.flush()
                        continue

                    menu = extract_menu(driver)
                    brands = extract_brands(driver)

                    if menu:
                        row["메뉴_naver"] = ",".join(menu)

                    if brands:
                        row["브랜드명_naver"] = ",".join(brands)

                except Exception as e:
                    print(f"[LOG] 오류: {e}")

                writer.writerow(row)
                outfile.flush()

        finally:
            driver.quit()


def main():
    parser = argparse.ArgumentParser(description="네이버 지도에서 휴게소 메뉴 크롤링")
    parser.add_argument(
        "--input",
        default=r"C:\Users\이채영\Downloads\도로공사_추천시스템\code\navermap_crawling\data\merged_dedup_filtered_plus_filled_with_truck_cleaned_manual.csv",
        help="입력 CSV 경로",
    )
    parser.add_argument(
        "--output",
        default=r"C:\Users\이채영\Downloads\도로공사_추천시스템\code\navermap_crawling\data\merged_dedup_filtered_plus_filled_with_truck_cleaned_manual_with_menu_test_edit2.csv",
        help="출력 CSV 경로",
    )
    parser.add_argument("--headless", action="store_true", help="헤드리스 모드")
    parser.add_argument("--limit", type=int, help="처리할 행 수 제한")

    args = parser.parse_args()
    run(args.input, args.output, args.headless, args.limit)


if __name__ == "__main__":
    sys.exit(main())