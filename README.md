# CryptoAlert Bot

A lightweight Telegram bot for crypto price alerts. Single file, two dependencies,
deploys on any VPS in minutes.

## Features

| Command | Description |
|---------|-------------|
| `/price BTC` | current price (multi: `/price BTC ETH SOL`) |
| `/funding BTC` | perpetual funding rate |
| `/alert BTC > 70000` | alert when price rises above |
| `/alert ETH < 3000` | alert when price drops below |
| `/alert BTC +5%` | alert on +5% move from now |
| `/alert BTC -5%` | alert on -5% move from now |
| `/list` | your active alerts |
| `/del 2` | delete alert #2 |

Multi-exchange via [ccxt](https://github.com/ccxt/ccxt): binance, bybit, okx, mexc, kucoin…
Alerts persist across restarts (per chat).

## Run

```bash
pip install -r requirements.txt
cp .env.example .env        # add BOT_TOKEN from @BotFather
export $(grep -v '^#' .env | xargs)
python bot.py
```

## Config (env)

| Var | Default | |
|-----|---------|--|
| `BOT_TOKEN` | — | required, from @BotFather |
| `EXCHANGE` | `binance` | any ccxt exchange id |
| `QUOTE` | `USDT` | quote currency |
| `POLL_SEC` | `20` | price check interval |

## Deploy 24/7 (systemd)

```ini
[Unit]
Description=CryptoAlert Bot
After=network-online.target

[Service]
WorkingDirectory=/opt/cryptoalert
EnvironmentFile=/opt/cryptoalert/.env
ExecStart=/usr/bin/python3 /opt/cryptoalert/bot.py
Restart=always

[Install]
WantedBy=multi-user.target
```

## License

MIT
