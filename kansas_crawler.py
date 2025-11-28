import json
import os
import time
import re
from pathlib import Path
from bs4 import BeautifulSoup

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import (
    TimeoutException, NoSuchElementException, StaleElementReferenceException,
)

try:
    from twocaptcha import TwoCaptcha
    HAS_2CAPTCHA = True
except ImportError:
    HAS_2CAPTCHA = False
    print("Warning: 2captcha not installed. Install with: pip install 2captcha-python")


BASE_URL = "https://www.sos.ks.gov"
SEARCH_URL = "https://www.sos.ks.gov/eforms/BusinessEntity/Search.aspx"
OUTPUT_DIR = Path("kansas_output")
KEYWORDS = ["AA", "AAB", "AAC"]
TWOCAPTCHA_API_KEY = None


def init_driver(headless: bool = False):
    chrome_options = Options()
    if headless:
        chrome_options.add_argument("--headless=new")
    chrome_options.add_argument("--start-maximized")
    # optional: avoid detection
    chrome_options.add_argument("--disable-blink-features=AutomationControlled")
    driver = webdriver.Chrome(options=chrome_options)
    driver.implicitly_wait(5)
    return driver


def wait_for_page(driver, timeout=20):
    WebDriverWait(driver, timeout).until(
        lambda d: d.execute_script("return document.readyState") == "complete"
    )


def wait_for_overlay_to_disappear(driver, timeout=10):
    """Wait for potential fixed-position overlays (cookie banners, loaders) to disappear."""
    try:
        WebDriverWait(driver, timeout).until(
            EC.invisibility_of_element_located((By.CSS_SELECTOR, "div[style*='position: fixed']"))
        )
    except TimeoutException:
        # Not fatal — proceed
        pass
    time.sleep(1)


def get_recaptcha_sitekey(driver):
    """Try to find a sitekey in page or in iframes."""
    # look for elements with data-sitekey
    try:
        el = driver.find_element(By.CSS_SELECTOR, "[data-sitekey]")
        return el.get_attribute("data-sitekey")
    except Exception:
        # search in iframes (common)
        try:
            frames = driver.find_elements(By.TAG_NAME, "iframe")
            for f in frames:
                try:
                    driver.switch_to.frame(f)
                    try:
                        el = driver.find_element(By.CSS_SELECTOR, "[data-sitekey]")
                        sitekey = el.get_attribute("data-sitekey")
                        driver.switch_to.default_content()
                        return sitekey
                    except Exception:
                        pass
                finally:
                    driver.switch_to.default_content()
        except Exception:
            pass
    return None


def _ensure_g_recaptcha_response_element(driver):
    """Ensure a textarea#'g-recaptcha-response' exists (in page DOM) for injecting tokens."""
    try:
        driver.execute_script("""
            if (!document.getElementById('g-recaptcha-response')) {
                var textarea = document.createElement('textarea');
                textarea.id = 'g-recaptcha-response';
                textarea.name = 'g-recaptcha-response';
                textarea.style.display = 'none';
                document.body.appendChild(textarea);
            }
        """)
        return True
    except Exception as e:
        print(f"Could not create g-recaptcha-response element: {e}")
        return False


def solve_recaptcha_with_2captcha(driver, api_key, timeout=120):
    """Solve reCAPTCHA using 2captcha service and inject token."""
    if not HAS_2CAPTCHA or not api_key:
        return False

    sitekey = get_recaptcha_sitekey(driver)
    if not sitekey:
        print("Could not find reCAPTCHA sitekey.")
        return False

    pageurl = driver.current_url
    try:
        print("Sending CAPTCHA to 2captcha...")
        solver = TwoCaptcha(api_key)
        # some wrap in try/except because network issues may happen
        res = solver.recaptcha(sitekey=sitekey, pageurl=pageurl, invisible=1)
        # TwoCaptcha usually returns dict with 'code'
        token = res.get('code') or res
        if not token:
            print("2captcha returned no token.")
            return False

        # ensure the textarea exists
        _ensure_g_recaptcha_response_element(driver)

        # inject token and trigger callbacks if possible
        driver.execute_script(f"""
            var el = document.getElementById('g-recaptcha-response');
            if (el) el.innerHTML = '{token}';
            // trigger events and callbacks that many sites use
            var ev = document.createEvent('HTMLEvents');
            ev.initEvent('change', true, true);
            if (el) el.dispatchEvent(ev);
            if (typeof grecaptcha !== 'undefined' && grecaptcha.getResponse) {{
                // nothing to do; token is present
            }}
        """)
        time.sleep(2)
        return True
    except Exception as e:
        print(f"Error solving CAPTCHA via 2captcha: {e}")
        return False


def solve_recaptcha_manual_or_checkbox(driver):
    """Try to click the visible reCAPTCHA checkbox; if that fails, pause for manual solving."""
    try:
        # find recaptcha iframe
        iframe = WebDriverWait(driver, 5).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "iframe[src*='recaptcha']"))
        )
        driver.switch_to.frame(iframe)
        checkbox = WebDriverWait(driver, 5).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, ".recaptcha-checkbox-border"))
        )
        print("Clicking reCAPTCHA checkbox...")
        checkbox.click()
        driver.switch_to.default_content()
        # give time for verification to complete (may trigger challenge)
        time.sleep(3)
        return True
    except Exception as e:
        print(f"Checkbox click failed: {e}")
        # fallback: ask user to solve manually in the opened browser
        input("Please solve the CAPTCHA manually in the browser, then press ENTER here...")
        return True


def open_search_page(driver):
    driver.get(SEARCH_URL)
    wait_for_page(driver)
    time.sleep(2)


def enter_keyword(driver, keyword: str):
    try:
        search_box = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.ID, "MainContent_txtSearchEntityName"))
        )
        search_box.clear()
        search_box.send_keys(keyword)
        print(f"Entered keyword: {keyword}")
    except TimeoutException:
        print("Search box not found on page.")


def handle_captcha_and_search(driver, api_key=None):
    """Handle CAPTCHA solving and then click Search."""
    print("\nHandling CAPTCHA...")

    if api_key and solve_recaptcha_with_2captcha(driver, api_key):
        print("CAPTCHA solved via 2captcha.")
    else:
        print("Attempting checkbox/manual solve...")
        solve_recaptcha_manual_or_checkbox(driver)

    print("Waiting for overlays and ready state...")
    wait_for_overlay_to_disappear(driver)
    wait_for_page(driver)

    try:
        # prefer to click via JS (bypass overlays)
        search_button = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "MainContent_btnSearchEntity"))
        )
        driver.execute_script("arguments[0].click();", search_button)
    except Exception as e:
        print(f"Could not click search button: {e}")
        try:
            search_button.click()
        except Exception as e2:
            print(f"Fallback click failed: {e2}")
            raise

    # wait for results to load (adjust selector to some element that appears with results)
    time.sleep(2)
    wait_for_page(driver)
    time.sleep(2)


def find_results_table(driver):
    """Try multiple heuristics to find the main results table."""
    # 1) Known ID/class (if you know it, plug it here)
    candidates = []
    try:
        # common pattern: results area contains links to entity details; search for table with anchor links
        tables = driver.find_elements(By.TAG_NAME, "table")
        for t in tables:
            try:
                rows = t.find_elements(By.TAG_NAME, "tr")
                # count rows with anchors
                anchors = t.find_elements(By.TAG_NAME, "a")
                if len(rows) > 1 and len(anchors) > 0:
                    candidates.append(t)
            except StaleElementReferenceException:
                continue
    except Exception:
        pass

    if candidates:
        # pick the largest candidate (most rows)
        candidates.sort(key=lambda tbl: len(tbl.find_elements(By.TAG_NAME, "tr")), reverse=True)
        return candidates[0]

    return None


def get_result_rows(driver):
    """Get all rows (excluding header) from the results table. Returns row elements or empty list."""
    try:
        # wait for any table to appear
        WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.TAG_NAME, "table")))
        table = find_results_table(driver)
        if not table:
            print("No suitable results table found.")
            return []

        rows = table.find_elements(By.TAG_NAME, "tr")
        if len(rows) <= 1:
            return []
        # skip header row
        return rows[1:]
    except Exception as e:
        print(f"Error getting result rows: {e}")
        return []


def collect_detail_links_from_rows(rows):
    """Given table rows, return list of (href or javascript link, text) to open."""
    links = []
    for r in rows:
        try:
            a = r.find_element(By.TAG_NAME, "a")
            href = a.get_attribute("href")
            # if href is javascript:..., store element reference as fallback
            links.append((href, a.text, a))
        except Exception:
            # no anchor in this row; skip
            continue
    return links


def open_link_in_new_window(driver, href, anchor_element=None):
    """Open a link. If href exists, open via JS window.open; otherwise try clicking anchor."""
    original = driver.current_window_handle
    try:
        if href and href.strip().lower().startswith("http"):
            driver.execute_script(f"window.open('{href}', '_blank');")
        elif href and href.strip().lower().startswith("javascript"):
            # execute the javascript call directly on the page
            driver.execute_script(href)
        elif anchor_element:
            driver.execute_script("arguments[0].click();", anchor_element)
        else:
            return False

        # switch to newly opened window if any
        WebDriverWait(driver, 5).until(lambda d: len(d.window_handles) > 1)
        for win in driver.window_handles:
            if win != original:
                driver.switch_to.window(win)
                break
        wait_for_page(driver)
        return True
    except Exception as e:
        print(f"Failed to open link: {e}")
        # try to stay in original window
        try:
            driver.switch_to.window(original)
        except:
            pass
        return False


def click_row_to_open_detail(driver, row_element):
    """Click on a row by clicking its anchor or returning False."""
    try:
        try:
            a = row_element.find_element(By.TAG_NAME, "a")
            href = a.get_attribute("href")
            return open_link_in_new_window(driver, href, anchor_element=a)
        except NoSuchElementException:
            # fallback: click first cell
            cells = row_element.find_elements(By.TAG_NAME, "td")
            if cells:
                driver.execute_script("arguments[0].click();", cells[0])
                wait_for_page(driver)
                return True
            return False
    except Exception as e:
        print(f"Error clicking row: {e}")
        return False


def extract_data_from_html(html_content: str, index: int) -> dict:
    """Parse HTML and extract business data (best-effort)."""
    data = {
        "business_id": "",
        "business_name": "",
        "type": "",
        "formation_date": "",
        "jurisdiction": "",
        "status": "",
        "principal_office_address": "",
        "registered_office_address": "",
        "resident_agent": "",
        "last_reporting_year": "",
        "next_report_due_date": "",
        "forfeiture_date": "",
    }

    try:
        soup = BeautifulSoup(html_content, 'html.parser')
        text_content = soup.get_text(separator="\n")
        patterns = {
            "business_id": r"Business\s+ID[:\s]+([^\n]+?)(?=\n|$)",
            "business_name": r"(?:Business|Entity)\s+Name[:\s]+([^\n]+?)(?=\n|$)",
            "type": r"Entity\s+Type[:\s]+([^\n]+?)(?=\n|$)",
            "formation_date": r"Formation\s+Date[:\s]+([^\n]+?)(?=\n|$)",
            "jurisdiction": r"Jurisdiction[:\s]+([^\n]+?)(?=\n|$)",
            "status": r"Status[:\s]+([^\n]+?)(?=\n|$)",
            "resident_agent": r"Resident\s+Agent[:\s]+([^\n]+?)(?=\n|$)",
        }
        for key, pattern in patterns.items():
            match = re.search(pattern, text_content, re.IGNORECASE | re.MULTILINE)
            if match:
                value = match.group(1).strip()
                value = re.sub(r'\s+', ' ', value)
                data[key] = value[:500]  # allow more characters
    except Exception as e:
        print(f"Error extracting HTML data: {e}")

    return data


def save_json(data: dict, keyword: str, index: int):
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    filename = OUTPUT_DIR / f"{keyword}_{index:03d}.json"
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    print(f"✓ Saved JSON: {filename}")


def save_html_source(content: str, keyword: str, index: int):
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    filename = OUTPUT_DIR / f"{keyword}_raw_{index:03d}.html"
    with open(filename, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"✓ Saved HTML: {filename}")


def process_saved_html_files(keyword: str):
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    pattern = f"{keyword}_raw_*.html"
    html_files = sorted(OUTPUT_DIR.glob(pattern))
    print(f"\nProcessing {len(html_files)} HTML files for '{keyword}'...")
    for idx, html_file in enumerate(html_files, start=1):
        try:
            with open(html_file, 'r', encoding='utf-8') as f:
                html_content = f.read()
            data = extract_data_from_html(html_content, idx)
            save_json(data, keyword, idx)
            html_file.unlink()
            print(f"  ✓ Processed {html_file.name}")
        except Exception as e:
            print(f"  ✗ Error processing {html_file.name}: {e}")


def run_for_keyword(driver, keyword: str, api_key=None):
    print("\n" + "="*60)
    print(f"Keyword: {keyword}")
    print("="*60)
    open_search_page(driver)
    enter_keyword(driver, keyword)
    handle_captcha_and_search(driver, api_key)

    rows = get_result_rows(driver)
    print(f"Found {len(rows)} result row(s)")
    if len(rows) == 0:
        return

    # Collect links first to avoid stale element issues
    links = collect_detail_links_from_rows(rows)
    print(f"Collected {len(links)} detail link(s)")

    original_window = driver.current_window_handle
    for idx, (href, text, anchor) in enumerate(links, start=1):
        print(f"  [{idx}/{len(links)}] Opening detail: {text or href}")
        success = open_link_in_new_window(driver, href, anchor)
        if not success:
            print(f"  ✗ Could not open detail for link: {href}")
            continue
        # save page HTML
        html = driver.page_source
        save_html_source(html, keyword, idx)
        # close detail window if it opened in a new one
        if len(driver.window_handles) > 1:
            try:
                driver.close()
            except Exception:
                pass
            driver.switch_to.window(original_window)
            wait_for_page(driver)
        else:
            # if stayed on same page, go back
            try:
                driver.back()
                wait_for_page(driver)
            except Exception:
                pass


def main():
    print("Kansas Business Scraper")
    print("="*60)
    api_key = TWOCAPTCHA_API_KEY or os.getenv('TWOCAPTCHA_API_KEY')
    if api_key:
        print("✓ Using 2captcha API key for automatic CAPTCHA solving")
    else:
        print("⚠ No 2captcha API key found. Manual CAPTCHA solving will be required.")

    OUTPUT_DIR.mkdir(exist_ok=True)
    driver = init_driver(headless=False)
    try:
        for kw in KEYWORDS:
            run_for_keyword(driver, kw, api_key)
            process_saved_html_files(kw)
    finally:
        try:
            driver.quit()
        except Exception:
            pass
        print("\n" + "="*60)
        print("✓ Done — check 'kansas_output' folder for JSON files.")
        print("="*60)


if __name__ == "__main__":
    main()
