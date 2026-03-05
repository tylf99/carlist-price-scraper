from curl_cffi import requests
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def test_fetch(version):
    url = "https://www.carlist.my/used-cars-for-sale/malaysia?page_number=1"
    ip_url = "https://api.ipify.org?format=json"
    proxy = "socks5h://REDACTED_PRIVATE_VALUE:1080"
    proxies = {"http": proxy, "https": proxy}
    try:
        logger.info(f"Checking IP via proxy {proxy}...")
        ip_res = requests.get(ip_url, impersonate=version, timeout=15, proxies=proxies)
        logger.info(f"Current IP: {ip_res.json().get('ip')}")
        
        logger.info(f"Testing with impersonate='{version}'")
        response = requests.get(url, impersonate=version, timeout=30, proxies=proxies)
        logger.info(f"Status: {response.status_code}")
        if response.status_code == 200:
            logger.info(f"Success! Content length: {len(response.text)}")
            return True
        return False
    except Exception as e:
        logger.error(f"Error: {e}")
        return False

versions = ["chrome110", "chrome116", "chrome120", "safari15_5"]
for v in versions:
    if test_fetch(v):
        print(f"Verified working version: {v}")
        break
    else:
        print(f"Version {v} failed.")
