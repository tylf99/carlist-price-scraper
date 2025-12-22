import os
import time
import re
import json
import logging
import random
from datetime import datetime
from dotenv import load_dotenv
from curl_cffi import requests
from bs4 import BeautifulSoup
from supabase import create_client, Client

# Load environment variables
load_dotenv()

# Configuration
# Configuration
PILOT_MODE = os.getenv("PILOT_MODE", "False").lower() == "true"
mode_env = os.getenv("SCRAPER_MODE", "resume").lower()
if mode_env in ["daily", "fresh"]:
    SCRAPER_MODE = "fresh"
else:
    SCRAPER_MODE = "resume" # Default to resume/backfill

SUPABASE_URL = os.getenv("SUPABASE_URL")
# ... (rest of config) ... [Keep lines 21-512 same, just showing changes below]

import concurrent.futures
import threading

def process_item(item, stop_event):
    """Worker function to process a single listing item."""
    if stop_event.is_set():
        return "cancelled"

    url = item['url']
    listing_id = item.get('id')
    price = item.get('price')
    
    # ... (rest of process_item logic, adding check after sleep) ...
    time.sleep(random.uniform(0.5, 2.0))
    if stop_event.is_set(): return "cancelled"
    
    # Dedup Check
    if listing_id and price and supabase:
        try:
            # Check latest price for this listing
            res = supabase.table("car_prices").select("price").eq("listing_id", listing_id).order("scraped_at", desc=True).limit(1).execute()
            if res.data:
                last_price = res.data[0]['price']
                try:
                    # Compare int prices
                    if int(float(str(price).replace(",","").replace("RM",""))) == int(last_price):
                        logger.info(f"Duplicate/Unchanged: {listing_id}. Skipping.")
                        return "skipped"
                    else:
                        logger.info(f"Price Changed: {listing_id} ({last_price} -> {price}). Updating.")
                except: pass
        except Exception as e:
            logger.error(f"Dedup check failed: {e}")

    if stop_event.is_set(): return "cancelled"

    # If we are here, we scrape details
    html = fetch_listing(url)
    if html:
        data = parse_listing(html, url)
        if data:
            # Use condition from JSON-LD if available (more reliable)
            if item.get('condition'):
                data['condition'] = item.get('condition')
            
            if item.get('mileage'):
                data['mileage'] = item.get('mileage')
                
            save_to_db(data)
            return "success"
        else:
            return "fail"
    else:
        return "fail"

def main():
    logger.info(f"Starting Scraper. Pilot Mode: {PILOT_MODE}")
    logger.info(f"Mode: {SCRAPER_MODE.upper()} ({'Start Fresh/Daily' if SCRAPER_MODE == 'fresh' else 'Resume/Backfill'})")
    
    success_count = 0
    fail_count = 0
    consecutive_skips = 0
    MAX_SKIPS = 50
    
    # Thread Pool
    MAX_WORKERS = 3
    stop_event = threading.Event()
    
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            # We need to map futures to items to track completion
            pending_futures = set()
            
            iterator = get_listing_urls()
            while True:
                # Check stop condition BEFORE submitting new work
                if consecutive_skips >= MAX_SKIPS or stop_event.is_set():
                    if not stop_event.is_set():
                        logger.info(f"Hit {MAX_SKIPS} consecutive unchanged listings. Stopping.")
                        stop_event.set()
                    
                    # Cancel all pending work to exit fast
                    logger.info("Cancelling pending futures...")
                    for f in pending_futures:
                        f.cancel()
                    break

                # Flow Control: Throttle submission to avoid queue explosion
                # Wait if we have too many pending tasks
                if len(pending_futures) >= MAX_WORKERS * 2:
                    done, pending_futures = concurrent.futures.wait(
                        pending_futures, 
                        return_when=concurrent.futures.FIRST_COMPLETED
                    )
                    
                    # Process completed
                    for f in done:
                        try:
                            res = f.result()
                            if res == "skipped":
                                consecutive_skips += 1
                            elif res == "success":
                                consecutive_skips = 0
                            # If res == "fail" or "cancelled", do not reset
                            
                            if res == "success": success_count += 1
                            elif res == "fail": fail_count += 1
                        except Exception as e:
                            logger.error(f"Worker Error: {e}")

                try:
                    item = next(iterator)
                    if stop_event.is_set(): break
                    future = executor.submit(process_item, item, stop_event)
                    pending_futures.add(future)
                except StopIteration:
                    break
            
            # Wait for remaining (only those that weren't cancelled)
            for f in concurrent.futures.as_completed(pending_futures):
                 try:
                    res = f.result()
                    if res == "success": success_count += 1
                    elif res == "fail": fail_count += 1
                 except: pass
            
    except KeyboardInterrupt:
        logger.info("Scraper stopped by user.")
        stop_event.set()
        # Attempt to cancel pending
        try:
            for f in pending_futures:
                f.cancel()
        except: pass
        
    logger.info(f"Scrape Complete. Success: {success_count}, Failed: {fail_count}")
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

# Monkey patch httpx.Client to ignore proxy argument
import httpx
original_client_init = httpx.Client.__init__

def patched_client_init(self, *args, **kwargs):
    if 'proxy' in kwargs:
        kwargs.pop('proxy')
    original_client_init(self, *args, **kwargs)

httpx.Client.__init__ = patched_client_init

from supabase import Client

# Initialize Supabase
supabase: Client = None

if SUPABASE_URL and SUPABASE_KEY:
    try:
        supabase = Client(SUPABASE_URL, SUPABASE_KEY)
    except Exception as e:
        logger.error(f"Supabase Init Error: {e}")
        supabase = None
else:
    logger.warning("Supabase credentials not found. DB operations will be skipped/mocked.")

def fetch_listing(url: str):
    """Fetches key HTML content using curl_cffi to bypass Cloudflare."""
    try:
        logger.info(f"Fetching {url}...")
        response = requests.get(url, impersonate="chrome110", timeout=30)
        if response.status_code == 200:
            return response.text
        elif response.status_code in [403, 429]:
            logger.warning(f"Blocked or Rate Limited ({response.status_code}). Sleeping 60s...")
            time.sleep(60)
            return fetch_listing(url) # Retry once (simple recursion for now)
        else:
            logger.error(f"Failed to fetch {url}: Status {response.status_code}")
            return None
    except Exception as e:
        logger.error(f"Error fetching {url}: {e}")
        return None

def parse_date(html_text: str):
    """Extracts date from 'Updated on Month DD, YYYY' span."""
    soup = BeautifulSoup(html_text, 'html.parser')
    # Use regex to find the strict pattern in text nodes if class selector is flaky, 
    # but PRD specifics: span with text "Updated on..."
    # Pattern: "Updated on: December 21, 2025" or "Updated on December 21, 2025"
    date_pattern = re.compile(r"Updated on:?\s+([A-Za-z]+\s+\d{1,2},\s+\d{4})")
    
    # Search in all spans or specifically u-color-muted
    match = date_pattern.search(html_text)
    if match:
        date_str = match.group(1)
        try:
            return datetime.strptime(date_str, "%B %d, %Y").date().isoformat()
        except ValueError:
            logger.error(f"Failed to parse date string: {date_str}")
            return None
            
    # Fallback to soup search if regex on raw text failed (though regex on raw text is usually better for 'hidden' text)
    target_span = soup.find('span', string=date_pattern)
    if target_span:
        match = date_pattern.search(target_span.text)
        if match:
             date_str = match.group(1)
             try:
                return datetime.strptime(date_str, "%B %d, %Y").date().isoformat()
             except ValueError:
                return None
    
    return None

def parse_listing(html: str, url: str):
    """Parses the detailed car page."""
    
    # PRE-CLEANING: 
    # The site has broken SVG/Symbol tags (unclosed) that kill 'html.parser' and 'lxml' early.
    # We strip all SVG tags to ensure the parser reaches the specs.
    try:
        html = re.sub(r'<svg[^>]*>.*?</svg>', '', html, flags=re.DOTALL)
    except Exception as e:
        logger.error(f"Error stripping SVGs: {e}")

    soup = BeautifulSoup(html, 'html.parser')
    data = {}
    
    # 1. Metadata Strategy: Meta Tags -> JSON-LD -> Contact Button
    listing_id = None
    make = None
    model = None
    variant = None
    year_manufactured = 0
    price_str = "0"
    condition = None

    # Strategy 1: Meta Tags (ga:cad:details:*)
    try:
        def get_meta(name):
            tag = soup.find("meta", attrs={"name": f"ga:cad:details:{name}"})
            return tag["content"] if tag else None

        listing_id = get_meta("ad_id")
        make = get_meta("make")
        model = get_meta("model")
        variant = get_meta("variant")
        year_str = get_meta("year")
        year_manufactured = int(year_str) if year_str and year_str.isdigit() else 0
        price_str = get_meta("price")
    except Exception as e:
        logger.warning(f"Meta tag extraction failed: {e}")

    # Strategy 2: JSON-LD
    if not listing_id:
         json_scripts = soup.find_all('script', type='application/ld+json')
         for script in json_scripts:
             try:
                 if not script.string: continue
                 data = json.loads(script.string)
                 if isinstance(data, list): data = data[0]
                 if data.get("@type") == "Car":
                     make = data.get("brand", {}).get("name")
                     model = data.get("model")
                     year_manufactured = data.get("vehicleModelDate")
                     variant = data.get("vehicleEngine", {}).get("engineType")
                     price_str = data.get("offers", {}).get("price")
                     url_val = data.get("url", "")
                     if "listing_" in url_val:
                         listing_id = url_val.split("listing_")[-1]
                     elif url_val.split("/")[-1].isdigit():
                         listing_id = url_val.split("/")[-1]
                     break
             except: pass

    # Strategy 3: Contact Button (Fallback)
    if not listing_id:
        contact_btn = soup.select_one("a[data-listing-id]") 
        if contact_btn:
            listing_id = contact_btn.get("data-listing-id")
            make = contact_btn.get("data-make")
            model = contact_btn.get("data-model")
            variant = contact_btn.get("data-variant") or ""
            year_manufactured = contact_btn.get("data-year")
            price_str = contact_btn.get("data-price") or contact_btn.get("data-listing-price")
            # 5. Condition (New)
            condition = contact_btn.get("data-ad-type")

    if not listing_id:
        logger.error("Could not find Listing ID in Meta Tags, JSON-LD, or Contact Button.")
        # Debug: Save Detail HTML
        with open(f"debug_detail_{url.split('/')[-1]}.html", "w", encoding="utf-8") as f:
            f.write(html)
        logger.info(f"Saved debug_detail_{url.split('/')[-1]}.html")
        return None

    data['id'] = int(listing_id)
    data['url'] = url
    data['make'] = make
    data['model'] = model
    data['variant'] = variant
    try:
        data['year_manufactured'] = int(year_manufactured)
    except: data['year_manufactured'] = 0
    
    try:
        price_str_clean = str(price_str).replace(",", "").replace("RM", "").strip()
        data['price'] = int(float(price_str_clean))
    except (ValueError, TypeError, AttributeError):
        data['price'] = 0

    # 2. Listing Date
    data['listing_date'] = parse_date(html)
    if not data['listing_date']:
        logger.warning(f"Listing date not found for {url}")
        # Default to today? or skip? PRD says mandatory.
        # process.
        pass

    # 3. Deep Specs (Global Scan)
    specs = {}
    
    # Global scan for any row with 2 spans
    rows = soup.select(".u-flex.u-flex--justify-between")
    logger.info(f"Found {len(rows)} potential spec rows")
    
    for row in rows:
        cols = row.find_all("span", recursive=False)
        if len(cols) < 2: continue
        
        key = cols[0].get_text(strip=True)
        val = cols[1].get_text(strip=True)
        specs[key] = val
        
        if "Engine CC" in key:
            try:
                data['engine_cc'] = int(re.sub(r'\D', '', val))
            except: pass
        elif "Transmission" in key:
            data['transmission'] = val
        elif "Mileage" in key:
            data['mileage_text'] = val
        elif "Seat Capacity" in key:
            try:
                data['seat_capacity'] = int(val)
            except: pass

    if not specs:
        logger.warning(f"Specs empty for {url}")
        with open(f"debug_specs_{url.split('/')[-1]}.html", "w", encoding="utf-8") as f:
            f.write(html)
                    
    data['specifications'] = specs

    # 4. Equipment
    equip_list = []
    # Global text scan for equipment seems hard without container.
    # But let's try finding the tab id again.
    equip_tab = soup.find(id="tab-equipments")
    if equip_tab:
        equip_list = [t.strip() for t in equip_tab.stripped_strings if len(t.strip()) > 1]
    
    data['equipment'] = equip_list

    # 6. Images (New)
    # Selector: section#details-gallery or div[x-data="photoGalleryApp"]
    images = []
    gallery = soup.select_one("section#details-gallery") or soup.select_one("div[x-data='photoGalleryApp']")
    if gallery:
        imgs_str = gallery.get("data-images")
        if imgs_str:
            images = [img.strip() for img in imgs_str.split(",") if img.strip()]
    
    data['images'] = images
    data['condition'] = locals().get('condition')
    
    # Title (fallback/extra)
    data['title'] = soup.select_one("h1.u-text-bold")
    if data['title']:
        data['title'] = data['title'].text.strip()
    else:
        data['title'] = f"{data['make']} {data['model']} {data['variant']}"

    return data

def save_to_db(data):
    """Upserts listing and inserts price history."""
    if not supabase:
        logger.info("Supabase not configured. Skipping DB save.")
        logger.info(f"Data: {json.dumps(data, indent=2, default=str)}")
        return

    try:
        # Prepare listing record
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
            "specifications": data.get('specifications'),
            "equipment": data.get('equipment'),
            "images": data.get('images'),
            "updated_at": datetime.now().isoformat()
        }

        # Upsert listing
        supabase.table("car_listings").upsert(listing_record).execute()

        # Insert Price
        price_record = {
            "listing_id": data['id'],
            "price": data['price'],
            "scraped_at": datetime.now().isoformat()
        }
        supabase.table("car_prices").insert(price_record).execute()
        
        logger.info(f"Saved listing {data['id']} to DB.")

    except Exception as e:
        logger.error(f"Database error: {e}")

def get_listing_urls():
    """
    Generator that yields listing URLs.
    For Phase 2/Pilot, we'll just scrape the main used car search page and pagination.
    """
    
    # State Management
    STATE_FILE = "scraper_state.json"
    
    def load_state():
        try:
            if os.path.exists(STATE_FILE):
                with open(STATE_FILE, "r") as f:
                    return json.load(f).get("page", 1)
        except: pass
        return 1

    def save_state(p):
        try:
            with open(STATE_FILE, "w") as f:
                json.dump({"page": p, "updated_at": datetime.now().isoformat()}, f)
        except: pass

    # If PILOT_MODE or "fresh" mode, start fresh. Else load state.
    if PILOT_MODE or SCRAPER_MODE == "fresh":
        page = 1
    else:
        page = load_state()
    if page > 1:
        logger.info(f"Resuming from Page {page}...")

    total_scraped = 0
    max_items = 100 if PILOT_MODE else 100000 
    
    while total_scraped < max_items:
        # Save state at the start of processing a new page
        # Save state at the start of processing a new page
        if not PILOT_MODE and SCRAPER_MODE == "resume":
             save_state(page)

        list_page_url = f"{BASE_URL}/used-cars-for-sale/malaysia?page_number={page}"
        logger.info(f"Scanning Listing Page: {list_page_url}")
        
        # Retry logic for search page
        html = None
        for attempt in range(3):
            html = fetch_listing(list_page_url)
            if html:
                break
            logger.warning(f"Failed to fetch Listing Page {page}. Retrying ({attempt+1}/3)...")
            time.sleep(5)
            
        if not html:
            logger.error(f"Given up on Page {page}.")
            break
            
        soup = BeautifulSoup(html, 'html.parser')
        
        # Select article cards or links that look like car listings
        # Common selector for carlist: article.listing-item a.listing-title (or similar)
        # Based on knowledge/generic approach: find links with pattern /used-cars-for-sale/id/
        # Or look for specific listing class.
        # Let's try finding all article classes or standard link patterns
        
        # Strategy: Extract from JSON-LD
        json_scripts = soup.find_all('script', type='application/ld+json')
        found_urls = []
        found_on_page = 0
        current_page_urls = set()
        
        for script in json_scripts:
            try:
                if not script.string: continue
                # Script content might be a list or dict
                content = json.loads(script.string)
                
                # logger.info(f"Found JSON-LD type: {type(content)}")
                
                if isinstance(content, list):
                    for item in content:
                        # logger.info(f"Item Type: {item.get('@type')}")
                        if "itemListElement" in item:
                             # logger.info(f"Found itemListElement with {len(item.get('itemListElement', []))} items")
                             for elem in item.get("itemListElement", []):
                                 url_item = elem.get("item", {}).get("mainEntityOfPage") or elem.get("item", {}).get("url")
                                 
                                 if url_item:
                                     # Extract extra metadata for deduping
                                     _item = elem.get("item", {})
                                     _price = _item.get("offers", {}).get("price")
                                     _cond_url = _item.get("itemCondition")
                                     _condition = "Used" if "UsedCondition" in str(_cond_url) else "New"
                                     _mileage_val = _item.get("mileageFromOdometer", {}).get("value")
                                     
                                     # Extract ID from URL
                                     _id = None
                                     if "listing_" in url_item:
                                         _id = url_item.split("listing_")[-1]
                                     elif url_item.split("/")[-1].isdigit():
                                         _id = url_item.split("/")[-1]
                                     
                                     if _id and _price:
                                          found_urls.append({
                                              "url": url_item,
                                              "id": _id,
                                              "price": _price,
                                              "condition": _condition,
                                              "mileage": _mileage_val
                                          })
                                     elif url_item:
                                         # Fallback if no ID/Price in JSON (unlikely)
                                         found_urls.append({"url": url_item})

                elif isinstance(content, dict):
                    if "itemListElement" in content:
                        for elem in content.get("itemListElement", []):
                             url_item = elem.get("item", {}).get("mainEntityOfPage") or elem.get("item", {}).get("url")
                             if url_item:
                                 # Extract extra metadata for deduping
                                 _item = elem.get("item", {})
                                 _price = _item.get("offers", {}).get("price")
                                 _cond_url = _item.get("itemCondition")
                                 _condition = "Used" if "UsedCondition" in str(_cond_url) else "New"
                                 _mileage_val = _item.get("mileageFromOdometer", {}).get("value")
                                 
                                 # Extract ID from URL
                                 _id = None
                                 if "listing_" in url_item:
                                     _id = url_item.split("listing_")[-1]
                                 elif url_item.split("/")[-1].isdigit():
                                     _id = url_item.split("/")[-1]
                                     
                                 if _id and _price:
                                      found_urls.append({
                                          "url": url_item,
                                          "id": _id,
                                          "price": _price,
                                          "condition": _condition,
                                          "mileage": _mileage_val
                                      })
                                 else:
                                     found_urls.append({"url": url_item})
                                
            except (json.JSONDecodeError, AttributeError) as e:
                logger.error(f"JSON Parse Error: {e}")
                continue

        logger.info(f"Extracted {len(found_urls)} items from JSON-LD.")

        # If JSON-LD fails, fall back to anchor search
        if not found_urls:
             for link in soup.select("article.c-item--listing a.c-item__link"): 
                 href = link.get('href')
                 if href: found_urls.append({"url": href})

        for item in found_urls:
            href = item['url']
            
            # Clean URL
            if "#" in href:
                href = href.split("#")[0]
            
            # Ensure absolute URL
            if not href.startswith("http"):
                href = BASE_URL + href if href.startswith("/") else BASE_URL + "/" + href
            
            item['url'] = href
            # logger.info(f"Processing URL: {href}")
            
            if href not in current_page_urls and "/used-cars/" in href:
                current_page_urls.add(href)
                yield item
                total_scraped += 1
                found_on_page += 1
                if total_scraped >= max_items:
                    return
            else:
                pass
                # logger.info(f"Skipped: {href}")

        if found_on_page == 0:
            logger.info("No more listings found or captcha blocked.")
            break
            
        page += 1
        time.sleep(random.uniform(2, 5))

import concurrent.futures

def process_item(item):
    """Worker function to process a single listing item."""
    url = item['url']
    listing_id = item.get('id')
    price = item.get('price')
    
    # Random sleep to prevent all threads hitting at exact same ms
    time.sleep(random.uniform(0.5, 2.0))
    
    # Dedup Check
    if listing_id and price and supabase:
        try:
            # Check latest price for this listing
            res = supabase.table("car_prices").select("price").eq("listing_id", listing_id).order("scraped_at", desc=True).limit(1).execute()
            if res.data:
                last_price = res.data[0]['price']
                try:
                    # Compare int prices
                    if int(float(str(price).replace(",","").replace("RM",""))) == int(last_price):
                        logger.info(f"Duplicate/Unchanged: {listing_id}. Skipping.")
                        return "skipped"
                    else:
                        logger.info(f"Price Changed: {listing_id} ({last_price} -> {price}). Updating.")
                except: pass
        except Exception as e:
            logger.error(f"Dedup check failed: {e}")

    # If we are here, we scrape details
    html = fetch_listing(url)
    if html:
        data = parse_listing(html, url)
        if data:
            # Use condition from JSON-LD if available (more reliable)
            if item.get('condition'):
                data['condition'] = item.get('condition')
            
            if item.get('mileage'):
                data['mileage'] = item.get('mileage')
                
            save_to_db(data)
            return "success"
        else:
            return "fail"
    else:
        return "fail"

def main():
    logger.info(f"Starting Scraper. Pilot Mode: {PILOT_MODE}")
    
    success_count = 0
    fail_count = 0
    consecutive_skips = 0
    MAX_SKIPS = 50
    
    # Thread Pool
    MAX_WORKERS = 3
    
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            # We need to map futures to items to track completion
            pending_futures = set()
            
            iterator = get_listing_urls()
            while True:
                # Flow Control: Throttle submission to avoid queue explosion
                # Wait if we have too many pending tasks
                if len(pending_futures) >= MAX_WORKERS * 2:
                    done, pending_futures = concurrent.futures.wait(
                        pending_futures, 
                        return_when=concurrent.futures.FIRST_COMPLETED
                    )
                    
                    # Process completed
                    for f in done:
                        try:
                            res = f.result()
                            if res == "skipped":
                                consecutive_skips += 1
                                if consecutive_skips >= MAX_SKIPS:
                                    logger.info(f"Hit {MAX_SKIPS} consecutive unchanged listings. Stopping.")
                            elif res == "success":
                                consecutive_skips = 0
                            # If res == "fail", we do NOT reset the counter. 
                            # We assume errors shouldn't reset our "done-ness" check to avoid infinite loops on broken pages.
                            
                            if res == "success": success_count += 1
                            elif res == "fail": fail_count += 1
                        except Exception as e:
                            logger.error(f"Worker Error: {e}")

                # Check stop condition BEFORE submitting new work
                if consecutive_skips >= MAX_SKIPS:
                    # Cancel all pending work to exit fast
                    logger.info("Cancelling pending futures...")
                    for f in pending_futures:
                        f.cancel()
                    break

                try:
                    item = next(iterator)
                    future = executor.submit(process_item, item)
                    pending_futures.add(future)
                except StopIteration:
                    break
            
            # Wait for remaining (only those that weren't cancelled)
            for f in concurrent.futures.as_completed(pending_futures):
                 try:
                    res = f.result()
                    if res == "success": success_count += 1
                    elif res == "fail": fail_count += 1
                 except: pass
            
    except KeyboardInterrupt:
        logger.info("Scraper stopped by user.")
        # Attempt to cancel pending
        try:
            for f in pending_futures:
                f.cancel()
        except: pass
        
    logger.info(f"Scrape Complete. Success: {success_count}, Failed: {fail_count}")

if __name__ == "__main__":
    main()
