# NECTA results chatbot

Check Tanzania's national exam results by chat, on WhatsApp or on a website, in Swahili or English.

- **Student result:** type a candidate number such as `S0101/0023`.
- **School performance:** type a school's name or number.
- **Compare schools:** two schools, side by side.

| Exam | Years |
|---|---|
| Form 6 (ACSEE) | 2023 to 2026 |
| Form 4 (CSEE) | 2023 to 2025 |
| Form 2 (FTNA) | 2023 to 2025 |
| Standard 7 (PSLE) | 2025 and 2026 |

## Run it

You need [Docker](https://docs.docker.com/get-docker/).

```bash
git clone https://github.com/jovyinny/necta-whatsapp-chatbot.git
cd necta-whatsapp-chatbot
docker compose up --build
```

Open http://localhost:8000/health. `{"status":"ok"}` means it is running.

## Connect it to Sarufi

You need a [Sarufi](https://sarufi.io) account and a public https address for the bot.

1. Put your address in `Sarufi-data/flow.json`, in place of `https://REPLACE-WITH-YOUR-SERVER`.
2. Create a chatbot in Sarufi and import that file as its flow.
3. Copy the chatbot's webhook secret into a `.env` file next to `compose.yaml`, then start the bot again:

   ```text
   SARUFI_SIGNING_SECRET=your-webhook-secret
   ```

4. Connect your WhatsApp number or the web widget in Sarufi. The widget's greeting and buttons are in
   `Sarufi-data/widget-config.json`.
5. Say *Habari* to your bot.

## Settings

Only the first one is needed.

| Setting | Default | What it does |
|---|---|---|
| `SARUFI_SIGNING_SECRET` | none | Proves a message came from your Sarufi chatbot. |
| `REDIS_URL` | set by Docker Compose | Shared cache. Optional. |
| `DATA_DIR` | `/data` | Where results are saved. Mount a disk here so they survive a restart. |
| `PORT` | 8000 | Most hosts set this for you. |

## How it works

```text
WhatsApp or web widget  →  Sarufi  →  this bot  →  saved results, or NECTA
```

| To change | Open |
|---|---|
| What the bot says | `src/bot/texts.py` |
| What happens next in a chat | `src/bot/steps.py` |
| Exams and years | `src/results_catalog.py` |
| How NECTA is read | `src/crawler/` |

NECTA's site can take up to a minute to answer the first time. The bot then offers **Jaribu tena**
(Try again) and keeps fetching, and after that the saved result is instant.

The bot goes easy on NECTA's site: at most 2 connections and 5 requests a second, and a school's
results are read only when someone asks for them.

## Contribute

Issues and pull requests are welcome. Before opening one, run the checks with
[uv](https://docs.astral.sh/uv/):

```bash
uv sync
uv run ruff format .
uv run ruff check .
uv run python -m unittest discover -s tests
```

## Credits

Results come from [NECTA](https://www.necta.go.tz). The first version was built on
[NECTA-API](https://github.com/vincent-laizer/NECTA-API) by
[Vincent Laizer](https://github.com/vincent-laizer) and the
[Sarufi heyoo blueprint](https://github.com/Neurotech-HQ/sarufi-heyoo-blueprint).
