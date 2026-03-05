# Project Status
Last Updated: 2026-03-05 18:35

## Current State
The project has successfully transitioned from local Android proxying (Every Proxy) to a robust VPS-based SOCKS5 bridge.
- **VPS Bridge**: Active at `140.245.106.23:1080`.
- **Exit Node**: Tailscale Android Phone (`REDACTED_PRIVATE_VALUE`).
- **Routing**: Selective routing is implemented to prevent VPS-wide traffic slowdowns.

## What Is In Progress
- Final verification of local Mac connectivity once Tailscale is fixed/restarted.

## Architecture
- [VPS Bridge]: Uses `microsocks` for low memory footprint on 1GB VPS.
- [Policy Routing]: Isolates proxy traffic from system traffic via source-IP binding.

## What Has Been Tried and Abandoned
| Approach | Reason Abandoned | Date |
|----------|-----------------|------|
| Every Proxy App | Aggressive Android battery optimization caused frequent shutdowns. | 2026-03-05 |

## Active Constraints
- Oracle VPS only has 1GB RAM; avoid heavy proxy servers (like Squid).
- Do not set global Exit Node on VPS to preserve bandwidth for other projects.

## Environment Notes
- VPS Public IP: `140.245.106.23`
- SOCKS5 Port: `1080`
