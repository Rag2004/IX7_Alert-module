# Alert Module is its own GitHub repo

This service listens to the Server stack Redis streams and the desk backend
snapshot, then pushes a closed set of sounds and messages. It does not place
orders and it does not call the broker.

## Layout

- Own `Dockerfile` (build from this repo root only)
- Zero source coupling to QuantEngine, RMS, TOE, or strategy
- Desk orchestration is docker compose via `ALERT_MODULE_DIR`

## Runtime contract

| Contract | Value |
|----------|--------|
| Health | `GET /health` on port 8014 |
| Live events | `WS /ws/alerts` |
| Message history | `GET /api/alerts/recent` (RMS, position mismatch, PnL mismatch only) |
| Sounds | `GET /sounds/broker-rms.mp3`, `entry-exit.mp3`, `target.mp3`, `sl.mp3` |
| Executions | Redis `stream:executions`, consumer group `alert-module` |
| RMS rejects | Redis `stream:rejections`, same group |
| Snapshot | `GET {BACKEND_URL}/api/reconciliation/broker-snapshot` on Server stack QuantEngine_Backend |
| Desk build | `ALERT_MODULE_DIR` pointing at this repo |

## Closed set

| Sound | Kind | Message |
|-------|------|---------|
| `broker-rms.mp3` | `rms`, `position_mismatch`, `pnl_mismatch` | Yes |
| `entry-exit.mp3` | `entry_exit` | No |
| `target.mp3` | `target` | No |
| `sl.mp3` | `sl` | No |

Nothing else is emitted. A filled ENTRY, and a filled EXIT that is not a target
or stop, uses `entry_exit`. Target tags are `LegTarget` and `Target`. Stop tags
are `LegSL`, `MateSL`, `PerLegSL`, `TrailStop`, `StopLoss`, and `PortfolioSL`.
Executions that are not `FILLED` are ignored.

PnL mismatch fires when `|desk total − broker total| > min(1000, 10% of |broker total|)`.
Position mismatch fires on any quantity delta. The snapshot's own `pnl_mismatch`
flag is not used.
