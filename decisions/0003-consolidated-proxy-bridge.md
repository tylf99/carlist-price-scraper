# ADR-0003: Consolidated Cloud Proxy Bridge Strategy
Date: 2026-03-08
Status: ACCEPTED

## Context
The Carlist scraper is hosted on a DigitalOcean (DO) Droplet (`143.198.205.131`), while the mobile egress gateway is provided by an Android phone connected via Tailscale. Direct connections from the DO Droplet to the phone's Tailscale IP (`REDACTED_PRIVATE_VALUE`) proved unstable due to Tailscale NAT traversal issues and phone sleep states. 

A high-performance SOCKS5 bridge was previously established on an Oracle VPS (`140.245.106.23`) to solve this, but the DO scraper was not yet configured to utilize it. Additionally, the Oracle bridge port (1080) was initially exposed to the public internet, attracting botnet abuse.

## Decision
1. **Bridge Consolidation**: All automated scrapers (specifically the one on the DO Droplet) will route their traffic through the Oracle VPS SOCKS5 bridge (`REDACTED_PRIVATE_VALUE:1080`) instead of connecting directly to the Android phone.
2. **Security Hardening**: Access to the Oracle Proxy port (1080) is strictly limited via `iptables` to:
   - User Home IP (`161.142.140.92`)
   - Tailscale Subnet (`REDACTED_PRIVATE_VALUE/10`)
   - Localhost (`127.0.0.1`)
3. **Keep-Alive**: A dedicated watchdog on the Oracle VPS (`tailscale_heartbeat.sh`) pings the Android phone every minute to prevent Tailscale connection latency/timeout.

## Consequences
### Makes easier:
- **Centralized Monitoring**: Oracle VPS logs now provide a single source of truth for all proxy traffic.
- **Stability**: The Oracle VPS has better peering with both DigitalOcean and the Tailscale exit node than the DO-to-Phone direct path.

### Makes harder:
- **Latency**: Introduces an extra hop (DO -> Oracle -> Phone -> Target).
- **Dependency**: Scraper success now depends on the health of both the DO and Oracle VPS instances.

### Trade-offs accepted:
- Accept slight latency increase for massive gains in connection reliability and security (IP whitelisting).
