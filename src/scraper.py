import os
import time
import re
import json
import logging
import random
import concurrent.futures
import threading
from datetime import datetime
from dotenv import load_dotenv
from curl_cffi import requests
from bs4 import BeautifulSoup
from supabase import create_client, Client

# Load environment variables
load_dotenv()

# --- Configuration ---
PILOT_MODE = os.getenv("PILOT_MODE", "False").lower() == "true"
# SCRAPER_MODE: "DAILY" (start from page 1) or "BACKFILL" (resume from checkpoint)
mode_env = os.getenv("SCRAPER_MODE", "DAILY").upper()
SCRAPER_MODE = "DAILY" if mode_env in ["DAILY", "FRESH"] else "BACKFILL"

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
BASE_URL = "https://www.carlist.my"

# Setup Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[
        logging.FileHandler("scraper.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Monkey patch httpx.Client to ignore proxy argument (compatibility fix)
import httpx
original_client_init = httpx.Client.__init__
def patched_client_init(self, *args, **kwargs):
    if 'proxy' in kwargs: kwargs.pop('proxy')
    original_client_init(self, *args, **kwargs)
httpx.Client.__init__ = patched_client_init

# Initialize Supabase
supabase: Client = None
if SUPABASE_URL and SUPABASE_KEY:
    try:
        supabase = create_client(SUPABASE_URL, SUPABASE_KEY)
    except Exception as e:
        logger.error(f"Supabase Init Error: {e}")
else:
    logger.warning("Supabase credentials not found. DB operations will be skipped.")

# --- Proxy & Resilience Configuration ---
MOBILE_PROXY = os.getenv("MOBILE_PROXY", "REDACTED_PRIVATE_VALUE")
# Exit Codes
EXIT_PROXY_FAILURE = 5
# Verified working fingerprints as of 2026-02-13
IMPERSONATE_POOL = ["chrome120", "chrome124", "safari15_5"]

# --- Helpers ---

def fetch_listing(url: str, retries=3):
    """Fetches HTML content using curl_cffi with dynamic browser rotation."""
    proxies = {"http": MOBILE_PROXY, "https": MOBILE_PROXY} if MOBILE_PROXY else None
    
    # Randomize starting fingerprint
    browser_versions = list(IMPERSONATE_POOL)
    random.shuffle(browser_versions)
    
    for version in browser_versions:
        for attempt in range(retries):
            try:
                # Random delay to mimic human behavior
                time.sleep(random.uniform(2.0, 5.0))
                
                logger.debug(f"Attempt {attempt+1} for {url} using {version}...")
                
                response = requests.get(
                    url, 
                    impersonate=version, 
                    proxies=proxies, 
                    timeout=60,
                    allow_redirects=True
                )
                
                if response.status_code == 200:
                    return response.text
                elif response.status_code in [403, 429]:
                    logger.warning(f"Blocked (Status {response.status_code}) using {version}. URL: {url}")
                    # Break inner loop to try next version
                    break 
                else:
                    logger.warning(f"Attempt {attempt + 1} failed for {url} with {version}: Status {response.status_code}")
                    if attempt == retries - 1:
                        break # Try next version
            except Exception as e:
                logger.error(f"Error fetching {url} with {version}: {e}")
                if attempt == retries - 1:
                    break
                    
    logger.error(f"All impersonation versions failed for {url}")
    return None

def parse_date(html_text: str):
    """Extracts date from 'Updated on Month DD, YYYY' in text."""
    date_pattern = re.compile(r"Updated on:?\s+([A-Za-z]+\s+\d{1,2},\s+\d{4})")
    match = date_pattern.search(html_text)
    if match:
        date_str = match.group(1)
        try:
            return datetime.strptime(date_str, "%B %d, %Y").date().isoformat()
        except ValueError:
            pass
    return None

def check_proxy_health():
    """Verifies the SOCKS5 tunnel and phone gateway are active."""
    if not MOBILE_PROXY:
        return True
    
    logger.info(f"Pre-flight Check: Verifying proxy {MOBILE_PROXY}...")
    proxies = {"http": MOBILE_PROXY, "https": MOBILE_PROXY}
    
    # We use Google and Cloudflare DNS to test connectivity
    test_urls = ["https://www.google.com", "https://1.1.1.1"]
    for url in test_urls:
        try:
            # We use a short timeout and a neutral browser fingerprint
            response = requests.get(url, proxies=proxies, timeout=15, impersonate="safari15_5")
            if response.status_code == 200:
                logger.info(f"Pre-flight Check: Proxy is HEALTHY via {url}")
                return True
        except Exception as e:
            logger.warning(f"Pre-flight Check failed via {url}: {e}")
            
    logger.error("CRITICAL: Mobile Proxy / Phone Gateway appears to be OFFLINE.")
    return False

def parse_listing(html: str, url: str):
    """Parses the detailed car page."""
    # Strip SVGs as they can break some parsers
    html = re.sub(r'<svg[^>]*>.*?</svg>', '', html, flags=re.DOTALL)
    soup = BeautifulSoup(html, 'html.parser')
    data = {'url': url}
    
    # 1. Metadata Extraction (Meta Tags -> JSON-LD -> Contact Button)
    listing_id = None
    
    # Try Meta Tags
    def get_meta(name):
        tag = soup.find("meta", attrs={"name": f"ga:cad:details:{name}"})
        return tag["content"] if tag else None

    listing_id = get_meta("ad_id")
    data['make'] = get_meta("make")
    data['model'] = get_meta("model")
    data['variant'] = get_meta("variant")
    year_str = get_meta("year")
    data['year_manufactured'] = int(year_str) if year_str and year_str.isdigit() else 0
    price_str = get_meta("price")

    # JSON-LD Fallback/Refinement
    if not listing_id:
        json_scripts = soup.find_all('script', type='application/ld+json')
        for script in json_scripts:
            try:
                if not script.string: continue
                ld = json.loads(script.string)
                if isinstance(ld, list): ld = ld[0]
                if ld.get("@type") == "Car":
                    data['make'] = ld.get("brand", {}).get("name") or data.get('make')
                    data['model'] = ld.get("model") or data.get('model')
                    data['year_manufactured'] = ld.get("vehicleModelDate") or data.get('year_manufactured')
                    price_str = ld.get("offers", {}).get("price") or price_str
                    url_val = ld.get("url", "")
                    if "listing_" in url_val:
                        listing_id = url_val.split("listing_")[-1]
                    elif url_val.split("/")[-1].isdigit():
                        listing_id = url_val.split("/")[-1]
                    break
            except: pass

    if not listing_id:
        # Final fallback: Contact Button
        contact_btn = soup.select_one("a[data-listing-id]")
        if contact_btn:
            listing_id = contact_btn.get("data-listing-id")
            data['make'] = contact_btn.get("data-make") or data.get('make')
            data['model'] = contact_btn.get("data-model") or data.get('model')
            price_str = contact_btn.get("data-price") or contact_btn.get("data-listing-price") or price_str

    if not listing_id:
        return None

    data['id'] = int(listing_id)
    try:
        price_str_clean = str(price_str).replace(",", "").replace("RM", "").strip()
        data['price'] = int(float(price_str_clean))
    except (ValueError, TypeError, AttributeError):
        data['price'] = 0

    data['listing_date'] = parse_date(html)
    
    # 2. Specifications & Assembly Type
    assembly_type = None
    rows = soup.select(".u-flex.u-flex--justify-between")
    for row in rows:
        cols = row.find_all("span", recursive=False)
        if len(cols) < 2: continue
        key = cols[0].get_text(strip=True)
        val = cols[1].get_text(strip=True)
        
        if "Assembled" in key or "Assembly" in key:
            assembly_type = val
        elif "Engine CC" in key:
            try: data['engine_cc'] = int(re.sub(r'\D', '', val))
            except: pass
        elif "Transmission" in key:
            data['transmission'] = val
        elif "Mileage" in key:
            data['mileage_text'] = val
        elif "Seat Capacity" in key:
            try: data['seat_capacity'] = int(val)
            except: pass

    data['assembly_type'] = assembly_type

    # 3. Images
    images = []
    gallery = soup.select_one("section#details-gallery") or soup.select_one("div[x-data='photoGalleryApp']")
    if gallery and gallery.get("data-images"):
        images = [img.strip() for img in gallery.get("data-images").split(",") if img.strip()]
    data['images'] = images

    # 4. Title
    title_tag = soup.select_one("h1.u-text-bold")
    data['title'] = title_tag.text.strip() if title_tag else f"{data.get('make')} {data.get('model')} {data.get('variant')}"

    return data

def save_to_db(data):
    """Upserts listing and inserts price history."""
    if not supabase: return

    try:
        listing_record = {
            "id": data['id'],
            "url": data['url'],
            "title": data['title'],
            "make": data['make'],
            "model": data['model'],
            "variant": data['variant'],
            "year_manufactured": data['year_manufactured'],
            "engine_cc": data.get('engine_cc'),
            "transmission": data.get('transmission'),
            "mileage": data.get('mileage'),
            "mileage_text": data.get('mileage_text'),
            "seat_capacity": data.get('seat_capacity'),
            "listing_date": data.get('listing_date'),
            "condition": data.get('condition'),
            "assembly_type": data.get('assembly_type'),
            "images": data.get('images'),
            "updated_at": datetime.now().isoformat()
        }
        supabase.table("car_listings").upsert(listing_record).execute()

        price_record = {
            "listing_id": data['id'],
            "price": data['price'],
            "scraped_at": datetime.now().isoformat()
        }
        supabase.table("car_prices").insert(price_record).execute()
        logger.info(f"Saved listing {data['id']} to DB.")
    except Exception as e:
        logger.error(f"Database error for ID {data.get('id')}: {e}")

def get_listing_urls():
    """Generator yielding listing metadata from search pages."""
    STATE_FILE = "scraper_state.json"
    
    def load_state():
        if os.path.exists(STATE_FILE):
            try:
                with open(STATE_FILE, "r") as f:
                    return json.load(f).get("page", 1)
            except: pass
        return 1

    def save_state(p):
        try:
            with open(STATE_FILE, "w") as f:
                json.dump({"page": p, "updated_at": datetime.now().isoformat()}, f)
        except: pass

    page = 1 if (PILOT_MODE or SCRAPER_MODE == "DAILY") else load_state()
    if page > 1: logger.info(f"Resuming from Page {page}...")

    total_yielded = 0
    max_items = 100 if PILOT_MODE else 100000 
    
    while total_yielded < max_items:
        if not PILOT_MODE and SCRAPER_MODE == "BACKFILL":
             save_state(page)

        list_page_url = f"{BASE_URL}/used-cars-for-sale/malaysia?page_number={page}"
        logger.info(f"Scanning Page {page}: {list_page_url}")
        
        found_on_page = 0
        max_page_retries = 3
        
        for attempt in range(max_page_retries):
            html = fetch_listing(list_page_url)
            if not html:
                logger.warning(f"Fetch failed for {list_page_url}")
                break
                
            logger.info(f"Page {page} fetched. HTML Length: {len(html)}")
            soup = BeautifulSoup(html, 'html.parser')
            json_scripts = soup.find_all('script', type='application/ld+json')
            items_on_attempt = []
            for script in json_scripts:
                try:
                    if not script.string: continue
                    content = json.loads(script.string)
                    items_list = []
                    if isinstance(content, list):
                        for obj in content:
                            if isinstance(obj, dict) and "itemListElement" in obj:
                                items_list.extend(obj["itemListElement"])
                    elif isinstance(content, dict):
                        if "itemListElement" in content:
                            items_list.extend(content["itemListElement"])
                    
                    for elem in items_list:
                        item_data = elem.get("item", {})
                        url_item = item_data.get("mainEntityOfPage") or item_data.get("url")
                        if not url_item: continue
                        
                        if not url_item.startswith("http"):
                            url_item = BASE_URL + url_item if url_item.startswith("/") else BASE_URL + "/" + url_item
                        
                        price = item_data.get("offers", {}).get("price")
                        cond_url = item_data.get("itemCondition")
                        condition = "Used" if "UsedCondition" in str(cond_url) else "New"
                        mileage = item_data.get("mileageFromOdometer", {}).get("value")
                        
                        listing_id = None
                        url_path = url_item.split('?')[0].rstrip('/')
                        if "listing_" in url_path: 
                            listing_id = url_path.split("listing_")[-1]
                        else:
                            last_part = url_path.split("/")[-1]
                            if last_part.isdigit():
                                listing_id = last_part
                        
                        if listing_id:
                            items_on_attempt.append({
                                "url": url_item,
                                "id": int(listing_id),
                                "price": price,
                                "condition": condition,
                                "mileage": mileage
                            })
                except: continue
            
            if items_on_attempt:
                for item in items_on_attempt:
                    yield item
                    total_yielded += 1
                    found_on_page += 1
                break # Success, move to next page
            else:
                if attempt < max_page_retries - 1:
                    wait_time = (attempt + 1) * 30 
                    logger.warning(f"Page {page} returned 0 listings. Attempt {attempt+1}/{max_page_retries}. Retrying in {wait_time}s...")
                    time.sleep(wait_time)
                else:
                    logger.info(f"Page {page} consistently returned 0 listings after {max_page_retries} attempts.")

        if found_on_page == 0:
            logger.info("No more listings found on page.")
            break
        page += 1
        time.sleep(random.uniform(2, 5))

def process_item(item, stop_event):
    """Worker function to process a single listing."""
    if stop_event.is_set(): return "cancelled"
    
    # Throttle slightly within thread
    time.sleep(random.uniform(0.5, 2.0))
    if stop_event.is_set(): return "cancelled"
    
    listing_id = item['id']
    price = item['price']

    # Dedup Check
    if supabase and listing_id and price:
        try:
            logger.debug(f"Checking dedup for {listing_id}...")
            res = supabase.table("car_prices").select("price").eq("listing_id", listing_id).order("scraped_at", desc=True).limit(1).execute()
            if res.data:
                last_price = res.data[0]['price']
                current_price = int(float(str(price).replace(",", "")))
                if current_price == int(last_price):
                    return "skipped"
        except Exception as e:
            logger.error(f"Dedup error for {listing_id}: {e}")

    if stop_event.is_set(): return "cancelled"

    logger.debug(f"Fetching full details for {listing_id}...")
    html = fetch_listing(item['url'])
    if html:
        logger.debug(f"Parsing details for {listing_id}...")
        data = parse_listing(html, item['url'])
        if data:
            data['condition'] = item['condition']
            data['mileage'] = item['mileage']
            logger.debug(f"Saving {listing_id} to DB...")
            save_to_db(data)
            return "success"
    return "fail"

def main():
    if not check_proxy_health():
        if not PILOT_MODE:
             logger.error("Aborting scrape: Phone gateway is unreachable. Please wake up Tailscale on Android.")
             sys.exit(EXIT_PROXY_FAILURE)
        else:
             logger.warning("Proxy check failed, but continuing because PILOT_MODE=True")

    logger.info(f"Starting Scraper. Pilot Mode: {PILOT_MODE}, Mode: {SCRAPER_MODE}")
    
    max_workers = 3
    stop_event = threading.Event()
    consecutive_skips = 0
    MAX_SKIPS = 200
    success_count = 0
    fail_count = 0
    
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            pending_futures = set()
            iterator = get_listing_urls()
            
            while not stop_event.is_set():
                # Throttle submission
                if len(pending_futures) >= max_workers * 2:
                    done, pending_futures = concurrent.futures.wait(
                        pending_futures, return_when=concurrent.futures.FIRST_COMPLETED
                    )
                    for f in done:
                        try:
                            res = f.result()
                            if res == "skipped":
                                consecutive_skips += 1
                                if consecutive_skips >= MAX_SKIPS:
                                    logger.info(f"Reached {MAX_SKIPS} consecutive skips. Stopping.")
                                    stop_event.set()
                            elif res == "success":
                                consecutive_skips = 0
                                success_count += 1
                            elif res == "fail":
                                fail_count += 1
                        except: pass

                if stop_event.is_set(): break
                
                try:
                    item = next(iterator)
                    future = executor.submit(process_item, item, stop_event)
                    pending_futures.add(future)
                except StopIteration:
                    break

            # Finish remaining
            for f in concurrent.futures.as_completed(pending_futures):
                try:
                    res = f.result()
                    if res == "success": success_count += 1
                    elif res == "fail": fail_count += 1
                except: pass
                
    except KeyboardInterrupt:
        logger.info("Interrupted by user. Shutting down...")
        stop_event.set()
    
    logger.info(f"Work Complete. Success: {success_count}, Fail: {fail_count}")
    return (success_count, consecutive_skips)

if __name__ == "__main__":
    import sys
    success_count, skips = main()
    # Exit with error if we found absolutely nothing (unless pilot mode)
    if not PILOT_MODE and success_count == 0 and skips == 0:
        logger.error("Scraper finished with 0 successes and 0 skips. This likely indicates a connection or parsing failure.")
        sys.exit(1)
    sys.exit(0)
