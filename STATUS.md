# Project Status
Last Updated: 2026-03-08 12:08

## Current State
The project has successfully stabilized its "Self-Healing" scraper architecture by consolidating all cloud traffic through a hardened Oracle VPS bridge.

- **Automated Scraper**: Resides on **DigitalOcean VPS** (`143.198.205.131`).
- **Proxy Bridge**: **Oracle VPS** (`140.245.106.23`) running `microsocks` on port `1080`.
- **Exit Node**: Android Phone (`REDACTED_PRIVATE_VALUE`) via Tailscale.
- **Security**: Oracle bridge is now **fortified** with `iptables` rules (REJECT all except Home IP and Tailscale Subnet).
- **Automation**: Systemd timers on DO VPS are active and running daily at 08:00 AM (local).
- **Today's Scrape**: Successful catch-up run completed after fixing proxy configuration.

## What Is In Progress
- Continuous monitoring of the Oracle SOCKS5 logs to detect any unauthorized connection attempts (none found after hardening).
- Finalizing the watchdog alert logic to ensure it captures proxy connection timeouts correctly.

## Architecture
- **Multi-Cloud Tunneling**: DO (Scraper) -> Oracle (Bridge) -> Android (Exit Node).
- **Bridge Hardening**: SOCKS5 access is restricted to whitelisted IPs to prevent botnet abuse.
- **Fail-Safe**: `scraper.py` includes a pre-flight health check to abort runs if the phone gateway is offline.

## What Has Been Tried and Abandoned
| Approach | Reason Abandoned | Date |
|----------|-----------------|------|
| Direct DO-to-Phone Tailscale | Unstable NAT traversal / sleep issues on phone. | 2026-03-08 |
| Local Mac LaunchAgent Scrape | User preference for centralized VPS automation. | 2026-03-08 |
| Public SOCKS5 (No Auth) | Global botnet abuse (100k+ connections within hours). | 2026-03-07 |

## Active Constraints
- Scraper MUST use a Malaysian IP (Android phone) for Carlist.my bypass.
- DO VPS must remain on Tailscale to communicate with the Oracle bridge securely.

## Known Issues
- Tailscale on local Mac (Sequoia) occasionally hangs, requiring a `tailscale` restart to reach internal 100.x IPs.

## Environment Notes
- **Local Root**: `~/Documents/antigravity projects/carlist price scraper`
- **DO Root**: `/root/carlist-scraper`
- **Oracle Root**: `/home/ubuntu/microsocks`
---
