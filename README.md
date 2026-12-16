# BazarBanAI (Beta Showcase)

BazarBanAI is an Android + Python backend project for market monitoring and AI-assisted signal workflows.
This repository is a **sanitized beta showcase** prepared for technical/product review (e.g., Claude for Startups application).

## What this project includes
- **Android app (Kotlin, MVVM, Room):** dashboards for crypto/forex/Tehran market views, charts, signal screens, and account flows.
- **Backend API (Python):** market ingestion, candle storage, signal engine, risk/portfolio rules, and notification pipeline.
- **Ops/panel scripts:** admin panel, updater services, and deployment/systemd units (secrets removed).
- **Research/shadow tooling:** isolated backtest/shadow evaluation scripts used for strategy validation.

## Architecture (high level)
- Mobile app syncs market/signal data from the backend and stores it locally in Room.
- Backend aggregates market data from multiple sources, normalizes symbols/time, and runs the signal lifecycle.
- Signal lifecycle includes pending/activation/TP-SL/expiry handling and journal/audit records.
- All timestamps in product logic are handled in Tehran time (UTC+3:30) at the UI/domain layer.

## Safety / privacy notes
This public beta copy intentionally excludes:
- API keys, tokens, passwords, private keys, keystores, and service-account credentials
- production databases, backups, logs, and user data
- server IPs/internal endpoints and deployment secrets

Configuration values are redacted as `REDACTED_*` / `example.com` placeholders.

## Status
Active development / testing build. The production codebase is private; this repo demonstrates engineering scope and implementation quality.

## Contact
For review access or questions: redacted@example.com
