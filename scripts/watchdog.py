import os
import sys
import time
from datetime import datetime
from pathlib import Path
import resend
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Configuration
HEARTBEAT_FILE = Path.home() / ".carscraper_last_success"
RESEND_API_KEY = os.getenv("RESEND_API_KEY")
ALERT_EMAIL_TO = os.getenv("ALERT_EMAIL_TO")
ALERT_EMAIL_FROM = os.getenv("ALERT_EMAIL_FROM")

def check_heartbeat():
    today = datetime.now().strftime("%Y-%m-%d")
    
    if not HEARTBEAT_FILE.exists():
        print(f"[{datetime.now()}] Heartbeat file missing. Scraper might have never succeeded.")
        return False
    
    with open(HEARTBEAT_FILE, "r") as f:
        last_success = f.read().strip()
        
    if last_success == today:
        print(f"[{datetime.now()}] Success recorded for today ({today}). No alert needed.")
        return True
    else:
        print(f"[{datetime.now()}] Last success was {last_success}. Alerting!")
        return False

def get_latest_log_errors():
    """Reads the latest log file and extracts the last few error/warning lines."""
    log_dir = Path("/root/carscraper_logs")
    if not log_dir.exists():
        return "Log directory not found."
    
    try:
        # Get latest log file
        log_files = list(log_dir.glob("scraper_*.log"))
        if not log_files:
            return "No log files found."
        
        latest_log = max(log_files, key=os.path.getctime)
        
        # Read last 100 lines
        with open(latest_log, "r") as f:
            lines = f.readlines()
            last_lines = lines[-100:] if len(lines) > 100 else lines
            
        # Filter for errors/warnings
        errors = [line.strip() for line in last_lines if "ERROR" in line or "WARNING" in line]
        
        if not errors:
            return "No specific errors found in the last 100 lines of the log."
            
        return "<br>".join(errors[-15:]) # Return last 15 relevant lines
    except Exception as e:
        return f"Failed to read logs: {e}"

def send_alert():
    if not all((RESEND_API_KEY, ALERT_EMAIL_FROM, ALERT_EMAIL_TO)):
        print("Error: Configure RESEND_API_KEY, ALERT_EMAIL_FROM and ALERT_EMAIL_TO in the environment.")
        return

    today = datetime.now().strftime("%Y-%m-%d")
    log_errors = get_latest_log_errors()
    
    params = {
        "from": ALERT_EMAIL_FROM,
        "to": ALERT_EMAIL_TO,
        "subject": f"🚨 Carlist Scraper Failure Alert - {today}",
        "html": f"""
        <h2>Scraper Failure Alert</h2>
        <p>The Carlist price scraper did <strong>not</strong> record a success heartbeat for today ({today}).</p>
        <p><strong>Latest Log Errors:</strong></p>
        <pre style="background-color: #f8f9fa; padding: 10px; border-radius: 5px; overflow-x: auto;">{log_errors}</pre>
        <p>Please check the logs on the VPS for full details.</p>
        <p>Log directory: <code>/root/carscraper_logs</code></p>
        """
    }

    try:
        resend.api_key = RESEND_API_KEY
        resend.Emails.send(params)
        print(f"[{datetime.now()}] Alert email sent via Resend API!")
    except Exception as e:
        print(f"[{datetime.now()}] Failed to send email via Resend API: {e}")

if __name__ == "__main__":
    # Give the system/network time to settle if just woke up
    time.sleep(30)
    
    if not check_heartbeat():
        send_alert()
