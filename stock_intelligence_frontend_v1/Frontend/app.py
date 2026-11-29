"""StockSense AI — Modern AI Chat Streamlit frontend.

Run from stockwebapp root: py -3.13 -m streamlit run Frontend/app.py
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import streamlit as st
from dotenv import load_dotenv

from api_client import APIError, StockAPI

BASE_DIR = Path(__file__).resolve().parents[1]
load_dotenv(BASE_DIR / ".env", override=False)
API_URL = os.getenv("BACKEND_API_URL", "http://127.0.0.1:8000").rstrip("/")

st.set_page_config(
    page_title="FinPilot | Investment Intelligence",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
        /* Hide Streamlit footer */
        footer {
            visibility: hidden;
        }

       /* Hide Deploy button in newer and older Streamlit versions */
       .stAppDeployButton,
       .stDeployButton,
       [data-testid="stAppDeployButton"] {
       display: none !important;
       visibility: hidden !important;
       }
        /* Keep header available */
        [data-testid="stHeader"] {
            background: #0D1421;
        }

        /* Keep sidebar toggle visible */
        [data-testid="collapsedControl"] {
            display: flex !important;
            visibility: visible !important;
            opacity: 1 !important;
        }

        /* Hide running decoration */
        #stDecoration {
            display: none;
        }
    </style>
    """,
    unsafe_allow_html=True
)
# Streamlit's theme can also be adjusted in .streamlit/config.toml.
st.markdown(
    """
    <style>
    .stApp {background: #0D1421; color: #EAF0F8;}
    [data-testid="stSidebar"] {background: #141F30; border-right: 1px solid #283448;}
    [data-testid="stHeader"] {background: #0D1421;}
    [data-testid="stChatMessage"] {border: 1px solid #283448; border-radius: 14px; background: #182436;}
    [data-testid="stChatInput"] {border-radius: 16px;}
    .block-container {max-width: 960px; padding-top: 2rem;}
    h1, h2, h3 {letter-spacing: -.025em;}
    .brand {font-size: 1.25rem; font-weight: 750; color: #F1F5F9;}
    .brand span {color: #63E6BE;}
    .subtle {color: #A3B4C9; font-size: .9rem;}
    .hero {border-radius: 16px; border: 1px solid #2A4056; background: #132536;
           padding: 1.25rem 1.5rem; margin-bottom: 1.2rem;}
    .hero-title {font-size: 1.6rem; font-weight: 700; color: #F8FAFC; margin-bottom: .3rem;}
    .hero-desc {color: #A7BCD0; font-size: .94rem;}
    .footer-note {color: #8294AA; font-size: .76rem;}
    </style>
    """,
    unsafe_allow_html=True,
)

DEFAULT_STATE = {
    "access_token": None,
     "refresh_token": None,
    "auth_email": None,
    "active_session_id": None,
    "created_sessions": [],  # Local session list only; no GET /sessions in scope.
    "messages_by_session": {},
    "notice": None,
}
for key, default in DEFAULT_STATE.items():
    if key not in st.session_state:
        st.session_state[key] = default

def save_tokens(
    access_token: str,
    refresh_token: str
):
    st.session_state.access_token = access_token
    st.session_state.refresh_token = refresh_token


def api_client() -> StockAPI:
    return StockAPI(
        base_url=API_URL,
        access_token=st.session_state.access_token,
        refresh_token=st.session_state.refresh_token,
        on_tokens_updated=save_tokens
    )



def show_error(exc: APIError) -> None:
    st.error(str(exc))
    if exc.status_code == 401 and st.session_state.access_token:
        st.caption("Your token may have expired. Log out and sign in again.")


def logout() -> None:
    # Remove all user-specific data; no backend logout endpoint is required.
    for key in DEFAULT_STATE:
        st.session_state.pop(key, None)
    st.rerun()


def remember_session(data: dict) -> str:
    sid = str(data["id"])
    existing = [s for s in st.session_state.created_sessions if s["id"] != sid]
    st.session_state.created_sessions = [
        {"id": sid, "title": data.get("title") or "New Chat"},
        *existing,
    ]
    st.session_state.messages_by_session.setdefault(sid, [])
    st.session_state.active_session_id = sid
    return sid


def generate_session_title(message: str) -> str:
    """
    Generate a session title from the first
    user message.
    """
    title = " ".join(message.strip().split())

    if len(title) > 50:
        title = title[:50].rsplit(" ", 1)[0] + "..."

    return title or "New Chat"


def new_chat(
    client: StockAPI,
    title: str = "New Chat"
) -> str:

    created = client.create_session(
        title=title
    )

    return remember_session(created)


def render_response(result: dict[str, Any]) -> None:
    intent = str(result.get("intent", "")).upper()
    if intent:
        st.caption(f"{intent} workflow")

    response = result.get("response")
    if isinstance(response, str) and response.strip():
        st.markdown(response)

    candidates = result.get("recommendation_candidates")
    if candidates is not None:
        st.markdown("**Stock recommendations**")
        if candidates:
            # OpenAPI says list[Any]: never assume a ticker/price field exists.
            st.json(candidates)
        else:
            st.info("No stock candidates were returned.")

    if not response and candidates is None:
        st.info("The backend returned no displayable content.")


def auth_screen() -> None:
    st.markdown(
        '<div class="hero"><div class="hero-title">📈 Finpilot <span style="color:#63E6BE">AI</span></div>'
        '<div class="hero-desc">Investment research. Sign in to get started.</div></div>',
        unsafe_allow_html=True,
    )

    # Set the default authentication page only once.
    if "auth_page" not in st.session_state:
        st.session_state.auth_page = "signin"

    # Display any saved notice.
    if st.session_state.get("auth_notice"):
        st.info(st.session_state.auth_notice)
        st.session_state.auth_notice = None
    # Read password reset details from the URL.
    reset_email = st.query_params.get("email", "")
    reset_token = st.query_params.get("token", "")

    # Automatically open password recovery when a reset link is clicked.
    if reset_token:
        st.session_state.auth_page = "recovery"

    # --------------------------------------------------
    # SIGN IN
    # --------------------------------------------------
    if st.session_state.auth_page == "signin":

        with st.form("login_form"):
            email = st.text_input("Email", key="login_email")
            password = st.text_input(
                "Password",
                type="password",
                key="login_password"
            )
            submit = st.form_submit_button(
                "Sign in",
                use_container_width=True,
                type="primary"
            )

        if submit:
            try:
                token = api_client().login(
                    email.strip(),
                    password
                )

                st.session_state.access_token = token["access_token"]
                st.session_state.refresh_token = token["refresh_token"]
                st.session_state.auth_email = email.strip()

                # Clear any previous user's local state.
                st.session_state.created_sessions = []
                st.session_state.messages_by_session = {}
                st.session_state.active_session_id = None

            except APIError as exc:
                show_error(exc)

            else:
                # Fetch existing conversations after login.
                try:
                    saved_sessions = api_client().get_sessions(
                        page=1,
                        page_size=100
                    )

                    st.session_state.created_sessions = [
                        {
                            "id": str(session["id"]),
                            "title": session.get("title") or "New Chat"
                        }
                        for session in saved_sessions
                        if not session.get("is_deleted", False)
                    ]

                except APIError as exc:
                    st.session_state.notice = (
                        "Signed in successfully, but previous "
                        f"conversations could not be loaded: {exc}"
                    )

                st.rerun()

        col1, col2, col3 = st.columns(3)

        with col1:
            if st.button("Create account", use_container_width=True):
                st.session_state.auth_page = "signup"
                st.rerun()

        with col2:
            if st.button("Verify email", use_container_width=True):
                st.session_state.auth_page = "verify"
                st.rerun()

        with col3:
            if st.button("Password recovery", use_container_width=True):
                st.session_state.auth_page = "recovery"
                st.rerun()

    # --------------------------------------------------
    # SIGN UP
    # --------------------------------------------------
    elif st.session_state.auth_page == "signup":

        with st.form("registration_form"):
            username = st.text_input("Username (3–50 characters)")
            email = st.text_input("Email address", key="reg_email")
            password = st.text_input(
                "Password (minimum 8 characters)",
                type="password",
                key="reg_password"
            )
            confirm = st.text_input(
                "Confirm password",
                type="password",
                key="reg_confirm"
            )

            submit = st.form_submit_button(
                "Create account",
                use_container_width=True
            )

        if submit:
            if not 3 <= len(username.strip()) <= 50:
                st.error("Username must be between 3 and 50 characters.")

            elif len(password) < 8:
                st.error("Password must be at least eight characters.")

            elif password != confirm:
                st.error("Passwords do not match.")

            else:
                try:
                    result = api_client().register(
                        username.strip(),
                        email.strip(),
                        password
                    )

                    if result.get("verification_required"):

                        st.session_state["verify_email"] = result.get(
                            "email",
                            email.strip()
                        )

                        st.session_state.auth_notice = (
                            "Registration successful. Please verify your email."
                        )

                        st.session_state.auth_page = "verify"
                        st.rerun()

                    else:
                        st.success(
                            result.get("message", "Registration successful.")
                        )

                except APIError as exc:
                    show_error(exc)

        if st.button("Back to verify email"):
            st.session_state.auth_page = "signin"
            st.rerun()

    # --------------------------------------------------
    # EMAIL VERIFICATION
    # --------------------------------------------------
    elif st.session_state.auth_page == "verify":

        st.subheader("Verify your email")
        st.write(
            "Enter the six-digit verification code sent to your email address."
        )

        with st.form("verify_form"):
            email = st.text_input(
                "Email",
                key="verify_email"
            )

            otp = st.text_input(
                "Six-digit verification code",
                max_chars=6,
                key="verify_otp"
            )

            submit = st.form_submit_button("Verify email")

        if submit:
            if len(otp.strip()) != 6:
                st.error("Enter the six-character verification code.")

            else:
                try:
                    result = api_client().verify_email(
                        email.strip(),
                        otp.strip()
                    )

                    st.session_state.auth_notice = result.get(
                        "message",
                        "Email verified successfully. You can now sign in."
                    )

                    st.session_state.auth_page = "signin"
                    st.rerun()

                except APIError as exc:
                    show_error(exc)

        st.divider()

        with st.form("resend_form"):
            email = st.text_input(
                "Email for a new code",
                key="resend_email"
            )

            submit = st.form_submit_button("Resend verification code")

        if submit:
            try:
                result = api_client().resend_otp(email.strip())

                st.success(
                    result.get(
                        "message",
                        "Verification code requested."
                    )
                )

            except APIError as exc:
                show_error(exc)

        if st.button("Back to sign in"):
            st.session_state.auth_page = "signin"
            st.rerun()

    # --------------------------------------------------
    # PASSWORD RECOVERY
    # --------------------------------------------------

    # --------------------------------------------------
    # PASSWORD RECOVERY
    # --------------------------------------------------
    elif st.session_state.auth_page == "recovery":

        if reset_token:

            # User arrived through the password reset email link.
            st.subheader("Create a new password")

            if reset_email:
                st.write(f"Resetting password for: {reset_email}")

            st.info("Enter your new password below.")

            with st.form("reset_form"):
                password = st.text_input(
                    "New password",
                    type="password",
                    key="reset_pass"
                )

                confirm = st.text_input(
                    "Confirm new password",
                    type="password",
                    key="reset_confirm"
                )

                submit = st.form_submit_button(
                    "Reset password",
                    use_container_width=True,
                    type="primary"
                )

            if submit:
                if len(password) < 8:
                    st.error("Password must be at least eight characters.")

                elif password != confirm:
                    st.error("Passwords do not match.")

                else:
                    try:
                        result = api_client().reset_password(
                            reset_token,

                            password,

                            reset_email

                        )

                        st.session_state.auth_notice = result.get(
                            "message",
                            "Password reset successfully. You can now sign in."
                        )

                        # Remove the expired/used token from the URL.
                        st.query_params.clear()

                        st.session_state.auth_page = "signin"
                        st.rerun()

                    except APIError as exc:
                        show_error(exc)

        else:

            # User wants to request a password reset email.
            st.subheader("Password recovery")

            with st.form("forgot_form"):
                email = st.text_input(
                    "Registered email",
                    key="forgot_email"
                )

                submit = st.form_submit_button(
                    "Request password reset",
                    use_container_width=True
                )

            if submit:
                try:
                    result = api_client().forgot_password(email.strip())

                    st.success(
                        result.get(
                            "message",
                            "Password reset instructions requested."
                        )
                    )

                except APIError as exc:
                    show_error(exc)

        if st.button("Back to sign in"):
            st.session_state.auth_page = "signin"
            st.rerun()


    st.caption("Smarter investing starts with better insights. Your journey starts with FinPilot")


def format_chat_history(
    history: list[dict]
) -> list[dict]:
    """
    Convert saved PostgreSQL messages into
    the structure used by the Streamlit UI.
    """

    formatted_messages = []

    for message in history:

        role = str(
            message.get("role", "")
        ).lower()

        content = message.get(
            "content",
            ""
        )

        if not isinstance(content, str):
            continue

        if role == "user":
            formatted_messages.append({
                "role": "user",
                "text": content
            })

        elif role == "assistant":
            formatted_messages.append({
                "role": "assistant",
                "data": {
                    "response": content
                }
            })

    return formatted_messages


def sidebar(client: StockAPI) -> None:
    with st.sidebar:
        st.markdown('<div class="brand">📈 Finpilot</span> AI</div>', unsafe_allow_html=True)
        st.caption(st.session_state.auth_email or "Signed in")
        st.write("")
        if st.button(
                "＋ New Chat",
                type="primary",
                use_container_width=True
        ):
            # Wait for the first message before
            # creating a backend session.
            st.session_state.active_session_id = None

            st.rerun()
        st.divider()

        st.subheader("Conversations")

        if not st.session_state.created_sessions:
            st.caption(
                "No conversations found. Start a new chat!"
            )

        for index, item in enumerate(
                st.session_state.created_sessions
        ):

            sid = str(item["id"])

            label = (
                    item.get("title")
                    or f"Conversation {index + 1}"
            )

            is_active = (
                    sid == st.session_state.active_session_id
            )

            if st.button(
                    f"◉ {label}" if is_active else label,
                    key=f"session_{sid}",
                    use_container_width=True
            ):

                try:
                    # Only retrieve history if it hasn't
                    # already been loaded in this visit.
                    if sid not in st.session_state.messages_by_session:
                        history = client.get_chat_history(
                            session_id=sid
                        )

                        formatted_messages = (
                            format_chat_history(history)
                        )

                        st.session_state.messages_by_session[sid] = (
                            formatted_messages
                        )

                    # Activate the selected conversation.
                    st.session_state.active_session_id = sid

                    # Refresh to display saved messages.
                    st.rerun()

                except APIError as exc:
                    show_error(exc)

        sid = st.session_state.active_session_id
        if sid:
            with st.expander("Delete current chat"):
                st.caption("This deletes the whole chat session.")
                confirm = st.checkbox("I want to delete this conversation", key=f"confirm_{sid}")
                if st.button("Delete chat", key=f"delete_{sid}", disabled=not confirm):
                    try:
                        client.delete_session(sid)
                        st.session_state.created_sessions = [
                            s for s in st.session_state.created_sessions if s["id"] != sid
                        ]
                        st.session_state.messages_by_session.pop(sid, None)
                        st.session_state.active_session_id = None
                        st.session_state.notice = "Conversation deleted."
                        st.rerun()
                    except APIError as exc:
                        show_error(exc)

        st.divider()
        with st.expander("Change password"):
            with st.form("change_password_form"):
                current = st.text_input("Current password", type="password")
                new = st.text_input("New password", type="password")
                confirm = st.text_input("Confirm new password", type="password")
                submit = st.form_submit_button("Update password")
            if submit:
                if len(new) < 8:
                    st.error("Password must be at least eight characters.")
                elif new != confirm:
                    st.error("Passwords do not match.")
                else:
                    try:
                        result = client.change_password(current, new)
                        st.success(result.get("message", "Password changed."))
                    except APIError as exc:
                        show_error(exc)

        if st.button("Log out", use_container_width=True):
            logout()
        st.divider()
        st.markdown('<div class="footer-note">Research only · Not personalized investment advice</div>', unsafe_allow_html=True)


def chat_screen(client: StockAPI) -> None:
    st.markdown(
        '<div class="hero"><div class="hero-title">Your AI investment analyst</div>'
        '<div class="hero-desc">Analyze US companies, ETF, explore potential investments, or ask follow-up questions.</div></div>',
        unsafe_allow_html=True,
    )

    if st.session_state.notice:
        st.success(st.session_state.notice)
        st.session_state.notice = None

    sid = st.session_state.active_session_id
    messages = st.session_state.messages_by_session.get(sid, []) if sid else []
    for entry in messages:
        with st.chat_message(entry["role"]):
            if entry["role"] == "user":
                st.markdown(entry["text"])
            else:
                render_response(entry["data"])

    if not sid and not messages:
        st.info("Start typing below. We'll create your session automatically before sending the first message.")
        st.markdown("**Try:** *Analyse Nokia* · *Should I invest in Tesla?* · *Recommend dividend stocks*")

    prompt = st.chat_input("Ask about any US stock or Assets...")
    if not prompt:
        return

    # The API requires the session ID first. Create it lazily on the first prompt.
    if not sid:
        try:
            # Generate title from the first message
            session_title = generate_session_title(
                prompt
            )

            # Create the backend session
            sid = new_chat(
                client,
                title=session_title
            )

        except APIError as exc:
            show_error(exc)
            return

    # Keep the displayed transcript client-side for this Streamlit session.
    messages = st.session_state.messages_by_session[sid]
    messages.append({"role": "user", "text": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)
    with st.chat_message("assistant"):
        with st.spinner("Your AI agents are analyzing..."):
            try:
                result = client.chat(session_id=sid, message=prompt)

                messages.append({"role": "assistant", "data": result})
                st.rerun()
            except APIError as exc:
                show_error(exc)
                st.caption("please, be sure you input a US based asset.")


def main() -> None:
    if not st.session_state.access_token:
        auth_screen()
        return
    client = api_client()
    sidebar(client)
    chat_screen(client)


if __name__ == "__main__":
    main()
