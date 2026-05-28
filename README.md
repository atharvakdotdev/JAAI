# JAAI  

JAAI (Just Another AI Interface) is a lightweight Flask-based AI assistant with local Ollama support, chat history, file upload parsing, optional web search, and a desktop wrapper.

## Features

- Local chat with Ollama
- User accounts and login
- Persistent chat history
- File upload and document parsing
- Optional web search via SerpAPI
- Desktop wrapper support
- Basic model and endpoint settings

## Requirements

- Python 3.12
- Ollama running locally (default URL: `http://127.0.0.1:11434`)
- Optional: SerpAPI key for web search

## Setup

```bash
python -m venv env
source env/bin/activate
pip install -r req.txt
cp .env.example .env
```

Edit `.env` and set at least:

- `SECRET_KEY`
- `CHAT_ENCRYPTION_KEY` (optional, defaults to `SECRET_KEY`)
- `SERPAPI_KEY` (optional, required for web search)
- `OLLAMA_URL` (optional)

## Initialize the database

```bash
python dbinit.py
```

## Run the app

```bash
python app.py
```

Then open:

- `http://127.0.0.1:5000`

## Desktop app

```bash
python desktop.py
```

## Notes

- If `SERPAPI_KEY` is not set, web search and search-limit features will be disabled.
- The app expects a local Ollama server or another compatible endpoint.
- The default database is SQLite and is stored in the app instance.

## Project guide

A detailed project walkthrough is available in [WIKI.md](WIKI.md).

#
