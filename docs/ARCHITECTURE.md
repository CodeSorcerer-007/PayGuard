# PayGuard Architecture & Trust Boundaries

```mermaid
flowchart LR
  subgraph Untrusted["Untrusted / Proposal Layer"]
    LLM["Agent (Scripted / Live Ollama / Compromised Sim)"]
    Pages["Mock Seller Pages (inert text notes)"]
  end

  subgraph Host["Trusted Local Host (Raspberry Pi 5 / Dev Laptop)"]
    API["FastAPI Single-Origin Server (auth, CSRF, Origin checks)"]
    Policy["Pure Policy Engine (evaluate_payment)"]
    DB[("SQLite WAL STRICT\n(FK ON, BEGIN IMMEDIATE)")]
    Bank["Private Mock Bank Ledger"]
    Audit["Hash-Chained Audit Log + Receipt Signer"]
    Bridge["Single-Process Serial Bridge (PG2 @ 115200)"]
    UI["Built React Console (web/dist)"]
  end

  subgraph Hardware["Physical Signer Boundary"]
    ESP_A["ESP32 A · PayGuard Key\n(Ed25519 in NVS, OLED, 4 Buttons, Stop Latch)"]
    ESP_B["ESP32 B · Substitution Test\n(Independent Ed25519, identity_test only)"]
  end

  Offline["Offline Verifier CLI\n(python -m payguard.verify)"]

  Pages -->|"Signed quote JSON only"| LLM
  LLM -->|"search_tickets / request_payment\n(opaque quote_id only)"| API
  UI <-->|"HTTP + CSRF / Auth WS"| API
  API --> Policy
  Policy --> DB
  DB --> Bank
  DB --> Audit
  API <--> Bridge
  Bridge <-->|"USB Serial PG2"| ESP_A
  Bridge -.->|"Swap rejected: DEVICE_KEY_MISMATCH"| ESP_B
  Audit -->|"evidence.json + trusted-public.json + checkpoint.json"| Offline
```

## Key Architectural Invariants

1. **Zero model spending authority:** The agent can only call `search_tickets(origin, destination, date, passengers)` and `request_payment(quote_id, task_id)`. Accounts, amounts, URLs, policies, signatures, and approval flags are never accepted from the model.
2. **Two distinct consent modes in one engine:**
   - **Approve a limit (`LIMIT`)**: Human reviews and signs a narrow delegated cap (seller, destination_ref, purpose, route, date, pax, ceiling, uses, expiry). Strict `"under ₹800"` encodes `79999` paise; inclusive `"up to ₹800"` encodes `80000` paise.
   - **Approve this ticket (`EXACT`)**: Human reviews and signs one checkout binding the canonical SHA-256 of the merchant-signed quote (`quote_sha256`), exact total including fees, and `uses=1`.
3. **Out-of-transaction human wait:** Database write locks (`BEGIN IMMEDIATE`) are **never** held while waiting for physical button input or serial I/O.
4. **Atomic final decision:** After acquiring `BEGIN IMMEDIATE`, PayGuard re-reads stop state, generation, device trust, spent-today (Asia/Kolkata day), merchant registry, quote validity, permission counters, and balance, conditionally updates uses/allowance/quote/balance (checking `rowcount == 1`), posts **one** ledger entry, appends the SHA-256 audit event, and seals the `RECEIPT_V1` in one commit.
5. **Single process owns USB serial:** `uvicorn` runs with `workers=1`. `SerialSignerTransport` owns the port on one dedicated background thread and never falls back to the simulator on disconnect or fault.
6. **Separate cryptographic roles:**
   - Signer key (ESP32 A NVS or isolated simulator seed) signs `PG2|...`, `PG2_ID|...`, `PG2_REC|...`
   - Independent ESP32 B key signs only `PG2_ID|...` with `role=identity_test`
   - Merchant keys (`redbus_demo`, `other_demo`) sign `QUOTE_V1`
   - Server receipt key signs `RECEIPT_V1` and `CHECKPOINT_V1`
