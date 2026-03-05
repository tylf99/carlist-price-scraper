# Carlist.my Price Scraper Walkthrough

This document outlines the architecture, reliability patterns, and strategies used in this project, particularly for scaling scraping automation on macOS.

---

## 1. Reliability Patterns (Mac Automation Guardrails)

To ensure high-reliability builds for macOS-based automation, the following guardrails are implemented:

1.  **Parsing Tests:** 
    *   Include a comprehensive testing suite for all regex and extraction logic.
    *   Test against "weird" URL variations (e.g., query params, unusual paths).
2.  **Retry Strategy:** 
    *   Implement exponential backoff for all network requests.
    *   Handle transient site-side failures (like empty pages) with multiple retries and delays rather than immediate termination.
3.  **Connectivity Checks:** 
    *   Implement "pre-flight" checks (e.g., pinging google.com) to ensure the network is stable before starting the main process.
    *   Include initial delays to allow the system to "wake up" and stabilize network stacks.
4.  **Anomaly Detection (Sanity Checks):** 
    *   Monitor log outputs for suspicion counts (e.g., too many skips or zero results found).
    *   Send desktop notifications (via `osascript`) for critical failures or successful completions.

---

## 2. Adversarial Prompting for Future Projects

To catch issues like the "Page 4 bottleneck" or "ID extraction failure" from day one, use these prompts when starting a new build:

### A. The "What Could Go Wrong?" Prompt
> *"Before we write any code, list the top 5 ways this scraper could fail in production (e.g., rate limiting, pagination changes, network issues). For each, suggest a specific code mechanism (like retries or backoff) we should build to mitigate it."*

### B. The "Discovery through Testing" Prompt
> *"I want to be 100% sure our URL and ID extraction is robust. Can you generate a suite of 10 'weird' URL variations that we might see on this site (e.g., with query params, unusual paths, or special characters) and write a test to ensure our logic extracts the correct ID from all of them?"*

### C. The "Resilient Environment" Prompt
> *"This script will run on a MacBook that sleeps and wakes up. What environment-specific checks (like network availability or system sleep state) should we add to the wrapper script to ensure it doesn't just crash when the lid is opened?"*

### D. The "Long-term Maintenance" Prompt
> *"Assume I won't check the logs for a week. What automated 'Sanity Checks' or notifications should we build into the script so it can tell me if its own data looks 'wrong' (e.g., zero results found, or a 50% drop in volume)?"*

The absolute best way to ensure an agent never loses a document again is to force a Standard Directory Structure in the workspace root.

In your first prompt for a new project, tell the agent:

"Create a .agent/ folder in the root immediately. Every summary, walkthrough, and architectural decision must be stored there as a 
.md
 file. Do not use internal 'brain' files for project documentation."


How to ensure files stay in the workspace:
To ensure every new project's documentation, walkthroughs, and logs are stored where you can see them, you should use a "Workspace First" instruction in your initial prompt.

1. The "Source of Truth" Instruction
Add this to your project kickoff prompt:

"Treat the project root as the local source of truth. Always create and update a README.md or 
WALKTHROUGH.md
 in the workspace for any architectural decisions, debug steps, or setup guides. Do not rely solely on internal artifacts."

2. The "Mirroring" Request
If you like having the AI remember things internally but want to see the results, you can say:

"Whenever you update your internal brain/walkthrough files, please mirror those changes into a visible 
.md
 file in the project's root so I can track our progress in my editor."

3. Using a .docs/ Folder
For larger projects, it’s a best practice to force me to use a specific folder:

"Initialize a docs/ folder (or .agent/workflows/) immediately. Any guide, checklist, or troubleshooting log must be written there as a version-controlled markdown file."
---

## 3. Project Overview

*   **Automation:** Managed via macOS `launchd` (LaunchAgent `com.user.carscraper.plist`).
*   **Orchestration:** `scripts/run_daily_scrape.sh` handles environment setup, connectivity checks, and execution logging.
*   **Core Logic:** `src/scraper.py` performs the scraping, parsing, and data insertion into Supabase.
*   **State Tracking:** Uses `~/.carscraper_last_run` to prevent duplicate daily runs.
