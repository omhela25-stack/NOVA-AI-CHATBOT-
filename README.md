# NOVA AI

## Run locally

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Streamlit secrets

Add these values in **Streamlit Community Cloud → App → Settings → Secrets** (or your local `.streamlit/secrets.toml`):

```toml
GROQ_API_KEY = "your_groq_api_key"
RAZORPAY_KEY_ID = "rzp_test_your_key_id"
RAZORPAY_KEY_SECRET = "your_test_key_secret"
```

Use Razorpay **Test Mode** keys first. Do not commit real API keys or secrets to GitHub. Switch to Live Mode only after successful end-to-end testing and Razorpay account activation.

## NOVA Premium

- Free allowance: 2 questions per Streamlit session.
- Premium: ₹29 for 30 days.
- The app creates a Razorpay Payment Link and checks its server-side payment status using the Razorpay API before writing an expiry date.

## Deployment notes

The current implementation uses a local SQLite database and Streamlit session state. These are suitable only for a prototype/single persistent server: Streamlit Community Cloud local files may be replaced during redeploys, and session-based free-question limits can be reset by starting a new session. Before charging real customers, move subscriptions, pending payment links, and usage counters to a persistent managed database; add verified user sign-in and a Razorpay webhook (with signature verification) for reliable payment fulfillment. Do not treat a typed email address as user authentication.

