import streamlit as st

st.set_page_config(page_title="Refund & Cancellation | NOVA AI", page_icon="↩️")
st.title("Refund & Cancellation Policy")
st.caption("NOVA AI · Effective date: 24 December 2026")

st.subheader("What you purchase")
st.write("NOVA AI Premium is a digital subscription priced at ₹29 for 30 days. It is a one-time purchase and does not automatically renew.")

st.subheader("Cancellation")
st.write("Because the subscription is a one-time 30-day digital access purchase, there is no recurring payment to cancel. You can stop using the service at any time. Unused days are not automatically converted into a refund.")

st.subheader("When to request a refund")
st.write("""
Please contact us if:
- You were charged more than once for the same purchase.
- Your payment succeeded but Premium access was not activated.
- The payment was debited but the transaction is shown as failed or pending for an extended period.
- You believe a payment was made without your authorization.
""")

st.subheader("How to request help")
st.write("Email **yashhela25@gmail.com** with the payment date, amount, Razorpay payment or order reference (if available), and the email address used at checkout. Do not send your UPI PIN, card number, CVV, OTP, or banking password.")

st.subheader("Review and processing")
st.write("We will review the transaction and respond. Where a refund is approved, it will be initiated through the payment provider to the original payment method, subject to the provider and bank processing timelines. Any rights available to you under applicable consumer law remain unaffected.")

st.subheader("Failed or pending payments")
st.write("If money has been debited but the payment status is not updated, contact us with the transaction reference so we can investigate with the payment provider. Please avoid making repeated payments while the first transaction is unresolved.")

st.caption("Support: yashhela25@gmail.com")
