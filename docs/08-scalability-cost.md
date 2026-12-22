# 08 — Scalability & Cost Model

## 8.1 Scaling principles

- **Stateless compute**: Orchestrator and workers hold no local session state → any pod can serve any call.
- **Externalize state**: Redis for sessions, Postgres for data, object store for recordings.
- **Event-driven**: heavy work (notifications, summaries, reminders) is asynchronous via the event bus.
- **Horizontal first**: scale out pods on queue depth / concurrent-call count; scale Postgres vertically + read replicas.
- **Backpressure**: cap concurrent calls per tenant; queue overflow → "please hold" or callback.

## 8.2 Scaling dimensions & tactics

| Dimension | Bottleneck | Tactic |
|-----------|-----------|--------|
| Concurrent calls | WebSocket connections | Stateless pods behind ingress; sticky not required (session in Redis) |
| ASR/TTS throughput | Provider rate limits | Multiple providers w/ fallback; negotiate throughput; own inference pool at scale |
| LLM throughput | RPM/TPM limits | Chosen fast/cheap model, caching, token caps, provider failover, request queue |
| DB writes | Slot booking contention | Unique index + row lock; read replicas for availability reads |
| Event backlog | Worker lag | Autoscale workers on queue depth; partition topics by tenant |
| Redis | Hot keys | Cluster; per-tenant key prefix; TTL; connection pooling |

## 8.3 Capacity plan

| Metric | MVP | Scale (Phase 4) |
|--------|-----|-----------------|
| Concurrent calls | 100 | 10,000 |
| Calls/day | 5,000 | 100,000 |
| Turns/call | 6 | 6 |
| LLM calls/day | ~30k (2–3/call) | ~600k |
| LLM tokens/day | ~7M | ~140M |
| DB writes/day | ~5k | ~100k |
| Event throughput | ~10/s | ~200/s |
| Recording storage/day | ~5 GB | ~100 GB (30-day lifecycle) |

**K8s sizing (illustrative)**:
- Orchestrator pod: 0.5 vCPU / 256 MB → ~200 calls/pod → 50 pods for 10k calls; HPA target 70% CPU + queue depth.
- Workers: scale on event backlog.
- Postgres: 8 vCPU / 32 GB primary + 2 read replicas at scale; consider partitioning `calls` and `appointments` by month.

## 8.4 Unit economics (per completed booking, illustrative)

> Prices are placeholders — validate with vendors in Phase 0.

| Cost item | MVP | Scale | Notes |
|-----------|-----|-------|-------|
| Inbound call minutes (telephony) | ₹0.6 | ₹0.4 | ~3 min/call; bulk rates drop |
| ASR (3 min audio) | ₹0.3 | ₹0.2 | Streaming, per-minute |
| TTS (spoken chars) | ₹0.2 | ₹0.12 | Per character |
| LLM (~1.3k tokens) | ₹0.001 | ₹0.0006 | Negligible after optimization |
| SMS/WhatsApp confirmation | ₹0.15 | ₹0.1 | Per message |
| Infra (compute+DB+Redis, amortized) | ₹0.1 | ₹0.04 | Shared across calls |
| **Total / booking** | **≈ ₹1.35** | **≈ ₹0.86** | Target ≤ ₹2 MVP, ≤ ₹0.8 scale |

**Insight**: LLM is < 0.1% of cost. Optimize **call duration (AHT)** and **telephony rates** for the real savings. Token optimization still matters for latency, provider rate limits, and scale headroom.

## 8.5 Revenue model (for context)

- SaaS subscription per clinic: ₹1,999–₹9,999/month based on call volume.
- Per-booking overage beyond included quota.
- Break-even: at ₹1.35/booking, a clinic paying ₹4,999 with ~1,000 bookings/month has ₹1,350 cost → healthy margin.

## 8.6 Cost controls

1. **Hard token budget per call** → deterministic fallback + handoff when exceeded.
2. **Max call duration** (e.g., 5 min) → polite wrap-up or handoff.
3. **Cache FAQ / greetings** → avoid paid calls.
4. **Provider failover by cost + availability** → route to cheapest healthy provider.
5. **Per-tenant quotas & alerts** → detect abuse / anomalies.
6. **Off-peak batch summaries** → use cheaper batch LLM APIs for non-live work.

## 8.7 Reliability & degradation ladder

```
LLM healthy ──▶ normal flow
LLM slow/fail ──▶ retry once (400ms) ──▶ deterministic templates ──▶ handoff
ASR fail ──▶ DTMF menu / "please repeat" ──▶ handoff
TTS fail ──▶ provider-native TTS ──▶ recorded prompts ──▶ handoff
DB fail ──▶ take message + callback promise ──▶ alert ops
Redis fail ──▶ in-memory session for single call (degraded, no HA)
Provider down ──▶ failover to secondary provider number
```

Every degradation path ends in **human handoff** — the caller is never dead-ended.

## 8.8 Monitoring & alerts

| Signal | Alert threshold |
|--------|-----------------|
| Answer rate | < 99% |
| p95 turn latency | > 1.2s (MVP) |
| LLM calls/turn | > 0.6 (optimization regression) |
| Cost/booking | > ₹2 |
| Handoff rate | > 30% |
| Double-booking | any (page immediately) |
| Provider errors | > 1% of calls |
| Event backlog | > 1,000 messages |

## 8.9 Disaster recovery

- Multi-AZ deployment; Postgres automatic failover; Redis cluster with replicas.
- Provider-level failover to secondary telephony number.
- Recordings in object storage with versioning; 30-day hot, then Glacier.
- Runbooks for: provider outage, DB failover, prompt regression rollback.
- RTO ≤ 15 min, RPO ≤ 1 min for appointment data (synchronous writes).
