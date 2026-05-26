# JAAI Project Wiki

## Overview

JAAI is a small, practical AI workspace built around a Flask backend and a browser-based chat interface. It is designed to feel approachable rather than over-engineered: you type a prompt, the app sends it to an Ollama-compatible model, and the response is streamed back into a chat interface where it can be saved, revisited, and attached to files.

At its core, JAAI is a local-first assistant with a few deliberate extras:

- local chat history and user accounts
- optional web search for live context
- file upload support for document-aware responses
- a desktop wrapper that opens the web app inside a PyQt browser window
- settings for model selection, endpoint selection, and search visibility

This makes it feel less like a generic demo and more like a usable personal AI tool.

## What the app is trying to be

JAAI sits somewhere between a chat interface and a lightweight workspace. It is not trying to be a full production-grade AI platform. Instead, it aims to provide a clean way to:

1. talk to a local model quickly
2. keep chats organized over time
3. use files as context when needed
4. optionally enrich answers with web results
5. run as either a browser app or a desktop shell

That focus is what gives the project a straightforward identity.

## The high-level architecture

JAAI has three layers:

### 1. Backend

The Flask app in [app.py](app.py) handles:

- authentication and session management
- database models for users, chats, and settings
- chat storage and encryption
- Ollama API communication
- file parsing and prompt preparation
- web search orchestration
- streaming responses back to the browser

### 2. Frontend

The main UI is rendered by the template in [templates/index.html](templates/index.html), with client behavior driven by [static/script.js](static/script.js). The browser side is responsible for:

- loading models and chat history
- rendering messages
- submitting prompts
- handling uploads
- showing token usage
- displaying search results in the thinking panel
- keeping the current chat selected

### 3. Desktop shell

The desktop wrapper in [desktop.py](desktop.py) starts the Flask server if needed and embeds the app inside a PyQt browser window. This lets the project behave like a native desktop utility without requiring a separate frontend build.

## Project structure

Here is the practical shape of the repository:

- [app.py](app.py) — main Flask application and business logic
- [dbinit.py](dbinit.py) — creates the SQLite tables
- [desktop.py](desktop.py) — desktop wrapper using PyQt
- [templates/index.html](templates/index.html) — main web page
- [templates/settings.html](templates/settings.html) — settings page
- [static/script.js](static/script.js) — browser-side chat and UI logic
- [static/style.css](static/style.css) — styles
- [req.txt](req.txt) — Python dependencies
- [.env.example](.env.example) — environment template
- [README.md](README.md) — short install and run guide

## How the backend works

### Flask application setup

The application is created in [app.py](app.py). It uses Flask, Flask-Login, Flask-SQLAlchemy, Flask-WTF, and a few helpers for encryption and token handling.

Important configuration values are loaded from environment variables:

- `SECRET_KEY`
- `CHAT_ENCRYPTION_KEY`
- `DATABASE_URL`
- `OLLAMA_URL`
- `DEFAULT_MODEL`
- `FLASK_HOST`
- `FLASK_PORT`
- `SERPAPI_KEY`

That matters because it means the app is not tied to one machine or one hardcoded secret. It can be configured cleanly for a local setup or a more public deployment.

### Database models

The app stores a small amount of structured data in SQLite. The main models are:

- `User` — account information
- `ApiEndpoint` — user-defined Ollama or API endpoints
- `UserSetting` — per-user preferences like search visibility and selected endpoint
- `UserDefaultModel` — the model a user wants to prefer
- `Chat` — one logical conversation
- `ChatMessage` — individual messages in a chat
- `DesktopLoginToken` — desktop authentication token records

The database is created by [dbinit.py](dbinit.py), which simply calls `db.create_all()` inside an application context.

### Encryption and session handling

Chat messages are not stored as plain text. The app uses Fernet encryption to store message content securely, with a prefix marker so the system can tell whether a stored message is encrypted or already plain text.

For desktop support, the app also stores a per-device login token. When the desktop app launches, it restores the user session automatically if the stored token is still valid and matches the current device.

This is one of the places where the app feels more complete than a basic demo.

## How the chatbot flow works

### 1. A user sends a prompt

A message enters the app from the browser through the `/generate` endpoint.

The browser sends a POST request that includes:

- the prompt text
- the selected model
- whether web search is enabled
- the current chat ID
- whether boost mode is active
- an optional attached file

### 2. The backend creates or reuses a chat

If the request includes a chat ID, the server checks whether that chat belongs to the authenticated user. If not, it creates a new chat.

If the user is not authenticated, the chat is not persisted in the same way. That keeps the app simple while still supporting guest use.

### 3. The user message is saved

The current prompt is stored in the database immediately, encrypted and tied to the active chat.

### 4. The chat history is loaded and trimmed

The server loads the current chat history, then trims it so the prompt does not grow too large. The current logic keeps a large but bounded context window.

### 5. Optional web search is performed

If web search is enabled, the app does the following:

1. generates a concise search query
2. calls SerpAPI with the query
3. collects the top search results
4. injects those results into the prompt context

This is done so the model can answer with extra grounding from live web content.

If no SerpAPI key is configured, the search path is skipped cleanly and the app still works.

### 6. The final prompt is built

The backend assembles a final prompt containing:

- the search context, if available
- the chat history
- the latest user request

That final prompt is what is sent to Ollama.

### 7. The model response is streamed back

The response is not buffered into one large reply before showing it. Instead, the backend streams each chunk as it arrives.

The browser then renders:

- normal response text as markdown
- thinking content in a collapsible panel
- token usage updates in the progress bar

This makes the UI feel much more live than a plain form submit.

### 8. The assistant reply is saved

Once the stream completes, the assistant response is stored in the database so the chat can be reopened later.

## Frontend behavior

### Main layout

The main page is split into two pieces:

- a left sidebar for chat history and account controls
- a main chat area for messages and input

The user can:

- switch chats
- start a new chat
- upload a file
- enable web search
- open model settings
- adjust thinking depth
- know how many tokens are being used

### Chat history

Chat history is loaded from `/chats` and rendered dynamically. Each chat item can be opened and deleted.

When a chat is opened, the browser fetches the full message list from `/chat/<id>` and renders it in order.

This gives the app a simple, persistent memory model without needing a heavy client-side store.

### Upload flow

When the user uploads a file, the selected file is shown in a small preview chip. The upload is sent with the same generate request, and the backend parses the file before building the final prompt.

The file parser supports a broad set of text-based extensions and also handles:

- `.docx`
- `.rtf`

That means the app can turn uploaded documents into prompt context rather than only treating them as attachments.

### Token UI

The token bar is updated in real time as the model streams content. The app tracks prompt tokens and completion tokens and shows a progress ratio against the selected model’s context window.

This is a small but useful touch because it helps users understand how much context they are consuming.

### Thinking panel

When search is enabled, the browser shows search results in a special thinking block before the final answer is rendered. That makes the flow feel transparent: users can see what the app used as grounding.

## Settings and preferences

The settings page is a useful part of the project because it gives users more control without pushing them into a complex configuration system.

### What can be configured

From the settings page, users can:

- add custom API endpoints
- select a preferred endpoint
- delete saved endpoints
- toggle whether the search-limit badge is visible
- save a preferred default model

### How endpoint selection works

The app keeps a user-specific `selected_api_endpoint_id`. When a user sends a prompt, the backend resolves the current Ollama URL from that endpoint. If no endpoint is selected, it falls back to the default local Ollama URL.

That makes it possible to point JAAI at different local models or environments without changing code.

## Desktop mode

The desktop wrapper is a nice design choice because it gives the project two ways to exist:

- as a browser-first web app
- as a self-contained desktop-style app

The desktop path works like this:

1. the PyQt script starts
2. it checks whether the Flask server is already running
3. if not, it launches the Flask app in a background thread
4. the browser widget opens `http://127.0.0.1:5000`
5. a custom title bar provides navigation and window controls

This is especially useful for people who want the app to feel less like a terminal tool and more like a normal desktop application.

## API surface

JAAI exposes a compact set of backend routes. These are the ones that matter most for the project’s behavior:

### Authentication

- `GET /login`
- `POST /login`
- `GET /signup`
- `POST /signup`
- `GET /logout`

### Main app

- `GET /`
- `GET /settings`
- `POST /settings`

### Chat and model routes

- `GET /models`
- `GET /default_model`
- `GET /chats`
- `GET /chat/<chat_id>`
- `DELETE /chat/<chat_id>`
- `POST /generate`
- `GET /ollama/pull/<path:model_name>`
- `GET /search_limit`

The most important route is `/generate`, because that is where prompts are prepared, processed, and streamed back.

## How file parsing works

The backend’s `parse_uploaded_file` function handles a mix of plain text and document formats.

### Supported plain-text style files

- `.txt`
- `.md`
- `.csv`
- `.json`
- `.jsonl`
- `.log`
- `.py`
- `.js`
- `.ts`
- `.jsx`
- `.tsx`
- `.html`
- `.htm`
- `.css`
- `.xml`
- `.yaml`
- `.yml`
- `.ini`
- `.toml`
- `.cfg`
- `.conf`
- `.c`
- `.cpp`
- `.h`
- `.hpp`
- `.java`
- `.rb`
- `.go`
- `.rs`
- `.php`
- `.swift`
- `.kt`
- `.kts`
- `.dart`
- `.sh`
- `.sql`

### Special formats

- `.docx` is extracted by reading `word/document.xml`
- `.rtf` is cleaned and flattened into plain text

After parsing, the file content is appended to the prompt so the model can respond based on the document content.

## How search works

Search is optional and deliberately isolated.

### Query generation

The app first asks Ollama to convert the user’s prompt into a short search query. That keeps the search side focused and avoids sending overly broad or messy queries.

### Search result fetch

The app then calls SerpAPI and retrieves a small list of organic results.

### Result injection

The returned snippets and titles are injected into the prompt so the model can answer using that live context.

This gives JAAI a useful middle ground: a local model for reasoning, plus live web results when the user needs up-to-date context.

## How data is stored

The app uses SQLite for simplicity. The main practical effect is that there is no external database dependency to manage.

Stored data includes:

- users
- chat titles
- chat messages
- saved API endpoints
- user preferences
- desktop login tokens

Because chat messages are encrypted, the data is easier to trust than a plain text demo store.

## What the app feels like in use

When used in practice, JAAI behaves like this:

1. launch the app
2. sign in or use a local session
3. type a prompt into the chat panel
4. optionally attach a file or enable search
5. watch the answer stream in
6. save the conversation for later

It is intentionally direct. There is no heavy dashboard, no complex workflow, and no dependency on a hosted backend.

That simplicity is part of its appeal.

## Security and operational notes

A few safety choices are built into the project:

- secrets are meant to be loaded from environment variables
- chat messages are encrypted before being saved
- desktop login tokens are tied to a device ID
- search is optional and can be disabled
- debug mode has been kept off in the final startup configuration

These are not exhaustive protections, but they are enough to make the project safer than a bare local demo.

## Known constraints

This project is useful, but it is not a full-scale AI platform. A few practical constraints are worth keeping in mind:

- it depends on a running Ollama-compatible endpoint
- the current search path depends on SerpAPI
- there is no separate production deployment setup yet
- the interface is intentionally lightweight rather than enterprise-grade
- there is no advanced multi-user admin layer

Those constraints are acceptable for a first public release because they keep the project focused.

## How to extend it

If you want to build on this project, the cleanest next steps are:

- add better model presets and role-based prompts
- create a proper document knowledge base
- improve the settings page and onboarding
- add export tools for chats
- add a Docker-based setup
- add better error messages and empty states
- add a real deployment guide

That keeps the project moving without changing its identity.

## Why this project is worth publishing

JAAI is worth sharing because it already has the pieces that matter for a small public demo:

- a real working backend
- a real user-facing interface
- persistent chat history
- file-aware prompting
- optional search
- desktop support

It does not need to be a perfect clone of something larger. It only needs to be clear about what it is and easy for someone to try.

## Final summary

JAAI is a lightweight local-first AI assistant that combines:

- Flask for the backend
- a browser-based chat UI
- SQLite for storage
- Ollama for model execution
- SerpAPI for optional search
- PyQt for desktop mode

It is not trying to be everything. It is trying to be a useful, understandable, personal AI tool. That is exactly why it is a good candidate for a public GitHub release.
