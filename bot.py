import os
import sys
import json
import time
import hmac
import hashlib
import traceback
from datetime import datetime, timedelta
from urllib.parse import urlencode

import numpy as np
import pandas as pd
import requests

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

API_KEY = os.getenv("FUTURES_API_KEY", "")
API_SECRET = os.getenv("FUTURES_API_SECRET", "")

# Trading settings
SETTINGS = {
    'leverage': 5,
    'risk_per_trade_pct': 2.0,
    'max_risk_usd': 100,
    'rr_ratio': 3.0,
    'max_positions': 5,
    'timeframe': '15m',
    'lookback_candles': 300,
    'check_interval_sec': 15,
    'swing_lookback': 10,
    'ob_impulse_pct': 0.5,
    'min_sl_pct': 0.7,
    'max_sl_pct': 3.0,
    'margin_type': 'ISOLATED',
}

SYMBOLS = [
    'BTCUSDT', 'ETHUSDT', 'BNBUSDT', 'SOLUSDT', 'XRPUSDT',
    'DOGEUSDT', 'ADAUSDT', 'AVAXUSDT', 'LINKUSDT', 'DOTUSDT',
    'UNIUSDT', 'ATOMUSDT', 'FILUSDT', 'APTUSDT',
    'ARBUSDT', 'OPUSDT', 'SUIUSDT', 'INJUSDT', 'NEARUSDT',
    'LTCUSDT', 'BCHUSDT', 'ETCUSDT', 'XLMUSDT', 'ALGOUSDT',
    'TRXUSDT', 'AAVEUSDT', 'MKRUSDT',
]


# Binance Futures Testnet API Client

class BinanceFuturesTestnet:

    BASE_URL = "https://testnet.binancefuture.com"

    def __init__(self, api_key, api_secret):
        self.api_key = api_key
        self.api_secret = api_secret
        self.time_offset = 0
        self._sync_time()

    def _sync_time(self):
        try:
            r = requests.get(f"{self.BASE_URL}/fapi/v1/time")
            server_time = r.json()['serverTime']
            self.time_offset = server_time - int(time.time() * 1000)
            log(f"Time sync: offset = {self.time_offset}ms")
        except Exception as e:
            log(f"Time sync failed: {e}", "WARN")
            self.time_offset = 0

    def _sign(self, params):
        query = urlencode(params)
        return hmac.new(
            self.api_secret.encode(), query.encode(), hashlib.sha256
        ).hexdigest()

    def _timestamp(self):
        return int(time.time() * 1000) + self.time_offset

    def _headers(self):
        return {'X-MBX-APIKEY': self.api_key}

    def _public_get(self, endpoint, params=None):
        r = requests.get(f"{self.BASE_URL}{endpoint}", params=params)
        if r.status_code != 200:
            raise Exception(f"API Error {r.status_code}: {r.text}")
        return r.json()

    def _signed_request(self, method, endpoint, params=None):
        if params is None:
            params = {}
        params['timestamp'] = self._timestamp()
        params['recvWindow'] = 10000
        params['signature'] = self._sign(params)

        url = f"{self.BASE_URL}{endpoint}"
        r = method(url, params=params, headers=self._headers())
        if r.status_code != 200:
            raise Exception(f"API Error {r.status_code}: {r.text}")
        return r.json()

    def _signed_get(self, endpoint, params=None):
        return self._signed_request(requests.get, endpoint, params)

    def _signed_post(self, endpoint, params=None):
        return self._signed_request(requests.post, endpoint, params)

    def _signed_delete(self, endpoint, params=None):
        return self._signed_request(requests.delete, endpoint, params)

    # Public endpoints
    def get_klines(self, symbol, interval='15m', limit=200):
        return self._public_get('/fapi/v1/klines', {
            'symbol': symbol, 'interval': interval, 'limit': limit
        })

    def get_ticker_price(self, symbol):
        return self._public_get('/fapi/v1/ticker/price', {'symbol': symbol})

    def get_exchange_info(self):
        return self._public_get('/fapi/v1/exchangeInfo')

    # Account endpoints
    def get_account(self):
        return self._signed_get('/fapi/v2/account')

    def get_balance(self):
        for b in self._signed_get('/fapi/v2/balance'):
            if b['asset'] == 'USDT':
                return float(b['availableBalance'])
        return 0

    def get_positions(self):
        account = self.get_account()
        return [p for p in account.get('positions', []) if float(p['positionAmt']) != 0]

    # Trading endpoints
    def set_leverage(self, symbol, leverage):
        try:
            return self._signed_post('/fapi/v1/leverage', {
                'symbol': symbol, 'leverage': leverage
            })
        except Exception as e:
            log(f"Set leverage {symbol}: {e}", "WARN")

    def set_margin_type(self, symbol, margin_type='ISOLATED'):
        try:
            return self._signed_post('/fapi/v1/marginType', {
                'symbol': symbol, 'marginType': margin_type
            })
        except Exception as e:
            if 'No need to change' not in str(e):
                log(f"Margin type {symbol}: {e}", "WARN")

    def market_order(self, symbol, side, quantity):
        return self._signed_post('/fapi/v1/order', {
            'symbol': symbol, 'side': side, 'type': 'MARKET', 'quantity': quantity,
        })

    def cancel_all_orders(self, symbol):
        try:
            return self._signed_delete('/fapi/v1/allOpenOrders', {'symbol': symbol})
        except:
            pass


# Logging and State

LOG_FILE = "smc_futures_log.txt"
TRADES_FILE = "smc_futures_trades.json"
STATE_FILE = "smc_futures_state.json"


def log(msg, level="INFO"):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] [{level}] {msg}"
    print(line)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except:
        pass


def log_trade(data):
    trades = []
    if os.path.exists(TRADES_FILE):
        try:
            with open(TRADES_FILE, "r") as f:
                trades = json.load(f)
        except:
            pass
    trades.append(data)
    with open(TRADES_FILE, "w") as f:
        json.dump(trades, f, indent=2, default=str)


def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2, default=str)


def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r") as f:
                return json.load(f)
        except:
            pass
    return {}


# Market Data

def get_candles(client, symbol, interval='15m', limit=200):
    try:
        klines = client.get_klines(symbol, interval, limit)
        df = pd.DataFrame(klines, columns=[
            'ts', 'open', 'high', 'low', 'close', 'volume',
            'ct', 'qv', 'tc', 'tb', 'tq', 'ig'
        ])
        df['date'] = pd.to_datetime(df['ts'], unit='ms')
        for c in ['open', 'high', 'low', 'close', 'volume']:
            df[c] = df[c].astype(float)
        return df[['date', 'open', 'high', 'low', 'close', 'volume']].copy()
    except Exception as e:
        log(f"Failed to load candles {symbol}: {e}", "ERROR")
        return None


def get_btc_trend(client):
    try:
        klines = client.get_klines('BTCUSDT', '1h', 100)
        df = pd.DataFrame(klines, columns=[
            'ts', 'o', 'h', 'l', 'c', 'v', 'ct', 'qv', 'tc', 'tb', 'tq', 'ig'
        ])
        df['close'] = df['c'].astype(float)

        ema20 = df['close'].ewm(span=20, adjust=False).mean().iloc[-1]
        ema50 = df['close'].ewm(span=50, adjust=False).mean().iloc[-1]
        price = df['close'].iloc[-1]

        recent_change = (price - df['close'].iloc[-10]) / df['close'].iloc[-10] * 100

        if price > ema20 > ema50 and recent_change > 0.5:
            return 'bullish'
        elif price < ema20 < ema50 and recent_change < -0.5:
            return 'bearish'
        return 'neutral'
    except:
        return 'neutral'


# SMC Analysis

def analyze_smc(df, settings, btc_trend='neutral', open_longs=0, open_shorts=0):
    if df is None or len(df) < 100:
        return None

    df = df.copy()
    lb = settings['swing_lookback']
    n = len(df)
    max_same_dir = 3

    # 1. Swing points
    df['swing_high'] = False
    df['swing_low'] = False
    for i in range(lb, n - lb):
        window = df['high'].iloc[i - lb:i + lb + 1]
        if df['high'].iloc[i] == window.max():
            df.loc[df.index[i], 'swing_high'] = True
        window = df['low'].iloc[i - lb:i + lb + 1]
        if df['low'].iloc[i] == window.min():
            df.loc[df.index[i], 'swing_low'] = True

    # 2. Market structure (BOS detection)
    trend = 'neutral'
    last_sh = last_sl = None
    trend_changes = 0
    sh_idx = set(df[df['swing_high']].index)
    sl_idx = set(df[df['swing_low']].index)

    for i in range(n):
        old_trend = trend
        if i in sh_idx:
            val = df.loc[i, 'high']
            if last_sh and val > last_sh and trend != 'bullish':
                trend = 'bullish'
            last_sh = val
        if i in sl_idx:
            val = df.loc[i, 'low']
            if last_sl and val < last_sl and trend != 'bearish':
                trend = 'bearish'
            last_sl = val
        if trend == 'neutral' and last_sh and last_sl:
            trend = 'bullish' if df.loc[i, 'close'] > (last_sh + last_sl) / 2 else 'bearish'
        if old_trend != trend and old_trend != 'neutral':
            trend_changes += 1

    if trend_changes > 6:
        return None  

    # 3. EMA 50/200 (mandatory filter)
    df['ema50'] = df['close'].ewm(span=50, adjust=False).mean()
    df['ema200'] = df['close'].ewm(span=200, adjust=False).mean()
    price = df['close'].iloc[-1]
    ema_bull = df['ema50'].iloc[-1] > df['ema200'].iloc[-1] and price > df['ema50'].iloc[-1]
    ema_bear = df['ema50'].iloc[-1] < df['ema200'].iloc[-1] and price < df['ema50'].iloc[-1]

    # Direction filters (BTC trend + EMA + position limits)
    can_long = btc_trend != 'bearish' and ema_bull and open_longs < max_same_dir
    can_short = btc_trend != 'bullish' and ema_bear and open_shorts < max_same_dir

    if not can_long and not can_short:
        return None

    # 4. RSI
    delta = df['close'].diff()
    gain = delta.where(delta > 0, 0).rolling(14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
    df['rsi'] = 100 - (100 / (1 + gain / (loss + 1e-10)))
    rsi = df['rsi'].iloc[-1]
    rsi_long_ok = 30 < rsi < 60
    rsi_short_ok = 40 < rsi < 70

    # RSI divergence
    rsi_bull_div = rsi_bear_div = False
    if n > 30:
        window = df.iloc[-30:]
        price_lows = window['low'].rolling(5).min()
        rsi_lows = window['rsi'].rolling(5).min()
        if price_lows.iloc[-1] < price_lows.iloc[-15] and rsi_lows.iloc[-1] > rsi_lows.iloc[-15]:
            rsi_bull_div = True
        price_highs = window['high'].rolling(5).max()
        rsi_highs = window['rsi'].rolling(5).max()
        if price_highs.iloc[-1] > price_highs.iloc[-15] and rsi_highs.iloc[-1] < rsi_highs.iloc[-15]:
            rsi_bear_div = True

    # 5. Volume
    df['vol_sma'] = df['volume'].rolling(20).mean()
    vol = df['volume'].iloc[-1]
    avg_vol = max(df['vol_sma'].iloc[-1], 1)
    vol_strong = vol > avg_vol * 1.2
    vol_surge = vol > avg_vol * 2.0

    # 6. ATR
    tr = np.maximum(
        df['high'] - df['low'],
        np.maximum(abs(df['high'] - df['close'].shift(1)), abs(df['low'] - df['close'].shift(1)))
    )
    df['atr'] = tr.rolling(14).mean()
    atr = df['atr'].iloc[-1]
    atr_pct = (atr / price) * 100
    if atr_pct < 0.1:
        return None

    # 7. MACD histogram
    ema12 = df['close'].ewm(span=12, adjust=False).mean()
    ema26 = df['close'].ewm(span=26, adjust=False).mean()
    macd_line = ema12 - ema26
    macd_hist = macd_line - macd_line.ewm(span=9, adjust=False).mean()
    macd_bull = macd_hist.iloc[-1] > 0 and macd_hist.iloc[-1] > macd_hist.iloc[-2]
    macd_bear = macd_hist.iloc[-1] < 0 and macd_hist.iloc[-1] < macd_hist.iloc[-2]

    # 8. Candle patterns
    last = df.iloc[-1]
    prev = df.iloc[-2]
    body = abs(last['close'] - last['open'])
    wick_dn = min(last['close'], last['open']) - last['low']
    wick_up = last['high'] - max(last['close'], last['open'])

    pin_bull = wick_dn > body * 2 and wick_dn > wick_up * 2
    pin_bear = wick_up > body * 2 and wick_up > wick_dn * 2
    eng_bull = (prev['close'] < prev['open'] and last['close'] > last['open']
                and last['close'] > prev['open'] and last['open'] < prev['close'])
    eng_bear = (prev['close'] > prev['open'] and last['close'] < last['open']
                and last['close'] < prev['open'] and last['open'] > prev['close'])

    candle_long = pin_bull or eng_bull
    candle_short = pin_bear or eng_bear

    # 9. Session filter
    hour = df['date'].iloc[-1].hour
    active_session = 7 <= hour <= 21

    # 10. Order blocks
    bull_obs, bear_obs = [], []
    start = max(0, n - 150)
    for i in range(start + 3, n - 4):
        impulse_up = (df['close'].iloc[i + 4] - df['low'].iloc[i]) / df['low'].iloc[i] * 100
        impulse_dn = (df['high'].iloc[i] - df['close'].iloc[i + 4]) / df['high'].iloc[i] * 100
        imp_vol = df['volume'].iloc[i:i + 4].mean()
        local_vol = df['volume'].iloc[max(0, i - 20):i].mean() if i > 20 else avg_vol
        vol_ok = imp_vol > local_vol * 1.1

        if impulse_up > settings['ob_impulse_pct'] and vol_ok:
            for j in range(i, max(i - 4, start), -1):
                if df['close'].iloc[j] < df['open'].iloc[j]:
                    oh, ol = df['high'].iloc[j], df['low'].iloc[j]
                    mitigated = any(df['low'].iloc[k] < ol for k in range(j + 5, n - 1))
                    if not mitigated:
                        bull_obs.append({'h': oh, 'l': ol, 'str': impulse_up})
                    break

        if impulse_dn > settings['ob_impulse_pct'] and vol_ok:
            for j in range(i, max(i - 4, start), -1):
                if df['close'].iloc[j] > df['open'].iloc[j]:
                    oh, ol = df['high'].iloc[j], df['low'].iloc[j]
                    mitigated = any(df['high'].iloc[k] > oh for k in range(j + 5, n - 1))
                    if not mitigated:
                        bear_obs.append({'h': oh, 'l': ol, 'str': impulse_dn})
                    break

    # 11. FVG and liquidity sweeps
    has_bull_fvg = has_bear_fvg = sweep_low = sweep_high = False
    for i in range(max(2, n - 10), n):
        if df['low'].iloc[i] > df['high'].iloc[i - 2]:
            has_bull_fvg = True
        if df['high'].iloc[i] < df['low'].iloc[i - 2]:
            has_bear_fvg = True
    for i in range(max(21, n - 10), n):
        w = df.iloc[i - 20:i]
        if df['high'].iloc[i] > w['high'].max() and df['close'].iloc[i] < w['high'].max():
            sweep_high = True
        if df['low'].iloc[i] < w['low'].min() and df['close'].iloc[i] > w['low'].min():
            sweep_low = True

    # 12. Confluence scoring
    current_low = df['low'].iloc[-1]
    current_high = df['high'].iloc[-1]
    min_score = 7 if btc_trend == 'neutral' else 5

    def build_signal(direction, obs, fvg_flag, sweep_flag, rsi_ok, rsi_div,
                     macd_ok, candle_ok):
        for ob in reversed(obs):
            in_zone = (ob['l'] <= current_low <= ob['h'] or ob['l'] <= price <= ob['h']
                       if direction == 'long'
                       else ob['l'] <= current_high <= ob['h'] or ob['l'] <= price <= ob['h'])
            if not in_zone:
                continue

            if direction == 'long':
                sl = ob['l'] - atr * 0.5
                sl_pct = (price - sl) / price * 100
            else:
                sl = ob['h'] + atr * 0.5
                sl_pct = (sl - price) / price * 100

            if not (settings['min_sl_pct'] <= sl_pct <= settings['max_sl_pct']):
                continue

            score = 0
            conf = []

            score += 1; conf.append('Trend')
            score += 1; conf.append('OB')
            score += 1; conf.append('EMA')
            if fvg_flag:     score += 1; conf.append('FVG')
            if sweep_flag:   score += 1; conf.append('Sweep')
            if rsi_ok:       score += 1; conf.append(f'RSI:{rsi:.0f}')
            if rsi_div:      score += 2; conf.append('RSI-Div')
            if vol_strong:   score += 1; conf.append('Vol+')
            if vol_surge:    score += 1; conf.append('VolSurge')
            if macd_ok:      score += 1; conf.append('MACD')
            if candle_ok:    score += 1; conf.append('Candle')
            if active_session: score += 1; conf.append('Session')
            if ob.get('str', 0) > 1.0: score += 1; conf.append('StrongOB')
            conf.append(f'BTC:{btc_trend}')

            if score >= min_score:
                if direction == 'long':
                    tp = round(price + (price - sl) * settings['rr_ratio'], 8)
                else:
                    tp = round(price - (sl - price) * settings['rr_ratio'], 8)

                return {
                    'signal': direction, 'entry': price,
                    'sl': round(sl, 8), 'tp': tp,
                    'sl_pct': round(sl_pct, 2), 'trend': trend,
                    'score': score, 'conf': ' | '.join(conf),
                    'rsi': round(rsi, 1), 'atr_pct': round(atr_pct, 3),
                }
        return None

    if can_long and trend == 'bullish' and (has_bull_fvg or sweep_low):
        sig = build_signal('long', bull_obs, has_bull_fvg, sweep_low,
                           rsi_long_ok, rsi_bull_div, macd_bull, candle_long)
        if sig:
            return sig

    if can_short and trend == 'bearish' and (has_bear_fvg or sweep_high):
        sig = build_signal('short', bear_obs, has_bear_fvg, sweep_high,
                           rsi_short_ok, rsi_bear_div, macd_bear, candle_short)
        if sig:
            return sig

    return None


# Symbol Precision

def get_symbol_precision(exchange_info, symbol):
    for s in exchange_info.get('symbols', []):
        if s['symbol'] == symbol:
            min_qty = 0.001
            for f in s.get('filters', []):
                if f['filterType'] == 'LOT_SIZE':
                    min_qty = float(f.get('minQty', 0.001))
                    break
            return {
                'qty_precision': s.get('quantityPrecision', 3),
                'price_precision': s.get('pricePrecision', 2),
                'min_qty': min_qty,
            }
    return {'qty_precision': 3, 'price_precision': 2, 'min_qty': 0.001}


# Trailing Stop

def update_trailing_stop(pos, current_price):
    entry = pos['entry']
    sl = pos['sl']
    original_sl = pos.get('original_sl', sl)
    sl_distance = abs(entry - original_sl)

    if pos['side'] == 'long':
        profit_pct = (current_price - entry) / entry * 100
        if profit_pct >= 8.0:
            new_sl = entry + (current_price - entry) * 0.6
        elif profit_pct >= 5.0:
            new_sl = entry + (current_price - entry) * 0.4
        elif profit_pct >= 2.0:
            new_sl = entry + sl_distance * 0.05
        else:
            return sl
        return max(sl, new_sl)
    else:
        profit_pct = (entry - current_price) / entry * 100
        if profit_pct >= 8.0:
            new_sl = entry - (entry - current_price) * 0.6
        elif profit_pct >= 5.0:
            new_sl = entry - (entry - current_price) * 0.4
        elif profit_pct >= 2.0:
            new_sl = entry - sl_distance * 0.05
        else:
            return sl
        return min(sl, new_sl)


# Main Loop 

def main():
    print()
    print("=" * 55)
    print("  SMC FUTURES BOT — BINANCE FUTURES TESTNET")
    print("  Smart Money Concepts | Leverage Trading | Demo")
    print("=" * 55)
    print()

    if not API_KEY or not API_SECRET:
        print("API keys not set!")
        print("1. Go to https://testnet.binancefuture.com")
        print("2. Log in with GitHub and create API keys")
        print("3. Copy them into .env (see .env.example)")
        sys.exit(1)

    log("Connecting to Binance Futures Testnet...")
    client = BinanceFuturesTestnet(API_KEY, API_SECRET)

    try:
        balance = client.get_balance()
        log(f"Connected. Balance: ${balance:,.2f} USDT")
    except Exception as e:
        log(f"Connection failed: {e}", "ERROR")
        print("Check: are these FUTURES testnet keys (not spot testnet)?")
        sys.exit(1)

    log("Loading exchange info...")
    try:
        exchange_info = client.get_exchange_info()
    except:
        exchange_info = {'symbols': []}

    leverage = SETTINGS['leverage']
    log(f"Setting {leverage}x leverage for all pairs...")
    for symbol in SYMBOLS:
        try: client.set_margin_type(symbol, SETTINGS['margin_type'])
        except: pass
        try: client.set_leverage(symbol, leverage)
        except: pass

    log(f"Pairs: {len(SYMBOLS)} | Leverage: {leverage}x | Margin: {SETTINGS['margin_type']}")
    log(f"Risk: {SETTINGS['risk_per_trade_pct']}% (max ${SETTINGS['max_risk_usd']}) | RR: 1:{SETTINGS['rr_ratio']}")
    log("=" * 50)
    log("BOT STARTED. Ctrl+C to stop.")
    log("=" * 50)

    state = load_state()
    positions = state.get('positions', {})
    stats = state.get('stats', {'wins': 0, 'losses': 0, 'total_pnl': 0})
    last_signal_time = {}
    btc_trend = 'neutral'
    cycle = 0

    while True:
        try:
            cycle += 1

            if cycle % 100 == 0:
                client._sync_time()

            # 1. Check open positions (SL / TP / trailing)

            closed = []
            for sym, pos in list(positions.items()):
                try:
                    current_price = float(client.get_ticker_price(sym)['price'])
                except:
                    continue

                if 'original_sl' not in pos:
                    pos['original_sl'] = pos['sl']

                old_sl = pos['sl']
                pos['sl'] = update_trailing_stop(pos, current_price)
                if pos['sl'] != old_sl:
                    if pos['side'] == 'long':
                        profit_pct = (current_price - pos['entry']) / pos['entry'] * 100
                    else:
                        profit_pct = (pos['entry'] - current_price) / pos['entry'] * 100
                    log(f"[TRAIL] {sym} {pos['side'].upper()} | "
                        f"Profit: {profit_pct:+.1f}% | SL: ${old_sl:.4f} -> ${pos['sl']:.4f}")

                hit_sl = (current_price <= pos['sl']) if pos['side'] == 'long' else (current_price >= pos['sl'])
                hit_tp = (current_price >= pos['tp']) if pos['side'] == 'long' else (current_price <= pos['tp'])

                if hit_sl or hit_tp:
                    close_side = 'SELL' if pos['side'] == 'long' else 'BUY'
                    try:
                        client.market_order(sym, close_side, pos['qty'])
                    except Exception as e:
                        log(f"Error closing {sym}: {e}", "ERROR")

                    if pos['side'] == 'long':
                        pnl_pct = (current_price - pos['entry']) / pos['entry'] * 100
                    else:
                        pnl_pct = (pos['entry'] - current_price) / pos['entry'] * 100

                    pnl = pos['qty'] * pos['entry'] * (pnl_pct / 100)

                    if hit_tp:
                        result = 'TP'
                        stats['wins'] += 1
                    elif pnl_pct > 0:
                        result = 'TRAIL'
                        stats['wins'] += 1
                    else:
                        result = 'SL'
                        pnl = -pos['risk']
                        stats['losses'] += 1

                    stats['total_pnl'] += pnl
                    tag = "[WIN]" if result in ('TP', 'TRAIL') else "[LOSS]"
                    log(f"{tag} CLOSED {result}: {sym} {pos['side'].upper()}")
                    log(f"   Entry: ${pos['entry']:.4f} | Exit: ${current_price:.4f} | "
                        f"PnL: ${pnl:+.2f} ({pnl_pct:+.1f}%)")

                    log_trade({
                        'action': 'CLOSE', 'result': result, 'symbol': sym,
                        'side': pos['side'], 'entry': pos['entry'],
                        'exit': current_price, 'pnl': round(pnl, 2),
                        'time': datetime.now().isoformat(),
                    })
                    closed.append(sym)

            for sym in closed:
                del positions[sym]

            # 2. Scan for new signals 

            if btc_trend == 'neutral':
                max_pos = 3
                max_same_dir = 2
            else:
                max_pos = SETTINGS['max_positions']
                max_same_dir = 3

            opened_this_cycle = False

            if cycle % 5 == 1:
                try:
                    btc_trend = get_btc_trend(client)
                except:
                    btc_trend = 'neutral'

            if len(positions) < max_pos and not opened_this_cycle:
                for symbol in SYMBOLS:
                    if opened_this_cycle or len(positions) >= max_pos:
                        break
                    if symbol in positions:
                        continue
                    if time.time() - last_signal_time.get(symbol, 0) < 1800:
                        continue

                    open_longs = sum(1 for p in positions.values() if p['side'] == 'long')
                    open_shorts = sum(1 for p in positions.values() if p['side'] == 'short')

                    if open_longs >= max_same_dir and open_shorts >= max_same_dir:
                        break

                    df = get_candles(client, symbol, SETTINGS['timeframe'], SETTINGS['lookback_candles'])
                    if df is None:
                        continue

                    signal = analyze_smc(df, SETTINGS, btc_trend, open_longs, open_shorts)
                    if signal is None:
                        continue

                    try:
                        balance = client.get_balance()
                        risk_usd = min(
                            balance * (SETTINGS['risk_per_trade_pct'] / 100),
                            SETTINGS['max_risk_usd']
                        )
                        if risk_usd < 1:
                            continue

                        sl_dist_pct = signal['sl_pct'] / 100
                        position_usd = (risk_usd / sl_dist_pct) if sl_dist_pct > 0 else 0
                        position_usd = min(position_usd, balance * leverage * 0.3)

                        prec = get_symbol_precision(exchange_info, symbol)
                        qty = round(position_usd / signal['entry'], prec['qty_precision'])

                        if qty < prec['min_qty'] or qty * signal['entry'] < 5:
                            continue

                        side_api = 'BUY' if signal['signal'] == 'long' else 'SELL'
                        sl_price = round(signal['sl'], prec['price_precision'])
                        tp_price = round(signal['tp'], prec['price_precision'])

                        log(f"--- SIGNAL: {signal['signal'].upper()} {symbol} "
                            f"[Score: {signal['score']}] ---")
                        log(f"   Confluences: {signal['conf']}")
                        log(f"   Entry: ${signal['entry']:.4f} | SL: ${sl_price} "
                            f"({signal['sl_pct']}%) | TP: ${tp_price}")
                        log(f"   Size: {qty} (~${qty * signal['entry']:.2f}) | "
                            f"Leverage: {leverage}x | Risk: ${risk_usd:.2f}")

                        order = client.market_order(symbol, side_api, qty)
                        fill_price = float(order.get('avgPrice', 0)) or signal['entry']
                        log(f"   [OK] Filled @ ${fill_price:.4f}")

                        positions[symbol] = {
                            'side': signal['signal'],
                            'entry': fill_price,
                            'sl': sl_price,
                            'tp': tp_price,
                            'qty': qty,
                            'risk': risk_usd,
                            'time': datetime.now().isoformat(),
                        }
                        last_signal_time[symbol] = time.time()
                        opened_this_cycle = True

                        log_trade({
                            'action': 'OPEN', 'symbol': symbol,
                            'side': signal['signal'], 'price': fill_price,
                            'qty': qty, 'leverage': leverage,
                            'sl': sl_price, 'tp': tp_price,
                            'risk': risk_usd, 'time': datetime.now().isoformat(),
                        })

                    except Exception as e:
                        log(f"Error opening {symbol}: {e}", "ERROR")

                    time.sleep(0.5)

            # 3. Status display

            if cycle % 10 == 0:
                try:
                    bal = client.get_balance()
                except:
                    bal = 0

                total = stats['wins'] + stats['losses']
                wr = (stats['wins'] / total * 100) if total > 0 else 0

                print(f"\n[STATUS] Balance: ${bal:,.2f} | PnL: ${stats['total_pnl']:+.2f} | "
                      f"W/L: {stats['wins']}/{stats['losses']} ({wr:.0f}%) | "
                      f"Open: {len(positions)} | BTC: {btc_trend}")

                for sym, p in positions.items():
                    try:
                        cp = float(client.get_ticker_price(sym)['price'])
                        if p['side'] == 'long':
                            upnl = (cp - p['entry']) / p['entry'] * 100 * leverage
                        else:
                            upnl = (p['entry'] - cp) / p['entry'] * 100 * leverage
                        trail = " [T]" if p.get('original_sl') and p['sl'] != p['original_sl'] else ""
                        tag = "[+]" if upnl > 0 else "[-]"
                        print(f"  {tag} {sym:<10} {p['side'].upper():<5} {upnl:>+7.2f}%{trail}")
                    except:
                        print(f"  [?] {sym:<10} {p['side'].upper()}")

            save_state({'positions': positions, 'stats': stats})
            time.sleep(SETTINGS['check_interval_sec'])

        except KeyboardInterrupt:
            log("Stopping bot...")
            save_state({'positions': positions, 'stats': stats})
            log(f"Saved. Positions: {len(positions)} | PnL: ${stats['total_pnl']:+.2f}")
            break
        except Exception as e:
            log(f"Error: {e}", "ERROR")
            log(traceback.format_exc(), "ERROR")
            save_state({'positions': positions, 'stats': stats})
            time.sleep(30)


if __name__ == "__main__":
    main()
