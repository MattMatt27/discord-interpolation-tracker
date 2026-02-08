# Interpolation Tracker

A Discord bot that automates the collection and organization of image interpolation experiments run through Midjourney, built to support the [Museum Interpolations](https://github.com/matthewflathers/library-of-babble) art project.

## What it does

Museum Interpolations generates hundreds of images per session — different artifact pairings, different weight ratios, different model versions. Managing that output by hand doesn't scale.

This bot monitors Discord channels where Midjourney threads are created, parses thread names to identify which artifacts are being blended (e.g., `G1 + G29`), and watches for emoji reactions that mark results worth keeping. When someone reacts to an image, the bot downloads it, files it by source pairing, and logs the full provenance: artifacts, weights, model version, who approved it, and when.

## How it works

1. **Thread monitoring** — Watches configured channels for threads named with artifact IDs (e.g., `G1 + T2`)
2. **Midjourney detection** — Identifies bot-generated images and extracts prompt weights and model version
3. **Reaction-based approval** — Any emoji reaction on a Midjourney output triggers download and tracking
4. **Organized storage** — Images saved as `{sources}_{weights}_{id}_v{n}.png` in per-thread directories
5. **Startup scan** — On launch, retroactively processes all existing threads (active and archived) for images with reactions

## Setup

```bash
# Clone and install
git clone <repo-url>
cd interpolation-tracker
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Configure
cp .env.example .env
# Edit .env with your Discord bot token and channel IDs

# Run
python interpelosi.py
```

### Discord bot permissions

The bot requires these intents:
- **Message Content** — to parse prompts for weights and version
- **Reactions** — to detect approval reactions

### Docker

```bash
docker compose up -d
```

## Configuration

See `.env.example` for all options:

| Variable | Description |
|----------|-------------|
| `DISCORD_TOKEN` | Discord bot token |
| `MIDJOURNEY_BOT_ID` | Midjourney bot's user ID (default: `936929561302675456`) |
| `MONITORED_CHANNELS` | Comma-separated channel IDs to watch |
| `OUTPUT_DIR` | Directory for downloaded images (default: `interpolation_outputs`) |

## Tech stack

Python, discord.py, Docker
