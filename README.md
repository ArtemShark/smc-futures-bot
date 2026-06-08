# SMC Futures Bot

An algorithmic trading bot for Binance Futures Testnet that uses Smart Money Concepts (SMC) to find entry points for leveraged long and short positions. Trades 27 USDT-margined perpetual pairs with configurable risk management.

**Testnet only — no real money involved.**

## Strategy

The bot analyzes 15-minute candles and scores trade setups based on multiple SMC and technical confluences:

- **Market structure** — identifies trend via swing highs/lows and BOS (Break of Structure)
- **Order blocks** — detects unfilled institutional supply/demand zones with volume confirmation
- **Fair value gaps** — spots imbalances between candles
- **Liquidity sweeps** — catches stop hunts above/below recent ranges
- **BTC master filter** — blocks longs when BTC is bearish and shorts when BTC is bullish
- **EMA 50/200 crossover** — mandatory trend confirmation
- **RSI, MACD, ATR, volume** — additional confluence scoring
- **Candle patterns** — pin bars and engulfing patterns

A trade is only opened when the combined score meets a threshold (5-7 depending on BTC trend).

## Risk management

- Configurable risk per trade (default 2% of balance, max $100)
- Isolated margin with adjustable leverage (default 5x)
- Trailing stop loss: moves to breakeven at +2%, locks 40% profit at +5%, locks 60% at +8%
- Max 5 concurrent positions, max 3 in the same direction
- 30-minute cooldown per symbol between trades
- One new position per scan cycle

## Setup

```
pip install numpy pandas requests python-dotenv
cp .env.example .env    # add your Binance Futures Testnet API keys
python bot.py
```

Get testnet API keys at https://testnet.binancefuture.com (log in with GitHub).

## Tech

Python, Binance Futures REST API (raw HTTP + HMAC-SHA256 signing), pandas, NumPy
