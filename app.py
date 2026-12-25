import base64
import hashlib
import hmac
import html
import json
from pathlib import Path

import streamlit as st
import sqlite3
import time
from datetime import datetime, timedelta, timezone
import razorpay
import streamlit.components.v1 as components
from groq import Groq
from streamlit_mic_recorder import mic_recorder


# ---------------- PAGE CONFIGURATION ----------------

st.set_page_config(
    page_title="NOVA AI",
    page_icon="✦",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ---------------- SESSION STATE ----------------

DEFAULTS = {
    "messages": [],
    "user_name": "",
    "welcome_played": False,
    "last_audio_hash": "",
    "free_questions_used": 0,
    "payment_link_id": "",
    "payment_link_url": "",
    "customer_email": "",
    "admin_authenticated_email": "",
}

for key, value in DEFAULTS.items():
    if key not in st.session_state:
        st.session_state[key] = value


# ---------------- RAZORPAY + PREMIUM ACCESS ----------------

PREMIUM_PRICE_PAISE = 2900
PREMIUM_DAYS = 30
FREE_QUESTIONS = 2
DB_PATH = Path(__file__).parent / "nova_users.db"


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS subscriptions (
            email TEXT PRIMARY KEY,
            expires_at TEXT NOT NULL,
            payment_link_id TEXT NOT NULL
        )
    """)
    return conn


def premium_expiry(email):
    if not email:
        return None
    with get_db() as conn:
        row = conn.execute(
            "SELECT expires_at FROM subscriptions WHERE email = ?",
            (email.strip().lower(),),
        ).fetchone()
    if not row:
        return None
    expiry = datetime.fromisoformat(row[0])
    return expiry if expiry > datetime.now(timezone.utc) else None


ADMIN_EMAIL = "yashhela25@gmail.com"


def is_admin(email):
    """Admin access is granted only after password verification in this session."""
    return (
        bool(email)
        and email.strip().lower() == ADMIN_EMAIL
        and st.session_state.get("admin_authenticated_email", "").lower() == ADMIN_EMAIL
    )


def has_premium_access(email):
    return is_admin(email) or premium_expiry(email) is not None


def save_premium(email, link_id):
    expiry = datetime.now(timezone.utc) + timedelta(days=PREMIUM_DAYS)
    with get_db() as conn:
        conn.execute(
            """INSERT INTO subscriptions(email, expires_at, payment_link_id)
               VALUES (?, ?, ?)
               ON CONFLICT(email) DO UPDATE SET
               expires_at=excluded.expires_at,
               payment_link_id=excluded.payment_link_id""",
            (email.strip().lower(), expiry.isoformat(), link_id),
        )


def cancel_premium(email):
    """Immediately end Premium access for the supplied email. This does not issue a refund."""
    if not email:
        return False
    with get_db() as conn:
        cursor = conn.execute(
            "UPDATE subscriptions SET expires_at = ? WHERE email = ? AND expires_at > ?",
            (
                datetime.now(timezone.utc).isoformat(),
                email.strip().lower(),
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        return cursor.rowcount > 0


def razorpay_client():
    key_id = st.secrets.get("RAZORPAY_KEY_ID", "")
    key_secret = st.secrets.get("RAZORPAY_KEY_SECRET", "")
    if not key_id or not key_secret:
        return None
    return razorpay.Client(auth=(key_id, key_secret))


def create_premium_payment_link(email):
    rp = razorpay_client()
    if rp is None:
        raise RuntimeError("Add RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET in Streamlit Secrets.")
    link = rp.payment_link.create({
        "amount": PREMIUM_PRICE_PAISE,
        "currency": "INR",
        "accept_partial": False,
        "description": "NOVA AI Premium - 30 days",
        "customer": {"email": email.strip().lower()},
        "notify": {"email": True, "sms": False},
        "reminder_enable": False,
        "notes": {"product": "NOVA AI Premium", "duration_days": "30"},
    })
    return link


def verify_payment_link(link_id, email):
    rp = razorpay_client()
    if rp is None:
        raise RuntimeError("Razorpay keys are not configured.")
    link = rp.payment_link.fetch(link_id)
    if link.get("status") == "paid":
        customer_email = (link.get("customer") or {}).get("email", "").strip().lower()
        notes_email = (link.get("notes") or {}).get("email", "").strip().lower()
        expected = email.strip().lower()
        if customer_email and customer_email != expected:
            raise RuntimeError("Payment email does not match the signed-in email.")
        if notes_email and notes_email != expected:
            raise RuntimeError("Payment email does not match the signed-in email.")
        save_premium(expected, link_id)
        return True
    return False


# ---------------- GROQ CONFIGURATION ----------------

MODELS = {
    "general": "openai/gpt-oss-120b",
    "coding": "qwen/qwen3.8-27b",
}

try:
    api_key = st.secrets["GROQ_API_KEY"]
    client = Groq(api_key=api_key)
except Exception:
    st.error(
        "NOVA cannot find GROQ_API_KEY. Add it in Streamlit Cloud "
        "under App settings → Secrets, then reboot the app."
    )
    st.stop()


# ---------------- BROWSER SPEECH ----------------

def speak_text(text):
    """Read an AI response aloud using the visitor's browser voice."""
    safe_text = json.dumps(str(text))

    voice_html = f"""
    <script>
    const textToSpeak = {safe_text};

    function speakNOVA() {{
        if (!("speechSynthesis" in window)) return;

        window.speechSynthesis.cancel();

        const utterance = new SpeechSynthesisUtterance(textToSpeak);
        utterance.lang = "en-US";
        utterance.rate = 1.0;
        utterance.pitch = 1.0;
        utterance.volume = 1.0;

        const voices = window.speechSynthesis.getVoices();
        const preferredVoice = voices.find(
            voice => voice.lang === "en-US"
        );

        if (preferredVoice) {{
            utterance.voice = preferredVoice;
        }}

        window.speechSynthesis.speak(utterance);
    }}

    speakNOVA();
    </script>
    """
    components.html(voice_html, height=0)


# ---------------- MODEL SELECTION ----------------

def select_model(prompt):
    coding_keywords = [
        "python", "code", "coding", "program", "debug", "error",
        "bug", "function", "javascript", "html", "css", "sql",
        "algorithm", "streamlit", "api",
    ]

    prompt_lower = prompt.lower()
    if any(word in prompt_lower for word in coding_keywords):
        return MODELS["coding"]

    return MODELS["general"]


# ---------------- AUDIO TRANSCRIPTION ----------------

def transcribe_audio(audio_bytes):
    """Convert recorded audio into text using Groq Whisper."""
    try:
        result = client.audio.transcriptions.create(
            file=("nova_recording.wav", audio_bytes),
            model="whisper-large-v3-turbo",
            response_format="text",
        )
        transcript = str(result).strip()
        return transcript or None
    except Exception as exc:
        st.error(f"Voice transcription error: {exc}")
        return None


# ---------------- GROQ AI RESPONSE ----------------

def get_ai_response(messages, model):
    user_name = st.session_state.get("user_name") or "there"

    system_message = {
        "role": "system",
        "content": (
            "You are NOVA, a helpful and intelligent AI assistant. "
            f"The user's name is {user_name}. "
            "Address the user by their name naturally when appropriate. "
            "Give clear, accurate and useful answers. "
            "For coding questions, provide complete working code and explain "
            "where it should be placed. If unsure, say so."
        ),
    }

    clean_messages = []
    for message in messages:
        role = message.get("role")
        content = message.get("content")

        if role in ("user", "assistant") and isinstance(content, str):
            clean_messages.append({"role": role, "content": content})

    response = client.chat.completions.create(
        model=model,
        messages=[system_message] + clean_messages,
        temperature=0.7,
        max_completion_tokens=2048,
    )

    return (
        response.choices[0].message.content
        or "I couldn't generate a response."
    )


# ---------------- CUSTOM UI ----------------

# Keep the background image beside app.py in your GitHub repository.
background_path = Path(__file__).parent / "nova_background.jpg"
if background_path.exists():
    background_b64 = base64.b64encode(background_path.read_bytes()).decode("utf-8")
    background_image_css = (
        "background: linear-gradient(rgba(5, 10, 22, .58), rgba(5, 10, 22, .72)), "
        f'url("data:image/jpeg;base64,{background_b64}") center center / cover fixed no-repeat;'
    )
else:
    background_image_css = (
        "background: radial-gradient(ellipse at 10% 5%, #172b55 0%, transparent 40%), "
        "radial-gradient(ellipse at 90% 90%, #32194d 0%, transparent 40%), #080d19;"
    )

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

    html, body, [class*="css"] {
        font-family: 'Inter', sans-serif;
    }

    .stApp {
        {background_image_css}
        color: #f1f5f9;
    }

    /* Hide Streamlit's built-in sharing, GitHub, and app toolbar controls.
       The app's own chat, microphone, and Razorpay checkout controls remain. */
    /* Keep Streamlit's header available so the sidebar can be reopened.
       Hide the toolbar itself, not the entire header. */
    /* Preserve Streamlit's native sidebar controls and header layout. */
    /* Make Streamlit's top header blend into the app background. */
    [data-testid="stHeader"],
    header[data-testid="stHeader"],
    [data-testid="stToolbar"],
    [data-testid="stDecoration"] {
        background: transparent !important;
        background-color: transparent !important;
        box-shadow: none !important;
    }

    [data-testid="stHeader"] {
        display: flex !important;
        visibility: visible !important;
    }

    [data-testid="stSidebarCollapseButton"],
    [data-testid="stSidebarExpandButton"] {
        display: flex !important;
        visibility: visible !important;
        pointer-events: auto !important;
    }

    [data-testid="stDecoration"],
    [data-testid="stStatusWidget"],
    [data-testid="stViewerBadge"],
    [data-testid="stAppDeployButton"],
    [data-testid="stToolbarActions"],
    button[aria-label*="share" i],
    a[aria-label*="share" i],
    button[title*="share" i],
    a[title*="share" i],
    button[aria-label*="github" i],
    a[aria-label*="github" i],
    button[title*="github" i],
    a[title*="github" i],
    button[aria-label*="screen reader" i],
    a[aria-label*="screen reader" i],
    button[title*="screen reader" i],
    a[title*="screen reader" i] {
        display: none !important;
        visibility: hidden !important;
        pointer-events: none !important;
    }

    [data-testid="stSidebar"] {
        background: rgba(13, 21, 39, 0.96);
        border-right: 1px solid #26344d;
    }

    [data-testid="stSidebar"] * {
        color: #e2e8f0;
    }

    .block-container {
        padding-top: 2.5rem;
        max-width: 1050px;
    }

    .hero {
        padding: 28px;
        border: 1px solid rgba(130, 160, 255, .22);
        border-radius: 22px;
        background: linear-gradient(
            135deg,
            rgba(35, 66, 125, .42),
            rgba(91, 44, 126, .22)
        );
        margin-bottom: 25px;
    }

    .hero h1 {
        font-size: 38px;
        font-weight: 800;
        margin-bottom: 5px;
        color: #ffffff;
    }

    .hero p {
        color: #b7c6e3;
        font-size: 14px;
    }

    div[data-testid="stChatMessage"] {
        background: rgba(25, 37, 62, .72);
        border: 1px solid rgba(130, 160, 255, .13);
        border-radius: 17px;
        padding: 15px;
        margin-bottom: 12px;
    }

    div[data-testid="stTextInput"] input {
        background: #172033;
        color: white;
        border: 1px solid #46577a;
        border-radius: 18px;
        min-height: 48px;
    }

    div[data-testid="stButton"] button,
    div[data-testid="stFormSubmitButton"] button {
        min-height: 45px;
        border-radius: 16px;
        background: linear-gradient(135deg, #6575ed, #805bdc);
        color: white;
        border: 1px solid #46577a;
        transition: all .2s ease;
    }

    div[data-testid="stButton"] button:hover,
    div[data-testid="stFormSubmitButton"] button:hover {
        border-color: #9aabff;
        transform: translateY(-1px);
        box-shadow: 0 5px 20px rgba(91, 120, 255, .25);
    }

    [data-testid="stBottom"] {
        background: transparent !important;
    }

    #MainMenu, footer {
        visibility: hidden;
    }

    </style>
    """.replace("{background_image_css}", background_image_css),
    unsafe_allow_html=True,
)


# ---------------- USER NAME ENTRY ----------------

if not st.session_state.user_name:
    st.markdown(
        """
        <div class="hero" style="text-align:center; padding:45px 20px;">
            <h1>✦ Welcome to NOVA AI</h1>
            <p>Your personal AI assistant. Enter your name to get started.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.form("nova_user_entry_form"):
        entered_name = st.text_input(
            "What should NOVA call you?",
            placeholder="Enter your name...",
        )
        enter_button = st.form_submit_button(
            "Enter NOVA AI 🚀",
            use_container_width=True,
        )

    if enter_button:
        cleaned_name = entered_name.strip()
        if cleaned_name:
            st.session_state.user_name = cleaned_name
            st.session_state.welcome_played = False
            st.rerun()
        else:
            st.warning("Please enter your name.")

    st.stop()


# ---------------- PERSONALIZED WELCOME ----------------

user_name = st.session_state.user_name

if not st.session_state.welcome_played:
    safe_name = html.escape(user_name)
    st.markdown(
        f"""
        <div class="hero" style="text-align:center;">
            <h1>Welcome, {safe_name}! 👋</h1>
            <p>I'm NOVA, your personal AI assistant. I'm ready to help.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if st.button("Continue to NOVA AI", use_container_width=True):
        st.session_state.welcome_played = True
        st.rerun()

    st.stop()


# ---------------- SIDEBAR ----------------

with st.sidebar:
    st.markdown("## ✦ NOVA AI")
    st.caption("YOUR PERSONAL AI SPACE")
    st.markdown(f"### Welcome, {user_name} 👋")
    st.caption("Built by Om Hela")

    st.divider()
    st.markdown("### 💳 NOVA Premium")
    customer_email = st.text_input(
        "Email for your subscription",
        value=st.session_state.customer_email,
        placeholder="you@example.com",
        key="nova_customer_email",
    )
    st.session_state.customer_email = customer_email.strip()
    # Admin sign-in is protected by a password stored only in Streamlit Secrets.
    if st.session_state.customer_email.strip().lower() == ADMIN_EMAIL:
        if is_admin(st.session_state.customer_email):
            st.success("Admin access active")
            if st.button("Admin logout", use_container_width=True):
                st.session_state.admin_authenticated_email = ""
                st.rerun()
        else:
            with st.form("nova_admin_login_form"):
                admin_password = st.text_input("Admin password", type="password")
                admin_login = st.form_submit_button("Admin login", use_container_width=True)
            if admin_login:
                configured_password = st.secrets.get("NOVA_ADMIN_PASSWORD", "")
                if configured_password and hmac.compare_digest(admin_password, configured_password):
                    st.session_state.admin_authenticated_email = ADMIN_EMAIL
                    st.success("Admin access granted.")
                    st.rerun()
                else:
                    st.error("Invalid admin password or missing NOVA_ADMIN_PASSWORD secret.")

    expiry = premium_expiry(st.session_state.customer_email)
    is_admin_user = is_admin(st.session_state.customer_email)
    is_premium = is_admin_user or expiry is not None
    if is_admin_user:
        st.success("NOVA Premium · Admin access (no payment required)")
    elif is_premium:
        st.success(f"Premium active until {expiry.astimezone().strftime('%d %b %Y')}")
        st.caption("Canceling ends Premium access immediately. It does not automatically refund your payment.")
        if st.button("Cancel Premium", use_container_width=True):
            st.session_state["confirm_cancel_premium"] = True
        if st.session_state.get("confirm_cancel_premium", False):
            st.warning("Are you sure? Your Premium access will end immediately.")
            confirm_col, keep_col = st.columns(2)
            with confirm_col:
                if st.button("Yes, cancel", use_container_width=True):
                    if cancel_premium(st.session_state.customer_email):
                        st.session_state["confirm_cancel_premium"] = False
                        st.success("Premium has been cancelled.")
                        st.rerun()
                    else:
                        st.session_state["confirm_cancel_premium"] = False
                        st.info("No active Premium subscription was found.")
            with keep_col:
                if st.button("Keep Premium", use_container_width=True):
                    st.session_state["confirm_cancel_premium"] = False
                    st.rerun()
    else:
        st.caption("2 free questions, then ₹29 for 30 days.")
        if st.button("Unlock Premium · ₹29", use_container_width=True):
            if "@" not in st.session_state.customer_email:
                st.warning("Enter a valid email address first.")
            else:
                try:
                    payment_link = create_premium_payment_link(st.session_state.customer_email)
                    st.session_state.payment_link_id = payment_link["id"]
                    st.session_state.payment_link_url = payment_link["short_url"]
                    st.rerun()
                except Exception as exc:
                    st.error(f"Could not create payment link: {exc}")
        if st.session_state.payment_link_url:
            st.link_button("Pay ₹29 securely", st.session_state.payment_link_url, use_container_width=True)
            if st.button("I've paid — verify payment", use_container_width=True):
                try:
                    if verify_payment_link(st.session_state.payment_link_id, st.session_state.customer_email):
                        st.success("Payment verified. NOVA Premium is active for 30 days.")
                        st.session_state.payment_link_url = ""
                        st.rerun()
                    else:
                        st.info("Payment is not marked as paid yet. Please wait a moment and retry.")
                except Exception as exc:
                    st.error(f"Payment verification failed: {exc}")

    st.divider()

    st.markdown("### 🧠 AI Models")
    st.success("GPT-OSS 120B · General AI")
    st.info("Qwen · Coding AI")

    st.divider()

    if st.button("＋ New Chat", use_container_width=True):
        st.session_state.messages = []
        st.session_state.last_audio_hash = ""
        st.rerun()

    if st.button("✎ Change Name", use_container_width=True):
        st.session_state.user_name = ""
        st.session_state.welcome_played = False
        st.rerun()

    st.markdown("### ⚙️ System")
    st.caption("Engine: Groq")
    st.caption("Connection: Cloud API")
    st.caption("Mode: Automatic selection")

    st.divider()
    st.caption("NOVA AI · Crafted by Om Hela")


# ---------------- MAIN INTERFACE ----------------

st.markdown(
    """
    <div class="hero">
        <h1>✦ NOVA AI</h1>
        <p>Your intelligent workspace. Ask anything, create anything.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

if not st.session_state.messages:
    st.markdown("### What can I help you with today?")

    col1, col2 = st.columns(2)

    with col1:
        st.markdown("💡 **Learn something**")
        st.caption("Understand AI, science and technology.")

    with col2:
        st.markdown("💻 **Build something**")
        st.caption("Write, debug and understand code.")


# ---------------- CHAT HISTORY ----------------

for message_index, message in enumerate(st.session_state.messages):
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

        if message["role"] == "assistant":
            if message.get("model"):
                st.caption("✦ " + message["model"])

            if st.button(
                "🔊 Listen to this response",
                key=f"speak_message_{message_index}",
            ):
                speak_text(message["content"])


# ---------------- SINGLE CHAT COMPOSER ----------------

st.markdown("### Chat with me here  ")

# A changing key gives each new message a fresh input field after submission.
message_input_key = f"nova_message_input_{len(st.session_state.messages)}"

col_text, col_mic, col_send = st.columns([7, 1, 1])

with col_text:
    typed_message = st.text_input(
        "Message NOVA",
        placeholder=f"Ask me anything , {user_name}...",
        label_visibility="collapsed",
        key=message_input_key,
    )

with col_mic:
    audio = mic_recorder(
        start_prompt="🎙️",
        stop_prompt="⏹️",
        just_once=True,
        use_container_width=True,
        format="wav",
        key="nova_microphone",
    )

with col_send:
    send_clicked = st.button(
        "➤",
        use_container_width=True,
        help="Send message",
    )


# ---------------- DETERMINE THE USER PROMPT ----------------

prompt = None

# Voice has priority if a new recording is returned.
if audio and audio.get("bytes"):
    audio_bytes = audio["bytes"]
    audio_hash = hashlib.sha256(audio_bytes).hexdigest()

    # Prevent the same recording from being transcribed again on reruns.
    if audio_hash != st.session_state.last_audio_hash:
        st.session_state.last_audio_hash = audio_hash

        with st.spinner("NOVA is transcribing your voice..."):
            prompt = transcribe_audio(audio_bytes)

        if prompt:
            st.caption(f"🎙️ You said: {prompt}")

elif send_clicked:
    if typed_message and typed_message.strip():
        prompt = typed_message.strip()
    else:
        st.warning("Type a message or record your voice first.")


# ---------------- SEND TO NOVA ----------------

if prompt:
    active_expiry = premium_expiry(st.session_state.customer_email)
    if not has_premium_access(st.session_state.customer_email) and st.session_state.free_questions_used >= FREE_QUESTIONS:
        st.warning("You've used your 2 free questions. Unlock NOVA Premium for ₹29 / 30 days from the sidebar to continue.")
        st.stop()

    st.session_state.messages.append(
        {
            "role": "user",
            "content": prompt,
        }
    )

    selected_model = select_model(prompt)

    try:
        with st.spinner("✦ NOVA is thinking..."):
            answer = get_ai_response(
                st.session_state.messages,
                selected_model,
            )

        if not has_premium_access(st.session_state.customer_email):
            st.session_state.free_questions_used += 1

        st.session_state.messages.append(
            {
                "role": "assistant",
                "content": answer,
                "model": selected_model,
            }
        )

        st.rerun()

    except Exception as exc:
        st.error(f"NOVA error: {exc}")
        st.info(
            "Your message has been kept in the chat. Check the model name, "
            "Groq API access, and your Streamlit Secrets before retrying."
        )
