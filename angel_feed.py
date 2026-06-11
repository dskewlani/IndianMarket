"""
Angel One SmartAPI WebSocket (SmartStream) wrapper for live tick data.

Live data covers Equity (NSE), F&O (NFO), Currency (CDS), and MCX,
all through the same socket - just subscribe with the right exchange type.

Exchange type codes for subscription:
  1 = NSE_CM (equity cash)
  2 = NSE_FO (futures & options)
  3 = BSE_CM
  4 = BSE_FO
  5 = MCX_FO (commodity)
  7 = NCX_FO
  13 = CDE_FO (currency)
"""

import json
import threading
import time
import websocket

import config

EXCHANGE_TYPE = {
    "NSE_CM": 1,
    "NSE_FO": 2,
    "BSE_CM": 3,
    "BSE_FO": 4,
    "MCX_FO": 5,
    "CDE_FO": 13,
}


class AngelFeed:
    def __init__(self, jwt_token, api_key, client_id, feed_token, on_tick=None):
        self.jwt_token = jwt_token
        self.api_key = api_key
        self.client_id = client_id
        self.feed_token = feed_token
        self.on_tick = on_tick or (lambda tick: None)
        self.ws = None
        self.thread = None
        self._subscriptions = []  # list of (exchange_type, token)
        self.connected = False

    def _headers(self):
        return {
            "Authorization": f"Bearer {self.jwt_token}",
            "x-api-key": self.api_key,
            "x-client-code": self.client_id,
            "x-feed-token": self.feed_token,
        }

    def connect(self):
        self.ws = websocket.WebSocketApp(
            config.WS_FEED_URL,
            header=self._headers(),
            on_open=self._on_open,
            on_message=self._on_message,
            on_error=self._on_error,
            on_close=self._on_close,
        )
        self.thread = threading.Thread(target=self._run_forever, daemon=True)
        self.thread.start()

    def _run_forever(self):
        # ping_interval keeps the connection alive (server expects heartbeat)
        self.ws.run_forever(ping_interval=20, ping_payload="ping")

    def _on_open(self, ws):
        self.connected = True
        # resubscribe to anything queued before connection was open
        for exch_type, token in self._subscriptions:
            self._send_subscribe(exch_type, token)

    def _on_close(self, ws, *args):
        self.connected = False

    def _on_error(self, ws, error):
        print(f"[AngelFeed] error: {error}")

    def _on_message(self, ws, message):
        # Binary tick packets - parse per SmartAPI binary protocol
        try:
            tick = self._parse_binary(message)
            if tick:
                self.on_tick(tick)
        except Exception as e:
            print(f"[AngelFeed] parse error: {e}")

    def subscribe(self, exchange_type, tokens, mode=3):
        """mode: 1=LTP, 2=Quote, 3=SnapQuote (full depth)
        tokens: list of symbol token strings
        """
        for t in tokens:
            self._subscriptions.append((exchange_type, t))

        if self.connected:
            self._send_subscribe(exchange_type, tokens, mode)

    def _send_subscribe(self, exchange_type, tokens, mode=3):
        if isinstance(tokens, str):
            tokens = [tokens]
        msg = {
            "correlationID": "terminal",
            "action": 1,  # subscribe
            "params": {
                "mode": mode,
                "tokenList": [
                    {"exchangeType": exchange_type, "tokens": tokens}
                ],
            },
        }
        self.ws.send(json.dumps(msg))

    # ------------------------------------------------------------------
    # BINARY TICK PARSING (LTP / Quote / SnapQuote modes)
    # SmartAPI sends little-endian binary frames. Layout (Quote mode, mode=2/3):
    #   byte 0          : subscription mode
    #   byte 1          : exchange type
    #   bytes 2-26      : token (25 bytes, null-padded ASCII)
    #   bytes 27-34     : sequence number (int64)
    #   bytes 35-42     : exchange timestamp (int64, ms)
    #   bytes 43-50     : LTP (int64, paise -> divide by 100)
    #   ... further fields for volume, OI, depth in SnapQuote mode
    # ------------------------------------------------------------------
    def _parse_binary(self, message):
        if isinstance(message, str):
            return None  # text frames are control/heartbeat acks

        if len(message) < 51:
            return None

        import struct

        mode = message[0]
        exchange_type = message[1]
        token = message[2:27].split(b"\x00")[0].decode("ascii", errors="ignore")
        ltp = struct.unpack("<q", message[43:51])[0] / 100.0

        tick = {
            "mode": mode,
            "exchange_type": exchange_type,
            "token": token,
            "ltp": ltp,
        }

        # Quote/SnapQuote mode includes more fields
        if mode >= 2 and len(message) >= 123:
            tick["last_traded_qty"] = struct.unpack("<q", message[51:59])[0]
            tick["avg_traded_price"] = struct.unpack("<q", message[59:67])[0] / 100.0
            tick["volume_traded"] = struct.unpack("<q", message[67:75])[0]
            tick["total_buy_qty"] = struct.unpack("<d", message[75:83])[0]
            tick["total_sell_qty"] = struct.unpack("<d", message[83:91])[0]
            tick["open"] = struct.unpack("<q", message[91:99])[0] / 100.0
            tick["high"] = struct.unpack("<q", message[99:107])[0] / 100.0
            tick["low"] = struct.unpack("<q", message[107:115])[0] / 100.0
            tick["close"] = struct.unpack("<q", message[115:123])[0] / 100.0

        return tick

    def close(self):
        if self.ws:
            self.ws.close()
