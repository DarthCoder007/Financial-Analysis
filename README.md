# Esvex · by ShevoDesign

AI-assisted stock (BIST, US) and fund (TEFAS) analysis: market data, technical indicators,
news sentiment and structured bullish/base/bearish scenarios.

> Analytical outputs are algorithmic scenarios, **not investment advice**.

Architecture, API contract and coding rules: see [CLAUDE.md](CLAUDE.md).

## Backend

```bash
cd backend
uv sync
uv run uvicorn app.main:app --reload     # http://localhost:8000/docs
uv run pytest                            # offline tests
uv run pytest -m live                    # tests against real providers (network)
uv run ruff check . && uv run ruff format --check . && uv run mypy app tests
uv run python -m app.scripts.export_openapi   # -> docs/openapi.json
```

Example requests:

```
GET /api/v1/health
GET /api/v1/assets/BIST:THYAO/prices?interval=1d&range=6mo
GET /api/v1/assets/NASDAQ:AAPL/indicators?interval=1d&range=6mo&set=rsi14,macd,bbands,sma50,ema200,atr14
```

## Mobile

```bash
cd backend && uv run uvicorn app.main:app --host 0.0.0.0 --port 8000   # reachable from a phone
cd mobile && npm install && npx expo start --lan                       # scan the QR code with Expo Go
```

The phone must be on the same Wi-Fi; the API address is derived from Metro's LAN IP.

### Android APK

```bash
npm install -g eas-cli
cd mobile
eas login
eas build -p android --profile preview     # cloud build; prints an install link / QR code
```

In the installed app open Settings → Sunucu Bağlantısı and enter the computer's current Wi-Fi address (`ipconfig`) if it is not the default in `app.json`. The
backend must run with `--host 0.0.0.0`. Plain HTTP is allowed for this LAN setup only.

## 🛠 Tech Stack

**Backend:** Python · FastAPI · SQLAlchemy + Alembic · Pydantic · pandas / numpy · APScheduler · Anthropic Claude API · pytest · ruff · mypy  
**Mobile:** TypeScript · React Native (Expo)  
**Data:** BIST & US equities, TEFAS funds, technical indicators, RSS news sentiment

## © License

Copyright © 2026 Necati Mehmet Yerdelen. **All rights reserved.**

This code is published for portfolio and review purposes only. No permission is granted to use, copy, modify or distribute it without the author's prior written consent.
