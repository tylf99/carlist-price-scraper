#!/bin/zsh

# Paths
WORKDIR="/Users/tylerf/Documents/antigravity projects/carlist price scraper"
STATE_FILE="$HOME/.carscraper_last_run"
LOG_DIR="$HOME/carscraper_logs"
TODAY=$(date +%F)
PYTHON_BIN="$WORKDIR/.venv/bin/python3"

# Ensure log directory exists
mkdir -p "$LOG_DIR"

# Change to working directory
cd "$WORKDIR" || exit 1

# Check if already run today
if [[ -f "$STATE_FILE" ]]; then
    LAST_RUN=$(cat "$STATE_FILE")
    if [[ "$LAST_RUN" == "$TODAY" ]]; then
        echo "$(date): Scraper already run today ($TODAY). Skipping."
        exit 0
    fi
fi

# Load .env
if [[ -f ".env" ]]; then
    set -a
    source .env
    set +a
fi

# Run Scraper
LOG_FILE="$LOG_DIR/scraper_$TODAY.log"
echo "--- $(date) ---" >> "$LOG_FILE"
echo "Starting daily scrape for $TODAY..." >> "$LOG_FILE"

"$PYTHON_BIN" src/scraper.py >> "$LOG_FILE" 2>&1
EXIT_STATUS=$?

# Extract Stats from the end of the log
STATS_LINE=$(tail -n 20 "$LOG_FILE" | grep "Work Complete. Success:")
SUCCESS_COUNT=$(echo "$STATS_LINE" | sed -n 's/.*Success: \([0-9]*\).*/\1/p')
FAIL_COUNT=$(echo "$STATS_LINE" | sed -n 's/.*Fail: \([0-9]*\).*/\1/p')

# Update State and Notify
if [[ $EXIT_STATUS -eq 0 ]]; then
    echo "$TODAY" > "$STATE_FILE"
    if [[ -n "$SUCCESS_COUNT" ]]; then
        osascript -e "display notification \"Successfully processed $SUCCESS_COUNT listings ($FAIL_COUNT failed).\" with title \"Carlist Scraper ✅\""
    else
        osascript -e "display notification \"Scraper finished successfully.\" with title \"Carlist Scraper ✅\""
    fi
else
    echo "Scrape failed for $TODAY. Exit code: $EXIT_STATUS" >> "$LOG_FILE"
    osascript -e "display notification \"Scraper failed with exit code $EXIT_STATUS. Check logs.\" with title \"Carlist Scraper ❌\""
fi
