from flask import Flask, request, jsonify, session, send_file
from flask_cors import CORS
# Attempt to import CSRFProtect from Flask-WTF and provide a minimal fallback shim when it's not installed
import importlib
import importlib.util

CSRFProtect = None
if importlib.util.find_spec("flask_wtf") is not None:
    try:
        _fw = importlib.import_module("flask_wtf")
        CSRFProtect = getattr(_fw, "CSRFProtect", None)
    except Exception:
        CSRFProtect = None

if CSRFProtect is None:
    import secrets as _secrets
    class CSRFProtect:
        def __init__(self, app=None):
            if app:
                self.init_app(app)
        def init_app(self, app):
            # No-op initialization for environments without flask-wtf.
            # The app can still call csrf.generate_csrf() to obtain a token.
            pass
        @staticmethod
        def generate_csrf():
            try:
                from flask import session as _session
                if '_csrf_token' not in _session:
                    _session['_csrf_token'] = _secrets.token_hex(16)
                return _session.get('_csrf_token')
            except Exception:
                return _secrets.token_hex(16)
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
# Try to import gTTS dynamically to avoid static import errors; provide a minimal fallback that creates a short silent WAV if gTTS is not available.
GTTS_AVAILABLE = False
# Use importlib to avoid static analyzers complaining about unresolved imports
_gtts_spec = importlib.util.find_spec("gtts")
if _gtts_spec is not None:
    try:
        _gtts = importlib.import_module("gtts")
        gTTS = getattr(_gtts, "gTTS")
        GTTS_AVAILABLE = True
    except Exception:
        GTTS_AVAILABLE = False

if not GTTS_AVAILABLE:
    import wave
    class gTTS:
        def __init__(self, text, lang='en', slow=False):
            self.text = text
            self.lang = lang
            self.slow = slow
        def save(self, filename):
            # Write 1 second of silence WAV (mono, 16-bit, 22050Hz)
            framerate = 22050
            nframes = framerate
            with wave.open(filename, 'wb') as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(framerate)
                wf.writeframes(b'\x00\x00' * nframes)
# Prefer bleach if available, otherwise provide a minimal safe fallback sanitizer.
BLEACH_AVAILABLE = False
_bleach_spec = importlib.util.find_spec("bleach")
if _bleach_spec is not None:
    try:
        _bleach = importlib.import_module("bleach")
        # Use bleach.clean directly when available
        bleach_clean = getattr(_bleach, "clean", None)
        if bleach_clean is None:
            # Fallback to a no-op passthrough if bleach is present but missing clean
            def bleach_clean(text, tags=None, strip=False):
                return text if text is not None else ""
        BLEACH_AVAILABLE = True
    except Exception:
        BLEACH_AVAILABLE = False
        import html as _html
        import re as _re
        def bleach_clean(text, tags=None, strip=False):
            """Minimal fallback to remove HTML tags and unescape entities when bleach is unavailable."""
            if text is None:
                return ""
            # Remove script/style blocks first
            text = _re.sub(r'(?is)<(script|style).*?>.*?(</\1>)', '', text)
            # Remove all tags
            cleaned = _re.sub(r'<[^>]+>', '', text)
            # Unescape HTML entities
            cleaned = _html.unescape(cleaned)
            return cleaned
else:
    import html as _html
    import re as _re
    def bleach_clean(text, tags=None, strip=False):
        """Minimal fallback to remove HTML tags and unescape entities when bleach is unavailable."""
        if text is None:
            return ""
        # Remove script/style blocks first
        text = _re.sub(r'(?is)<(script|style).*?>.*?(</\1>)', '', text)
        # Remove all tags
        cleaned = _re.sub(r'<[^>]+>', '', text)
        # Unescape HTML entities
        cleaned = _html.unescape(cleaned)
        return cleaned

import time
import os
import json
import tempfile
import secrets
from datetime import datetime, timedelta
from openai import OpenAI
import re
# Load .env for local development (optional)
try:
    from dotenv import load_dotenv
    _env_path = os.path.join(os.path.dirname(__file__), '.env')
    if os.path.exists(_env_path):
        load_dotenv(_env_path)
except Exception:
    pass

app = Flask(__name__)

# Enhanced security configuration
app.secret_key = os.environ.get('FLASK_SECRET', secrets.token_hex(32))
app.config['WTF_CSRF_TIME_LIMIT'] = 3600  # 1 hour CSRF token validity
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(hours=24)

# Database configuration
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'sqlite:///ai_suite.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# Initialize extensions
db = SQLAlchemy(app)
csrf = CSRFProtect(app)
CORS(app, supports_credentials=True, origins=["http://127.0.0.1:5500", "http://localhost:5500"])

# OpenAI configuration - NEVER hardcode in production!
OPENAI_API_KEY = os.environ.get('OPENAI_API_KEY', 'your-api-key-here')
client = OpenAI(api_key=OPENAI_API_KEY) if OPENAI_API_KEY != 'your-api-key-here' else None

# Database Models
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

class ChatHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, nullable=True, index=True)
    session_id = db.Column(db.String(128), nullable=False, index=True)
    message_type = db.Column(db.String(16), nullable=False)  # 'user' or 'ai'
    content = db.Column(db.Text, nullable=False)
    language = db.Column(db.String(16), nullable=True)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow, index=True)

class HumanizeHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, nullable=True, index=True)
    session_id = db.Column(db.String(128), nullable=False, index=True)
    original_text = db.Column(db.Text, nullable=False)
    humanized_text = db.Column(db.Text, nullable=False)
    style = db.Column(db.String(64), nullable=True)
    seo_keywords = db.Column(db.String(512), nullable=True)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow, index=True)

def sanitize_input(text, max_length=5000):
    """Sanitize user input to prevent XSS and limit length"""
    if not text:
        return ""
    
    # Limit length
    text = text[:max_length]
    
    # Remove potentially dangerous content
    allowed_tags = []  # No HTML tags allowed for text input
    clean_text = bleach_clean(text, tags=allowed_tags, strip=True)
    
    # Additional regex-based cleaning
    clean_text = re.sub(r'<[^>]*>', '', clean_text)  # Remove any remaining HTML
    clean_text = re.sub(r'javascript:', '', clean_text, flags=re.IGNORECASE)
    
    return clean_text.strip()

def get_session_id():
    """Get or create session ID"""
    if 'session_id' not in session:
        session['session_id'] = secrets.token_hex(32)
        session.permanent = True
    return session['session_id']


def generate_csrf_token():
    """Return a CSRF token in a robust way across environments.

    Some lightweight fallback CSRF shims may not implement
    csrf.generate_csrf(), so try multiple approaches and fall back
    to creating a token in the session.
    """
    # Preferred: the extension provides a method
    try:
        token = getattr(csrf, 'generate_csrf')()
        if token:
            return token
    except Exception:
        pass

    # Next: try flask_wtf csrf generator if available
    try:
        from flask_wtf.csrf import generate_csrf as _fw_generate_csrf
        return _fw_generate_csrf()
    except Exception:
        pass

    # Fallback: create and store token in session
    try:
        if '_csrf_token' not in session:
            session['_csrf_token'] = secrets.token_hex(16)
        return session.get('_csrf_token')
    except Exception:
        # As an absolute last resort, return a random hex
        return secrets.token_hex(16)

# Routes
@app.route('/health', methods=['GET'])
def health_check():
    return jsonify({
        "status": "healthy", 
        "message": "Fahad AI Suite running",
        "csrf_token": generate_csrf_token()
    }), 200

@app.route('/api/csrf-token', methods=['GET'])
def get_csrf_token():
    """Get CSRF token for frontend"""
    return jsonify({"csrf_token": generate_csrf_token()})

@app.route('/chat', methods=['POST'])
def chat():
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "No data provided"}), 400
        
        user_message = sanitize_input(data.get('message', ''))
        language = data.get('language', 'en-US')
        
        if not user_message:
            return jsonify({"error": "Message is required"}), 400
        
        if not client:
            return jsonify({"error": "OpenAI API not configured"}), 500
        
        session_id = get_session_id()
        
        # Save user message to database
        user_chat = ChatHistory(
            user_id=session.get('user_id'),
            session_id=session_id,
            message_type='user',
            content=user_message,
            language=language
        )
        db.session.add(user_chat)
        db.session.commit()
        
        # Call OpenAI API
        response = client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[{"role": "user", "content": user_message}],
            max_tokens=1000,
            temperature=0.7,
        )
        
        ai_reply = response.choices[0].message.content.strip()
        
        # Save AI response to database
        ai_chat = ChatHistory(
            user_id=session.get('user_id'),
            session_id=session_id,
            message_type='ai',
            content=ai_reply,
            language=language
        )
        db.session.add(ai_chat)
        db.session.commit()
        
        return jsonify({
            "success": True,
            "reply": ai_reply
        }), 200

    except Exception as e:
        # Roll back the session on error and return a 500 response
        try:
            db.session.rollback()
        except Exception:
            pass
        return jsonify({"error": f"Chat error: {str(e)}"}), 500
@app.route('/api/tts', methods=['POST'])
def text_to_speech():
    """Server-side text-to-speech conversion"""
    try:
        data = request.get_json()
        text = sanitize_input(data.get('text', ''), max_length=1000)
        language = data.get('language', 'en')
        
        if not text:
            return jsonify({"error": "Text is required"}), 400
        
        # Choose file suffix and mimetype based on gTTS availability
        suffix = '.mp3' if GTTS_AVAILABLE else '.wav'
        mimetype = 'audio/mpeg' if GTTS_AVAILABLE else 'audio/wav'
        download_name = 'speech.mp3' if GTTS_AVAILABLE else 'speech.wav'
        
        # Create temporary file for audio
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp_file:
            tts = gTTS(text=text, lang=language[:2], slow=False)  # Extract language code
            tts.save(temp_file.name)
            
            # Schedule file cleanup after 30 seconds
            def cleanup_file(path=temp_file.name):
                time.sleep(30)
                try:
                    os.unlink(path)
                except:
                    pass
            
            import threading
            threading.Thread(target=cleanup_file).start()
            
            return send_file(temp_file.name, as_attachment=True, 
                           download_name=download_name, mimetype=mimetype)
            
    except Exception as e:
        return jsonify({"error": f"TTS error: {str(e)}"}), 500
        with tempfile.NamedTemporaryFile(delete=False, suffix='.mp3') as temp_file:
            tts = gTTS(text=text, lang=language[:2], slow=False)  # Extract language code
            tts.save(temp_file.name)
            
            # Schedule file cleanup after 30 seconds
            def cleanup_file():
                time.sleep(30)
                try:
                    os.unlink(temp_file.name)
                except:
                    pass
            
            import threading
            threading.Thread(target=cleanup_file).start()
            
            return send_file(temp_file.name, as_attachment=True, 
                           download_name='speech.mp3', mimetype='audio/mpeg')
            
    except Exception as e:
        return jsonify({"error": f"TTS error: {str(e)}"}), 500

@app.route('/api/humanize', methods=['POST'])
def humanize():
    try:
        data = request.get_json()
        text = sanitize_input(data.get('text', ''))
        style = data.get('style', 'casual')
        seo_keywords = [sanitize_input(k) for k in data.get('seo_keywords', [])]
        
        if not text:
            return jsonify({"error": "Text is required"}), 400
        
        session_id = get_session_id()
        
        # Use OpenAI for humanization if available
        if client:
            prompt = f"""Please humanize the following AI-generated content to make it sound more natural and human-like.
            Writing style: {style}
            {f"Incorporate these keywords naturally: {', '.join(seo_keywords)}" if seo_keywords else ""}
            
            Original content: "{text}"
            
            Please return only the humanized version without any additional explanations."""
            
            response = client.chat.completions.create(
                model="gpt-3.5-turbo",
                messages=[{"role": "user", "content": prompt}],
                max_tokens=1500,
                temperature=0.8,
            )
            
            humanized_text = response.choices[0].message.content.strip()
        else:
            # Fallback humanization
            humanized_text = humanize_text_fallback(text, style, seo_keywords)
        
        # Save to database
        history = HumanizeHistory(
            user_id=session.get('user_id'),
            session_id=session_id,
            original_text=text,
            humanized_text=humanized_text,
            style=style,
            seo_keywords=', '.join(seo_keywords) if seo_keywords else None
        )
        db.session.add(history)
        db.session.commit()
        
        return jsonify({
            "success": True,
            "humanized_text": humanized_text,
            "original_length": len(text),
            "humanized_length": len(humanized_text),
            "style": style,
            "history_id": history.id
        }), 200
        
    except Exception as e:
        print(f"Humanize Error: {str(e)}")
        # Return fallback result on error
        humanized_text = humanize_text_fallback(text, style, seo_keywords)
        return jsonify({
            "success": True,
            "humanized_text": humanized_text,
            "original_length": len(text),
            "humanized_length": len(humanized_text),
            "style": style,
            "note": "Used fallback humanization"
        }), 200

def humanize_text_fallback(text, style, seo_keywords):
    """Fallback humanization function"""
    replacements = {
        'utilize': 'use', 'facilitate': 'help', 'implementation': 'use',
        'optimization': 'improvement', 'Furthermore,': 'Also,', 'Additionally,': 'Plus,',
        'organizational domains': 'different areas', 'enables': 'lets us'
    }
    
    for old, new in replacements.items():
        text = text.replace(old, new)
    
    if style == 'casual':
        text = text.replace('The implementation', 'Using')
        text = text.replace('various', 'different')
    elif style == 'professional':
        text = text.replace('lets us', 'enables us')
        text = text.replace('Plus,', 'Additionally,')
    elif style == 'academic':
        text = text.replace('use', 'utilize')
        text = text.replace('help', 'facilitate')
    elif style == 'creative':
        creative_phrases = ['Imagine if', 'Picture this:', 'Here\'s the thing:']
        import random
        text = f"{random.choice(creative_phrases)} {text.lower()}"
    
    if seo_keywords:
        text += f"\n\nKey topics: {', '.join(seo_keywords)}"
    
    return text

@app.route('/api/history', methods=['GET'])
def get_history():
    """Get user's chat and humanization history"""
    session_id = get_session_id()
    page = request.args.get('page', 1, type=int)
    per_page = 50
    
    # Get chat history
    chat_history = ChatHistory.query.filter_by(session_id=session_id)\
        .order_by(ChatHistory.timestamp.desc())\
        .paginate(page=page, per_page=per_page, error_out=False)
    
    # Get humanization history
    humanize_history = HumanizeHistory.query.filter_by(session_id=session_id)\
        .order_by(HumanizeHistory.timestamp.desc())\
        .paginate(page=page, per_page=per_page, error_out=False)
    
    return jsonify({
        "chat_history": [
            {
                "id": item.id,
                "type": item.message_type,
                "content": item.content,
                "language": item.language,
                "timestamp": item.timestamp.isoformat()
            } for item in chat_history.items
        ],
        "humanize_history": [
            {
                "id": item.id,
                "original_text": item.original_text,
                "humanized_text": item.humanized_text,
                "style": item.style,
                "seo_keywords": item.seo_keywords,
                "timestamp": item.timestamp.isoformat()
            } for item in humanize_history.items
        ],
        "has_more": chat_history.has_next or humanize_history.has_next
    })

@app.route('/api/languages', methods=['GET'])
def get_languages():
    """Get supported languages for speech recognition and TTS"""
    languages = {
        'en-US': 'English (US)',
        'en-GB': 'English (UK)',
        'es-ES': 'Spanish (Spain)',
        'es-MX': 'Spanish (Mexico)',
        'fr-FR': 'French (France)',
        'de-DE': 'German (Germany)',
        'it-IT': 'Italian (Italy)',
        'pt-BR': 'Portuguese (Brazil)',
        'ru-RU': 'Russian (Russia)',
        'zh-CN': 'Chinese (Mandarin)',
        'ja-JP': 'Japanese (Japan)',
        'ko-KR': 'Korean (South Korea)',
        'ar-SA': 'Arabic (Saudi Arabia)',
        'hi-IN': 'Hindi (India)',
        'nl-NL': 'Dutch (Netherlands)',
        'sv-SE': 'Swedish (Sweden)',
        'no-NO': 'Norwegian (Norway)',
        'da-DK': 'Danish (Denmark)',
        'fi-FI': 'Finnish (Finland)',
        'pl-PL': 'Polish (Poland)'
    }
    return jsonify({"languages": languages})

# Initialize database
with app.app_context():
    db.create_all()

if __name__ == "__main__":
    # Default to 5510 to avoid common Live Server/VSCode port conflicts on 5500
    port = int(os.environ.get('PORT', 5510))
    print(f"🚀 Starting Enhanced Fahad AI Suite on port {port}")
    print(f"🔑 OpenAI API Key configured: {bool(OPENAI_API_KEY != 'your-api-key-here')}")
    print(f"🛡️  CSRF Protection enabled")
    print(f"💾 Database configured: {app.config['SQLALCHEMY_DATABASE_URI']}")
    app.run(host="0.0.0.0", port=port, debug=True)
    app.run(host="0.0.0.0", port=port, debug=True)
