from flask import Flask, render_template, request, jsonify, Response
import requests
from flask import stream_with_context
import json
from flask import current_app
import os
import re
import zipfile
from io import BytesIO
import xml.etree.ElementTree as ET
import base64
import hashlib
import secrets
from datetime import datetime, timedelta
from dotenv import load_dotenv

from serpapi import GoogleSearch
from flask import Flask, request, redirect, url_for
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from flask_wtf import CSRFProtect
from cryptography.fernet import Fernet, InvalidToken
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
import tiktoken

load_dotenv(dotenv_path=".env")

DEFAULT_OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
DEFAULT_MODEL = os.environ.get("DEFAULT_MODEL", "qwen3.5:0.8b")
FLASK_HOST = os.environ.get("FLASK_HOST", "0.0.0.0")
FLASK_PORT = int(os.environ.get("FLASK_PORT", "5000"))
SECRET_KEY = os.environ.get("SECRET_KEY", "change-me")
CHAT_ENCRYPTION_KEY = os.environ.get("CHAT_ENCRYPTION_KEY", SECRET_KEY)
DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///users.db")
SERPAPI_KEY = os.environ.get("SERPAPI_KEY")

current_model = DEFAULT_MODEL
chat_store = {}  # {user_id: [messages]}
app = Flask(__name__)
app.config['SECRET_KEY'] = SECRET_KEY
app.config['SQLALCHEMY_DATABASE_URI'] = DATABASE_URL
app.config['CHAT_ENCRYPTION_KEY'] = CHAT_ENCRYPTION_KEY
app.config['DESKTOP_MODE'] = os.environ.get('DESKTOP_MODE') == '1'
app.config['DESKTOP_TOKEN_TTL_DAYS'] = 30
app.config['SESSION_PERMANENT'] = True
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=30)
app.config['REMEMBER_COOKIE_DURATION'] = timedelta(days=30)
csrf = CSRFProtect(app)

db = SQLAlchemy(app)
login_manager = LoginManager(app)

# --- Model ---
class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True)
    password = db.Column(db.String(200))

class ApiEndpoint(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(150), nullable=False)
    url = db.Column(db.String(500), nullable=False)
    created_at = db.Column(db.DateTime, default=db.func.now())

class UserSetting(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), unique=True, nullable=False)
    selected_api_endpoint_id = db.Column(db.Integer, db.ForeignKey('api_endpoint.id'), nullable=True)
    show_search_limit = db.Column(db.Boolean, default=True, nullable=False)

class UserDefaultModel(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), unique=True, nullable=False)
    model_name = db.Column(db.String(200), nullable=False)

class Chat(db.Model):
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    title = db.Column(db.String(50), default="New Chat")
    created_at = db.Column(db.DateTime, default=db.func.now())

class ChatMessage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    chat_id = db.Column(db.Integer, db.ForeignKey('chat.id'))
    role = db.Column(db.String(10))
    content = db.Column(db.Text)


class DesktopLoginToken(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    device_id = db.Column(db.String(64), nullable=False)
    token_hash = db.Column(db.String(128), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, default=db.func.now(), nullable=False)
    last_used_at = db.Column(db.DateTime, nullable=True)
    revoked = db.Column(db.Boolean, default=False, nullable=False)

    __table_args__ = (
        db.UniqueConstraint('user_id', 'device_id', name='uq_desktop_token_user_device'),
    )


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


def get_serpapi_key():
    return SERPAPI_KEY


CHAT_ENCRYPTION_PREFIX = "enc:"


def get_chat_cipher():
    key_source = app.config.get('CHAT_ENCRYPTION_KEY') or app.config.get('SECRET_KEY', 'secret')
    key = hashlib.sha256(key_source.encode('utf-8')).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_text(plaintext):
    if plaintext is None:
        return ""

    if plaintext.startswith(CHAT_ENCRYPTION_PREFIX):
        return plaintext

    if plaintext == "":
        return ""

    encrypted = get_chat_cipher().encrypt(plaintext.encode('utf-8'))
    return f"{CHAT_ENCRYPTION_PREFIX}{encrypted.decode('utf-8')}"


def decrypt_text(stored):
    if stored is None:
        return ""

    if not stored.startswith(CHAT_ENCRYPTION_PREFIX):
        return stored

    encrypted_token = stored[len(CHAT_ENCRYPTION_PREFIX):]

    try:
        return get_chat_cipher().decrypt(encrypted_token.encode('utf-8')).decode('utf-8')
    except InvalidToken:
        return stored


def save_chat_message(chat_id, role, content):
    message = ChatMessage(
        chat_id=chat_id,
        role=role,
        content=encrypt_text(content)
    )
    db.session.add(message)
    db.session.commit()
    return message


def load_chat_messages(chat_id):
    messages = ChatMessage.query \
        .filter_by(chat_id=chat_id) \
        .order_by(ChatMessage.id) \
        .all()

    return [
        {"role": message.role, "content": decrypt_text(message.content)}
        for message in messages
    ]


def normalize_ollama_url(url):
    if not url:
        return ""

    normalized = url.strip().rstrip("/")
    if not normalized:
        return ""

    for suffix in ("/api", "/api/generate", "/api/tags"):
        if normalized.endswith(suffix):
            normalized = normalized[: -len(suffix)]
            break

    return normalized


def get_desktop_device_id_path():
    os.makedirs(app.instance_path, exist_ok=True)
    return os.path.join(app.instance_path, 'desktop_device_id')


def get_desktop_auth_path():
    os.makedirs(app.instance_path, exist_ok=True)
    return os.path.join(app.instance_path, 'desktop_auth.json')


def get_desktop_device_id():
    path = get_desktop_device_id_path()
    if os.path.exists(path):
        try:
            with open(path, 'r', encoding='utf-8') as fh:
                device_id = fh.read().strip()
            if device_id:
                return device_id
        except Exception:
            pass

    device_id = secrets.token_hex(16)
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(device_id)
    return device_id


def hash_desktop_token(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def read_desktop_auth_file():
    path = get_desktop_auth_path()
    if not os.path.exists(path):
        return {}

    try:
        with open(path, 'r', encoding='utf-8') as fh:
            payload = json.load(fh)
        if isinstance(payload, dict):
            return payload
    except Exception:
        clear_desktop_login_token()

    return {}


def write_desktop_auth_file(token, device_id):
    with open(get_desktop_auth_path(), 'w', encoding='utf-8') as fh:
        json.dump({'token': token, 'device_id': device_id}, fh)


def get_legacy_desktop_serializer():
    return URLSafeTimedSerializer(app.config['SECRET_KEY'])


def legacy_desktop_token_to_user_id(token):
    try:
        payload = get_legacy_desktop_serializer().loads(token, max_age=app.config['DESKTOP_TOKEN_TTL_DAYS'] * 24 * 60 * 60)
    except (BadSignature, SignatureExpired):
        return None

    user_id = payload.get('user_id')
    if not user_id:
        return None

    user = User.query.get(int(user_id))
    if not user:
        return None

    return user.id


def save_desktop_login_token(user_id):
    if not app.config.get('DESKTOP_MODE'):
        return None

    device_id = get_desktop_device_id()
    token = secrets.token_urlsafe(48)
    token_hash = hash_desktop_token(token)

    record = DesktopLoginToken.query.filter_by(user_id=user_id, device_id=device_id).first()
    if record:
        record.token_hash = token_hash
        record.revoked = False
        record.last_used_at = db.func.now()
    else:
        record = DesktopLoginToken(
            user_id=user_id,
            device_id=device_id,
            token_hash=token_hash,
            revoked=False,
        )
        db.session.add(record)

    db.session.commit()
    write_desktop_auth_file(token, device_id)
    return token


def clear_desktop_login_token():
    payload = read_desktop_auth_file()
    device_id = payload.get('device_id')

    if device_id:
        DesktopLoginToken.query.filter_by(device_id=device_id).update({DesktopLoginToken.revoked: True})
        db.session.commit()

    path = get_desktop_auth_path()
    if os.path.exists(path):
        os.remove(path)


def restore_desktop_login():
    if not app.config.get('DESKTOP_MODE') or current_user.is_authenticated:
        return

    payload = read_desktop_auth_file()
    token = payload.get('token')
    device_id = payload.get('device_id')

    if not token:
        return

    stored_device_id = get_desktop_device_id()
    if device_id and device_id != stored_device_id:
        clear_desktop_login_token()
        return

    token_hash = hash_desktop_token(token)
    record = DesktopLoginToken.query.filter_by(token_hash=token_hash, device_id=stored_device_id, revoked=False).first()

    if not record:
        legacy_user_id = legacy_desktop_token_to_user_id(token)
        if legacy_user_id is None:
            clear_desktop_login_token()
            return

        new_token = save_desktop_login_token(legacy_user_id)
        if new_token is None:
            clear_desktop_login_token()
            return

        token_hash = hash_desktop_token(new_token)
        record = DesktopLoginToken.query.filter_by(token_hash=token_hash, device_id=stored_device_id, revoked=False).first()

        if not record:
            clear_desktop_login_token()
            return

    if record.user_id is None:
        clear_desktop_login_token()
        return

    age = datetime.utcnow() - record.created_at.replace(tzinfo=None)
    if age > timedelta(days=app.config['DESKTOP_TOKEN_TTL_DAYS']):
        clear_desktop_login_token()
        return

    user = User.query.get(record.user_id)
    if not user:
        clear_desktop_login_token()
        return

    record.last_used_at = db.func.now()
    db.session.commit()
    login_user(user, remember=True)


def get_or_create_user_setting(user):
    if not user or not user.is_authenticated:
        return None

    setting = UserSetting.query.filter_by(user_id=user.id).first()
    if not setting:
        setting = UserSetting(user_id=user.id, show_search_limit=True)
        db.session.add(setting)
        db.session.commit()

    return setting


def get_user_ollama_url(user=None):
    if not user or not user.is_authenticated:
        return DEFAULT_OLLAMA_URL

    setting = get_or_create_user_setting(user)
    if not setting:
        return DEFAULT_OLLAMA_URL

    if setting.selected_api_endpoint_id:
        endpoint = ApiEndpoint.query.get(setting.selected_api_endpoint_id)
        if endpoint:
            normalized = normalize_ollama_url(endpoint.url)
            if normalized:
                return normalized

    return DEFAULT_OLLAMA_URL


def get_user_show_search_limit(user=None):
    if not user or not user.is_authenticated:
        return True

    setting = get_or_create_user_setting(user)
    return bool(setting.show_search_limit)


def get_user_default_model(user=None):
    if not user or not user.is_authenticated:
        return None

    preference = UserDefaultModel.query.filter_by(user_id=user.id).first()
    return preference.model_name if preference else None


def count_tokens(text, model="gpt-3.5-turbo"):
    try:
        enc = tiktoken.encoding_for_model(model)
    except:
        enc = tiktoken.get_encoding("cl100k_base")

    return len(enc.encode(text))

@app.route("/")
def index():
    return render_template("index.html", show_search_limit=get_user_show_search_limit(current_user))

@app.route('/signup', methods=['GET'])
def signup_render():
    if current_user.is_authenticated:
        return redirect("/")
    else:
        return render_template('register.html') 
@app.route('/login', methods=['GET'])
def login_render():
    if current_user.is_authenticated:
        return redirect("/")
    else:
        return render_template('login.html') 




# USER 
@app.before_request
def desktop_restore_login():
    if request.path in ('/logout', '/login', '/signup'):
        return

    restore_desktop_login()


@app.route('/signup', methods=['POST'])
def signup():
    username = request.form['username']
    password = generate_password_hash(request.form['password'])

    user = User(username=username, password=password)
    db.session.add(user)
    db.session.commit()
    login_user(user, remember=True)
    if app.config.get('DESKTOP_MODE'):
        save_desktop_login_token(user.id)
    return redirect("/")

@app.route('/login', methods=['POST'])
def login():
    user = User.query.filter_by(username=request.form['username']).first()

    if user and check_password_hash(user.password, request.form['password']):
        login_user(user, remember=True)
        if app.config.get('DESKTOP_MODE'):
            save_desktop_login_token(user.id)
        return redirect("/")

    return "Invalid credentials"

@app.route('/')
@login_required
def dashboard():
    return redirect("/")

@app.route('/logout')
@login_required
def logout():
    clear_desktop_login_token()
    logout_user()
    return redirect("/")


@app.route('/settings', methods=['GET', 'POST'])
@login_required
def settings():
    setting = get_or_create_user_setting(current_user)
    endpoints = ApiEndpoint.query.filter_by(user_id=current_user.id).order_by(ApiEndpoint.created_at.desc()).all()
    selected_endpoint = None

    if setting and setting.selected_api_endpoint_id:
        selected_endpoint = ApiEndpoint.query.get(setting.selected_api_endpoint_id)

    error = None

    if request.method == 'POST':
        action = request.form.get('action')

        if action == 'save_endpoint':
            name = (request.form.get('endpoint_name') or '').strip()
            url = normalize_ollama_url(request.form.get('endpoint_url') or '')

            if not name or not url:
                error = 'Please provide both a name and a valid API URL.'
            else:
                endpoint = ApiEndpoint(user_id=current_user.id, name=name, url=url)
                db.session.add(endpoint)
                if not setting.selected_api_endpoint_id:
                    setting.selected_api_endpoint_id = endpoint.id
                db.session.commit()
                return redirect(url_for('settings'))

        elif action == 'select_endpoint':
            endpoint_id = request.form.get('endpoint_id')
            endpoint = ApiEndpoint.query.filter_by(id=endpoint_id, user_id=current_user.id).first()
            if endpoint:
                setting.selected_api_endpoint_id = endpoint.id
                db.session.commit()
            return redirect(url_for('settings'))

        elif action == 'delete_endpoint':
            endpoint_id = request.form.get('endpoint_id')
            endpoint = ApiEndpoint.query.filter_by(id=endpoint_id, user_id=current_user.id).first()
            if endpoint:
                if setting.selected_api_endpoint_id == endpoint.id:
                    setting.selected_api_endpoint_id = None
                db.session.delete(endpoint)
                db.session.commit()
            return redirect(url_for('settings'))

        elif action == 'toggle_search_limit':
            setting.show_search_limit = request.form.get('show_search_limit') == 'on'
            db.session.commit()
            return redirect(url_for('settings'))

        elif action == 'save_default_model':
            model_name = (request.form.get('default_model') or '').strip()
            if model_name:
                preference = UserDefaultModel.query.filter_by(user_id=current_user.id).first()
                if preference:
                    preference.model_name = model_name
                else:
                    preference = UserDefaultModel(user_id=current_user.id, model_name=model_name)
                    db.session.add(preference)
                db.session.commit()
            return redirect(url_for('settings'))

        elif action == 'reset_default':
            setting.selected_api_endpoint_id = None
            db.session.commit()
            return redirect(url_for('settings'))

    return render_template(
        'settings.html',
        setting=setting,
        endpoints=endpoints,
        selected_endpoint=selected_endpoint,
        default_url=DEFAULT_OLLAMA_URL,
        default_model=get_user_default_model(current_user),
        error=error
    )


def generate_search_query(prompt, base_url=None):
    ollama_url = normalize_ollama_url(base_url or DEFAULT_OLLAMA_URL)
    r = requests.post(
        f"{ollama_url}/api/generate",
        json={
            "model": "qwen3.5:0.8b",
            "prompt": f"""
You are a web search query generator.

Your task is to convert a user's question into the most relevant search query.

Rules:
- Return ONLY the search query text.
- Do NOT include explanations, labels, prefixes, or quotes.
- Do NOT include symbols such as | : - or punctuation unless required in a name.
- Maximum length: 6 words.
- Prefer proper nouns, locations, institutions, or key entities mentioned in the question.
- Preserve important names exactly as written.
- If the question contains a specific place, organization, person, or product, prioritize those words.
- Do NOT broaden the topic or replace the subject with a generic concept.
- Do NOT introduce new topics not present in the user question.
- If the question is already a good search query, return it unchanged.
- If the question is vague, generate the most likely search phrase using the given words only.

Output format:
<search query only>
User question:
{prompt}

Search query:
""",
            "stream": False,
            "think": False
        }
    )

    return r.json()["response"].strip()
def search_web(query, results=20):
    output = []
    serpapi_key = get_serpapi_key()

    if not serpapi_key:
        return ""

    try:
        params = {
            "q": query,
            "api_key": serpapi_key,
            "engine": "google",
            "num": results
        }

        search = GoogleSearch(params)
        data = search.get_dict()

        organic_results = data.get("organic_results", [])[:results]
        
        # Fetch content from first 3 results for deeper context
        web_content = []
        for i, r in enumerate(organic_results[:3]):
            link = r.get("link", "")
            if link:
                try:
                    # Fetch webpage content using requests
                    headers = {
                        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                    }
                    response = requests.get(link, headers=headers, timeout=5)
                    if response.status_code == 200:
                        # Simple HTML stripping - get text content
                        from bs4 import BeautifulSoup
                        soup = BeautifulSoup(response.text, 'html.parser')
                        # Remove script and style elements
                        for script in soup(["script", "style"]):
                            script.decompose()
                        text = soup.get_text(separator=' ', strip=True)
                        # Limit text length
                        text = ' '.join(text.split())[:1500]
                        if text:
                            title = r.get("title", "")
                            web_content.append(f"--- Source {i+1}: {title} ---\n{text}\n")
                except Exception as e:
                    print(f"Error fetching {link}: {e}")
        
        # Add web content to output
        if web_content:
            output.append("=== WEB PAGE CONTENT ===")
            output.append("\n".join(web_content))
            output.append("=== SEARCH RESULTS ===\n")

        # Add traditional search results
        for r in organic_results:
            title = r.get("title", "")
            snippet = r.get("snippet", "")
            link = r.get("link", "")

            output.append(f"{title}\n{snippet}\nSource: {link}\n")

    except Exception as e:
        print("Search error:", e)

    return "\n".join(output)
# get installed models
@app.route("/models")
def models():
    ollama_url = get_user_ollama_url(current_user)

    try:
        r = requests.get(f"{ollama_url}/api/tags", timeout=5)
        data = r.json()

        models = [m["name"] for m in data.get("models", [])]
        if 'qwen3.5:0.8b' in models:
            models.remove('qwen3.5:0.8b')
            models.insert(0, "qwen3.5:0.8b")
        return jsonify(models)

    except Exception:
        return jsonify([])


@app.route("/default_model")
def default_model():
    return jsonify({"model": get_user_default_model(current_user)})


@app.route("/ollama/pull/<path:model_name>")
def ollama_pull(model_name):
    ollama_url = get_user_ollama_url(current_user)
    decoded_model = requests.utils.unquote(model_name)

    def generate():
        try:
            with requests.post(
                f"{ollama_url}/api/pull",
                json={"name": decoded_model, "stream": True},
                stream=True,
                timeout=60
            ) as response:
                for line in response.iter_lines(decode_unicode=True):
                    if not line:
                        continue
                    try:
                        payload = json.loads(line)
                    except Exception:
                        continue
                    yield f"data: {json.dumps(payload)}\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'status': 'error', 'message': str(exc)})}\n\n"

    return Response(generate(), mimetype="text/event-stream")


@app.route("/search_limit")
def search_limit():
    serpapi_key = get_serpapi_key()

    if not serpapi_key:
        return jsonify({
            "remaining": 0,
            "total": 0
        })

    r = requests.get(
        "https://serpapi.com/account",
        params={"api_key": serpapi_key}
    )

    data = r.json()

    total = data["searches_per_month"]
    used = data["total_searches_left"]
    # print(data)
    return jsonify({
        "remaining": used,
        "total": total
    })

 

def NameChat(prompt, base_url=None):
    ollama_url = normalize_ollama_url(base_url or DEFAULT_OLLAMA_URL)
    r = requests.post(
        f"{ollama_url}/api/generate",
        json={
            "model": "qwen3.5:0.8b",
            "prompt": f""" 
            Create a short, clear title for this chat based on the conversation content.

            Rules:
            - Maximum 40 characters
            - Return ONLY the title
            - No quotes
            - No extra text, labels, or explanations
            - Keep it concise and relevant

            Chat:
            {prompt}
            """,
            "stream": False,
            "think": False
        }
    )

    return r.json()["response"].strip()


def build_prompt(messages):
    prompt = ""

    for m in messages:
        role = m["role"]
        content = m["content"]

        if role == "user":
            prompt += f"User: {content}\n"
        elif role == "assistant":
            prompt += f"Assistant: {content}\n"

    
    return prompt

ALLOWED_UPLOAD_EXTENSIONS = {
    ".txt", ".md", ".docx", ".csv", ".json", ".jsonl", ".rtf", ".log",
    ".py", ".js", ".ts", ".jsx", ".tsx", ".html", ".htm", ".css", ".xml",
    ".yaml", ".yml", ".ini", ".toml", ".cfg", ".conf",
    ".c", ".cpp", ".h", ".hpp", ".java", ".rb", ".go", ".rs", ".php",
    ".swift", ".kt", ".kts", ".dart", ".sh", ".sql"
}
FILE_PARSE_LIMIT = 8000


def allowed_file(filename):
    return "." in filename and os.path.splitext(filename)[1].lower() in ALLOWED_UPLOAD_EXTENSIONS


def extract_docx_text(file_stream):
    try:
        file_stream.seek(0)
        with zipfile.ZipFile(file_stream) as docx_zip:
            xml_content = docx_zip.read("word/document.xml")

        namespaces = {
            'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
        }
        root = ET.fromstring(xml_content)
        paragraphs = []

        for paragraph in root.findall('.//w:p', namespaces):
            texts = [node.text for node in paragraph.findall('.//w:t', namespaces) if node.text]
            if texts:
                paragraphs.append(''.join(texts))

        return '\n'.join(paragraphs)
    except Exception:
        return ""


def extract_rtf_text(raw_text):
    try:
        stripped = re.sub(r'\\[a-zA-Z]+[0-9]*\s?', ' ', raw_text)
        stripped = re.sub(r'[{}]', ' ', stripped)
        return re.sub(r'\s+', ' ', stripped).strip()
    except Exception:
        return raw_text


def parse_uploaded_file(upload_file):
    filename = upload_file.filename or "uploaded_file"
    ext = os.path.splitext(filename)[1].lower()

    if not allowed_file(filename):
        return ""

    upload_file.stream.seek(0)
    if ext in {
        ".txt", ".md", ".csv", ".json", ".jsonl", ".log",
        ".py", ".js", ".ts", ".jsx", ".tsx", ".html", ".htm", ".css", ".xml",
        ".yaml", ".yml", ".ini", ".toml", ".cfg", ".conf",
        ".c", ".cpp", ".h", ".hpp", ".java", ".rb", ".go", ".rs", ".php",
        ".swift", ".kt", ".kts", ".dart", ".sh", ".sql"
    }:
        raw = upload_file.read()
        try:
            text = raw.decode("utf-8")
        except Exception:
            text = raw.decode("latin-1", errors="replace")
        return text

    if ext == ".docx":
        return extract_docx_text(upload_file.stream)

    if ext == ".rtf":
        raw = upload_file.read()
        try:
            text = raw.decode("utf-8", errors="ignore")
        except Exception:
            text = raw.decode("latin-1", errors="ignore")
        return extract_rtf_text(text)

    return ""

def trim_messages(messages, max_chars=8000):
    total = 0
    trimmed = []

    for m in reversed(messages):
        total += len(m["content"])
        if total > max_chars:
            break
        trimmed.insert(0, m)

    return trimmed
@app.route("/chats")
@login_required
def get_chats():
    chats = Chat.query\
        .filter_by(user_id=current_user.id)\
        .order_by(Chat.created_at.desc())\
        .all()

    data = []

    for c in chats:
        # get first message as title
        first_msg = ChatMessage.query\
            .filter_by(chat_id=c.id)\
            .order_by(ChatMessage.id)\
            .first()

        title = c.title

        data.append({
            "id": c.id,
            "title": title
        })

    return jsonify(data)
@app.route("/chat/<int:chat_id>")
@login_required
def get_chat(chat_id):
    return jsonify(load_chat_messages(chat_id))

@app.route("/chat/<int:chat_id>", methods=["DELETE"])
@login_required
def delete_chat(chat_id):
    chat = Chat.query.filter_by(id=chat_id, user_id=current_user.id).first()
    
    if not chat:
        return jsonify({"error": "Chat not found"}), 404
    
    # Delete all messages in the chat first
    ChatMessage.query.filter_by(chat_id=chat_id).delete()
    
    # Delete the chat itself
    db.session.delete(chat)
    db.session.commit()
    
    return jsonify({"success": True, "message": "Chat deleted"})
# generate text
@app.route("/generate", methods=["POST"])
def generate():
    if request.is_json:
        data = request.json
        prompt = data.get("prompt")
        model = data.get("model")
        use_search = data.get("search", False)
        think_level = data.get("think", "low")
        chat_id = data.get("chat_id")
        boost = data.get("boost")
        uploaded_file = None
    else:
        prompt = request.form.get("prompt")
        model = request.form.get("model")
        use_search = request.form.get("search") == "true"
        think_level = request.form.get("think", "low")
        chat_id = request.form.get("chat_id")
        boost = request.form.get("boost") == "true"
        uploaded_file = request.files.get("file")

    if uploaded_file and uploaded_file.filename:
        file_text = parse_uploaded_file(uploaded_file)[:FILE_PARSE_LIMIT]
        if file_text:
            prompt = (prompt or "").strip()
            prompt = f"{prompt}\n\nAttached file: {uploaded_file.filename}\n{file_text}\n\nPlease use the attached file content to answer the question."

    prompt = prompt or ""
    # print(boost)

    MODEL_CONTEXT = {
        "qwen3.5:0.8b": 32768
    }

    max_ctx = MODEL_CONTEXT.get(model, 4096)
    think = think_level != "off"

    user_id = current_user.id if current_user.is_authenticated else None
    ollama_url = get_user_ollama_url(current_user)

    # ✅ CREATE / GET CHAT PROPERLY
    chat = None

    if chat_id and user_id:
        chat = Chat.query.filter_by(id=chat_id, user_id=user_id).first()
    if not user_id:
        chat_id = None
    if not chat:
        chat = Chat(user_id=user_id)
        chat.title = NameChat(prompt, ollama_url)  # ❗ DO NOT pass chat_id
        db.session.add(chat)
        db.session.commit()
        chat_id = chat.id  # ✅ important

    # ✅ SAVE USER MESSAGE (use updated chat_id)
    save_chat_message(chat_id, "user", prompt)

    # ✅ LOAD HISTORY (ordered)
    history = load_chat_messages(chat_id)

    history = trim_messages(history)

    results = None
    search_results_structured = []
    # ================= SEARCH =================
    if use_search:
        query = generate_search_query(prompt, ollama_url)
        serpapi_key = get_serpapi_key()

        if serpapi_key:
            try:
                params = {
                    "q": query,
                    "api_key": serpapi_key,
                    "engine": "google",
                    "num": 5
                }
                search = GoogleSearch(params)
                data = search.get_dict()
                for r in data.get("organic_results", [])[:5]:
                    search_results_structured.append({
                        "title": r.get("title", ""),
                        "snippet": r.get("snippet", ""),
                        "link": r.get("link", "")
                    })
            except Exception as e:
                print("Search error:", e)

    search_section = ""
    if search_results_structured:
        # For prompt context
        results_text = "\n".join([
            f"{r['title']}\n{r['snippet']}\nSource: {r['link']}\n" for r in search_results_structured
        ])
        search_section = f"Use these search results if relevant:\n{results_text}\n\n"

    conversation_section = ""
    if history:
        conversation_section = f"Conversation:\n{build_prompt(history)}\n"

    final_prompt = f"""
You are a helpful assistant.

{search_section}{conversation_section}User: {prompt}
Assistant:
"""

    prompt_tokens = count_tokens(final_prompt)

    full_response = ""
    print(final_prompt)
    @stream_with_context
    def stream():
        nonlocal full_response
        yield json.dumps({
            "type": "meta",
            "chat_id": chat_id
        }) + "\n"
        generated_text = ""
        generated_tokens = 0
        if search_results_structured:
            # Send search results as a special thinking message
            yield json.dumps({
                "type": "thinking",
                "search_results": search_results_structured
            }) + "\n"
        if boost:
            thread = 3
        else:
            thread = 2
        InputJson = {"model": model, "prompt": final_prompt, "stream": True, "think": think, "options": {"num_thread": thread}}
        try:
            with requests.post(f"{ollama_url}/api/generate", json=InputJson, stream=True,) as r:
                for line in r.iter_lines(decode_unicode=True):
                    if line:
                        data = json.loads(line)

                        if "thinking" in data:
                            thinking_chunk = data["thinking"]
                            generated_text += thinking_chunk
                            yield json.dumps({
                                "type": "thinking",
                                "data": thinking_chunk
                            }) + "\n"

                        if "response" in data:
                            chunk = data["response"]
                            generated_text += chunk
                            full_response += chunk
                            generated_tokens = count_tokens(generated_text)
                            total_tokens = prompt_tokens + generated_tokens
                            yield json.dumps({
                                "type": "response",
                                "data": chunk,
                                "tokens": {
                                    "prompt": prompt_tokens,
                                    "completion": generated_tokens,
                                    "total": total_tokens,
                                    "max_context": max_ctx
                                }
                            }) + "\n"

                        if data.get("done"):
                            break

        except Exception as e:
            print("Stream error:", e)

        # ✅ SAVE AI RESPONSE TO DB
        with current_app.app_context():
            save_chat_message(chat_id, "assistant", full_response)
    return Response(stream(), mimetype="text/plain")
@app.errorhandler(400)
def bad_request(e):
    print("400 ERROR:", e)
    return "Bad Request", 400


with app.app_context():
    db.create_all()


def start():
    app.run(host=FLASK_HOST, port=FLASK_PORT, debug=False)

if __name__ == "__main__":
    app.run(host=FLASK_HOST, port=FLASK_PORT, debug=False)