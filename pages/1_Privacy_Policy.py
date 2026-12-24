import streamlit as st

st.set_page_config(page_title="Privacy Policy | NOVA AI", page_icon="🔒")
st.title("Privacy Policy")
st.caption("NOVA AI · Effective date: 24 December 2026")

st.write("This policy explains how NOVA AI handles information when you use the AI chatbot and its optional Premium subscription.")

st.subheader("Information we may collect")
st.write("""
- **Chat content:** Prompts and messages you submit so the service can generate responses.
- **Account or contact details:** The email address you enter when creating a Premium payment link.
- **Payment information:** Payments are processed by Razorpay. NOVA AI does not ask you to share your UPI PIN, card PIN, or banking password in the chatbot.
- **Technical information:** Basic information processed by the hosting provider to operate, secure, and troubleshoot the service.
""")

st.subheader("How information is used")
st.write("""
We use information to provide chatbot responses, create and verify Premium subscriptions, respond to support requests, prevent misuse, and maintain the service. Chat prompts may be sent to our AI service provider (Groq) to generate responses. Payment details are handled by Razorpay under its own policies.
""")

st.subheader("Storage and sharing")
st.write("""
We do not sell personal information. Information may be processed by service providers that help operate NOVA AI, including hosting, AI inference, and payment processing providers. We retain information only for as long as reasonably needed for the purposes described here or as required by law. Do not submit passwords, financial secrets, or highly sensitive personal information in chat.
""")

st.subheader("Your choices and requests")
st.write("For questions or requests concerning your information, contact us at yashhela25@gmail.com. We may need to verify your request before acting on it.")

st.subheader("Children")
st.write("NOVA AI is not intended for children under 18. If you believe a child has provided personal information, contact us.")

st.subheader("Changes")
st.write("We may update this policy when the service changes. The latest version will be published on this page.")

st.caption("Contact: yashhela25@gmail.com")
