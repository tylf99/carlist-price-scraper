#!/bin/bash

# Configuration
PROJECT_DIR="/root/carlist-scraper"
PYTHON_BIN="./.venv/bin/python3"
LOG_DIR="/root/carscraper_logs"
DATE_STR=$(date +%F)
LOG_FILE="$LOG_DIR/scraper_$DATE_STR.log"
STATE_FILE="$HOME/.carscraper_last_run"
TODAY=$(date +%Y-%m-%d)

# Ensure log directory exists
mkdir -p "$LOG_DIR"

# Change to project directory
cd "$PROJECT_DIR" || exit 1

# Check for internet connectivity (ping Google)
if ! ping -c 1 8.8.8.8 > /dev/null 2>&1; then
    echo "No internet connection. Skipping scrape for today." >> "$LOG_FILE"
    exit 1
fi

# Check if already run today
if [[ -f "$STATE_FILE" ]]; then
    LAST_RUN=$(cat "$STATE_FILE")
    if [[ "$LAST_RUN" == "$TODAY" ]]; then
        echo "Scraper already run today ($TODAY). Skipping." >> "$LOG_FILE"
        exit 0
    fi
fi

echo "Starting daily scrape at $(date)" >> "$LOG_FILE"

# Run the scraper directly (it now uses its own proxy config)
# Retry up to 3 times if it fails
MAX_RETRIES=3
for ((i=1; i<=MAX_RETRIES; i++)); do
    echo "Attempt $i: Starting scraper..." >> "$LOG_FILE"
    "$PYTHON_BIN" src/scraper.py >> "$LOG_FILE" 2>&1
    EXIT_STATUS=$?
    
    if [[ $EXIT_STATUS -eq 0 ]]; then
        break
    else
        echo "Attempt $i failed with exit code $EXIT_STATUS. Waiting 2 minutes before retry..." >> "$LOG_FILE"
        if [[ $i -lt $MAX_RETRIES ]]; then
            sleep 120
        fi
    fi
done

# Extract Stats from the end of the log
STATS_LINE=$(tail -n 20 "$LOG_FILE" | grep "Work Complete. Success:")
SUCCESS_COUNT=$(echo "$STATS_LINE" | sed -n 's/.*Success: \([0-9]*\).*/\1/p')

# Update State
if [[ $EXIT_STATUS -eq 0 ]]; then
    # Double check that we actually did something (or skipped intentionally)
    if [[ $SUCCESS_COUNT -gt 0 || $(tail -n 20 "$LOG_FILE" | grep -c "Reached 200 consecutive skips") -gt 0 ]]; then
        echo "$TODAY" > "$STATE_FILE"
        echo "$TODAY" > "$HOME/.carscraper_last_success"
        echo "Scraper finished successfully. Processed $SUCCESS_COUNT listings." >> "$LOG_FILE"
    else
        echo "Scraper exited 0 but processed 0 listings and no skips. Marking as failure." >> "$LOG_FILE"
        EXIT_STATUS=1
    fi
fi

if [[ $EXIT_STATUS -ne 0 ]]; then
    echo "Scrape failed after $MAX_RETRIES attempts. Not updating heartbeat." >> "$LOG_FILE"
fi

exit $EXIT_STATUS
