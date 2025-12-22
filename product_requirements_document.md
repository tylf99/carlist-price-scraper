# **Product Requirements Document (PRD): Carlist.my Price Tracker**
**Version:** 2.0 (Final)  
**Date:** December 21, 2025  
**Project:** Malaysian Used Car Price Tracker (Phase 2)  
**Target Site:** `carlist.my`

***

### **1. Executive Summary**
We are building a daily automated web scraper to track used car prices in Malaysia. Unlike our previous project (Mudah.my), this target (Carlist.my) requires advanced anti-bot evasion and deep HTML parsing to extract detailed specifications (Engine CC, Transmission, Equipment) and accurate listing dates. The system will run locally for a 100-listing pilot before moving to a daily production schedule on GitHub Actions.

### **2. Tech Stack**
| Component | Choice | Reason |
| :--- | :--- | :--- |
| **Language** | Python 3.9+ | Standard for scraping. |
| **Scraping Core** | `curl_cffi` | **Critical.** Impersonates Chrome TLS fingerprints to bypass Cloudflare protection. |
| **Parsing** | `BeautifulSoup4` | Robust HTML parsing for tables and messy DOM. |
| **Database** | Supabase (Postgres) | Free tier, relational data, easy pivot-table analysis. |
| **Orchestration** | GitHub Actions | Free daily cron job runner. |

***

### **3. Functional Requirements**

#### **A. Scraper Logic ("The Gun to Head" Protocol)**
1.  **Request Strategy:**
    *   Use `curl_cffi.requests.get(impersonate="chrome110")`.
    *   **Rate Limit:** Sleep `2-5 seconds` (randomized) between every request.
    *   **Error Handling:** If status code `403` (Forbidden) or `429` (Too Many Requests), log "BLOCKED", sleep 60s, and retry once. If failed again, skip URL.
    
2.  **Pagination & Termination:**
    *   Start at Page 1.
    *   Extract all individual car URLs.
    *   Visit each URL to scrape deep details.
    *   **Stop Condition (Pilot):** Stop after 100 listings.
    *   **Stop Condition (Production):** Stop when 20 consecutive listings are found that *already exist in the DB* with the *same price*.

#### **B. Data Extraction Schema**
We need to extract data from **three specific areas** of the HTML source.

**1. Metadata (from "Contact Seller" Button attributes)**
*   Locate the "Contact Seller" button (`a.js-contact-seller` or similar).
*   Extract these attributes:
    *   `data-make` → **Brand** (e.g., "Perodua")
    *   `data-model` → **Model** (e.g., "Bezza")
    *   `data-variant` → **Variant Raw** (e.g., "X Premium")
    *   `data-year` → **Year Manufactured** (e.g., "2019")
    *   `data-listing-id` → **Listing ID** (e.g., "18536675")
    *   `data-price` → **Price** (e.g., "33400")

**2. Listing Date (from HTML Text)**
*   **Selector:** Find the `<span>` with classes `u-color-muted` AND `u-hide@mobile` (or `u-hidemobile`).
*   **Text Pattern:** "Updated on December 21, 2025"
*   **Logic:** Regex match `Updated on (.*)` -> Parse string to `YYYY-MM-DD`.

**3. Deep Specifications (from Tabs)**
*   **Engine/Trans/Mileage:** Locate `div#tab-specifications`. Iterate through rows (`div.u-flex--justify-between`).
    *   Key "Engine CC" → **Engine CC** (e.g., "1329")
    *   Key "Transmission" → **Transmission** (e.g., "Automatic")
    *   Key "Mileage" → **Mileage Text** (e.g., "105 - 110K")
    *   Key "Seat Capacity" → **Seat Capacity** (e.g., "5")
*   **Equipment:** Locate `div#tab-equipments`.
    *   Extract all text items into a clean JSON List (e.g., `["ABS", "Airbag", "Bluetooth"]`).

***

### **4. Database Schema (Supabase)**

We use a normalized **Two-Table Strategy** to separate static car details from changing prices.

#### **Table 1: `car_listings`**
*Stores the immutable details of a specific car.*

| Column Name | Type | Notes |
| :--- | :--- | :--- |
| `id` | BigInt | **Primary Key**. The Carlist ID (e.g., 18536675). |
| `url` | Text | Unique. Full URL of the listing. |
| `title` | Text | Full ad title. |
| `brand` | Text | e.g., "Perodua" |
| `model` | Text | e.g., "Bezza" |
| `variant_raw` | Text | e.g., "X Premium" |
| `year_manufactured` | Integer | e.g., 2019 |
| `engine_cc` | Integer | e.g., 1329 |
| `transmission` | Text | e.g., "Automatic" |
| `mileage_text` | Text | e.g., "105 - 110K" |
| `seat_capacity` | Integer | e.g., 5 |
| `listing_date` | Date | **Mandatory.** The "Updated on" date. |
| `specifications` | JSONB | Full dump of the spec tab (KV pairs). |
| `equipment` | JSONB | List of equipment tags. |
| `created_at` | Timestamp | Default `now()`. When we first saw this ad. |

#### **Table 2: `car_prices`**
*Stores the price history for every ad.*

| Column Name | Type | Notes |
| :--- | :--- | :--- |
| `id` | BigInt | **Primary Key** (Auto-increment). |
| `listing_id` | BigInt | **Foreign Key** links to `car_listings.id`. |
| `price` | Integer | Price in MYR (No decimals needed). |
| `scraped_at` | Timestamp | The exact time we scraped this price. |

***

### **5. Execution Plan**

#### **Step 1: Pilot Run (Local)**
*   **Objective:** Validate selectors and bypass strategy.
*   **Config:** `PILOT_MODE = True` (Limit to 100 items).
*   **Output:** Console logs + DB Insertion.

#### **Step 2: Production Setup**
*   **Config:** `PILOT_MODE = False`.
*   **Frequency:** Runs daily at 3:00 AM via GitHub Actions.
*   **Workflow:**
    1.  Scraper starts.
    2.  Checks last scrape date in DB.
    3.  Scrapes new data.
    4.  Updates `car_listings` (Upsert).
    5.  Inserts `car_prices` (Append).

