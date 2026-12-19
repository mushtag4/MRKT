# MRKT — Phase 13 Dependency Map (Approved Sequential Order — DEC-13-05)

```mermaid
flowchart LR
    P1300["P13-00: Readiness (Git Review + DB Backup Plan)"] --> P1301["P13-01: FX Management UI"]
    P12["Phase 12: FX Foundation (COMPLETED & ACCEPTED)"] --> P1301
    P1301 --> P1302["P13-02: Global Kill Switch UI"]
    P09["Phase 09: Kill Switch Backend (DONE)"] --> P1302
    P1302 --> P1303["P13-03: Inventory & Manual Resale (Shared System)"]
    P12 --> P1303
    P1303 --> P1304["P13-04: Notifications (IN_APP Only)"]
    P1304 --> P1305["P13-05: Integration & Final Acceptance"]

    EXT1["BLOCKED: MRKT API (DEC-10-01)"] -.-> P14["Phase 14: External Connectors & Accounts"]
    EXT2["BLOCKED: Telegram MTProto (DEC-10-03)"] -.-> P14
    EXT3["BLOCKED: Portals API (DEC-10-04)"] -.-> P14
    EXT4["OPEN: OFFICIAL_RATE Provider (DEC-10-07)"] -.-> P14
    P14 -.-> P15["Phase 15: Execution Coordinator & 5 Purchase Wallets"]
```

## جدول الاعتماديات الصريحة
- **اعتماديات محلية مكتملة (متاحة الآن):**
  - Phase 07 (`Auth`, `RBAC`, `AuditService`) — `DONE & VERIFIED`
  - Phase 09 (`BuyRule`, `min_roi_pct`, `SystemControlState` Kill Switch Backend) — `DONE & VERIFIED`
  - Phase 12 (`fx_rate_snapshots`, `fx_transaction_links`, `/api/v1/fx/*`, `b4d2e8f1c903`) — `COMPLETED & ACCEPTED`
- **اعتماديات خارجية محجوبة (ليست مطلوبة لـ Phase 13):**
  - `MRKT API` (`DEC-10-01`) — `BLOCKED – EXTERNAL ACCESS REQUIRED`
  - `Telegram MTProto` (`DEC-10-03`) — `BLOCKED`
  - `Portals Partners API` (`DEC-10-04`) — `BLOCKED`
  - `OFFICIAL_RATE` live provider (`DEC-10-07`) — `NOT APPROVED`
  - Staging HTTPS domain for Tonkeeper (`P10.5`) — `BLOCKED`
