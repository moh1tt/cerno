---
title: Install
description: Run Cerno with Docker, or from source with uv.
---

Cerno runs on your own machine. With no keys it uses the bundled
[demo data](/cerno/providers/demo/); add free keys later in `.env`.

## Docker (recommended)

Needs Docker Desktop (macOS, Windows) or Docker Engine with the compose plugin (Linux).

```bash
git clone https://github.com/moh1tt/cerno && cd cerno
docker compose up
```

Open <http://localhost:3000>. Everything Cerno stores goes to `./data/local`; back up
by copying that folder. Keys and options come from `.env` (copy `.env.example`).

| Want                         | Do                                                                    |
| ---------------------------- | --------------------------------------------------------------------- |
| Run in the background        | `docker compose up -d`                                                |
| A different port             | `CERNO_PORT=3100` in `.env`                                           |
| Local Copilot (Ollama)       | `docker compose --profile llm up`                                     |
| Use Ollama already installed | `OLLAMA_BASE_URL=http://host.docker.internal:11434` in `.env`         |
| Access from your network     | `CERNO_PUBLISH=0.0.0.0` **and** `CERNO_PASSWORD=…` in `.env`          |
| Update                       | `git pull && docker compose up --build`                               |

The container listens on all interfaces internally, but compose publishes the port on
`127.0.0.1` only, so nothing outside your machine can reach it unless you change
`CERNO_PUBLISH`. If you do, always set `CERNO_PASSWORD`.

Without the repo:

```bash
docker run -p 127.0.0.1:3000:3000 -v cerno:/data ghcr.io/moh1tt/cerno
```

## From source (uv)

Needs [uv](https://docs.astral.sh/uv/) and Node 22+ (only to build the web UI once).

```bash
./cerno up          # macOS / Linux
.\cerno.ps1 up      # Windows PowerShell
```

The launcher builds the UI on first run, then starts the app on
<http://localhost:3000> and opens your browser. Data goes to `~/.cerno`
(`CERNO_DATA_DIR` to change). `./cerno dev` runs with hot reload and
`./cerno doctor` checks your setup.

## First run

The first time you open Cerno it asks how you'd like to start:

- **Explore demo** — simulated prices and real SEC data, no keys needed. Every screen works.
- **Connect data** — a short setup wizard: pick a preset (**Free starter** is about five
  minutes of free sign-ups), paste each key and press **Test**, then choose starter lists or
  import tickers (paste them, or a broker CSV with a *Symbol* column — only the tickers are
  kept). Every step can be skipped.

The last step starts a first sync and shows its progress; you can start exploring right away.
Background work is listed live in **Settings › Jobs** (also from the status bar).

You can reopen the wizard any time from the command palette (**Connect a data provider**)
or the demo banner. A key that passes **Test** is saved straight away.

## Settings › Providers

Each provider shows a status (Healthy, Degraded, Rate-limited or Off), what it supplies,
how many of today's free calls are used, and its last error. From there you can **Test**
a key, edit or forget it, or turn a provider off. Under **Routing** you choose which
provider answers first for each kind of data — drag them, or use the arrows; if the first
one fails or runs out of calls, the next one answers.

## Settings › Data health

Lists every dataset Cerno keeps — prices, fundamentals, news, factors, the graph — with its
row count, how recent its newest value is, which providers filled it, and simple sanity
checks (for example, price bars whose high is below their low, or graph links without a
cited source). **Sync now** refreshes a dataset when a sync job exists for it.

## Settings › Jobs

Background syncs run on a schedule (US Eastern time). The company list (**Universe**) refreshes
daily at 6:00 AM from SEC EDGAR — free, it only needs a contact email as its User-Agent — and
adds core ETFs and S&P 500 membership. **Sectors & industries** follows at 6:30 AM (see
[Sectors & industries](/cerno/taxonomy/)), and **FIGIs & security types** at 6:45 AM, which flags
ADRs and ETFs using [OpenFIGI](/cerno/providers/openfigi/), and **Fundamentals** at 7:00 AM (see
[Financial statements](/cerno/fundamentals/)), **Daily prices** on weekdays at 5:30 PM (see [Price history](/cerno/prices/)), plus the
**Filing watcher** every 10 minutes,
which refreshes a company's statements as soon as it files a 10-K or 10-Q. Under
**Schedules** you can run a job now, change when it runs, or turn it off; history is kept
across restarts, and a daily run that fails is retried twice (the 10-minute filing watcher
just runs again).

## Where your keys are kept

You can put keys in `.env` or enter them in the app (**Settings › Providers** or the setup
wizard). Either way they stay on your machine and are never sent to the browser or logged.

- **`.env` / environment variables** always win. The app shows these as
  "Managed by .env" and won't change them.
- **Keys entered in the app** are encrypted and saved in the data folder. The encryption
  key is kept in your OS keychain (macOS Keychain, Windows Credential Manager, or the
  Secret Service on Linux). In Docker, or with `CERNO_KEYRING=false`, it's kept in
  `secret.key` inside the data folder instead, readable only by you.

If you copy the data folder to another computer, keys entered in the app can't be
decrypted there unless `secret.key` came along; Cerno will ask you to enter them again.
