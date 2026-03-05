import time
from curl_cffi import requests as crequests

url = 'https://www.carlist.my/used-cars-for-sale/malaysia?page_number=1'
proxy = 'socks5h://REDACTED_PRIVATE_VALUE:1080'
proxies = {'http': proxy, 'https': proxy}

print(f"Testing connection to {url}")
print(f"Using proxy: {proxy}")

start_time = time.time()
try:
    print("Sending request with curl_cffi...")
    r = crequests.get(
        url, 
        proxies=proxies, 
        timeout=60, 
        impersonate='chrome110'
    )
    duration = time.time() - start_time
    print(f"Status Code: {r.status_code}")
    print(f"Response Length: {len(r.text)}")
    print(f"Time taken: {duration:.2f} seconds")
    if r.status_code == 200:
        print("Success!")
    else:
        print(f"Failed with status: {r.status_code}")
except Exception as e:
    duration = time.time() - start_time
    print(f"Error after {duration:.2f} seconds: {e}")
