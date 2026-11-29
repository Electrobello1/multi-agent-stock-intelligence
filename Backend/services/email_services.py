import os

from html import escape
from urllib.parse import urlencode, urljoin

from dotenv import load_dotenv
from sendbyte import SendByte


load_dotenv()


class EmailService:

    def __init__(self):

        self.api_key = os.getenv(
            "SENDBYTE_API_KEY"
        )

        self.from_email = os.getenv(
            "EMAIL_FROM"
        )

        self.frontend_url = os.getenv(
            "FRONTEND_URL"
        )

        self.password_reset_path = os.getenv(
            "PASSWORD_RESET_PATH",
            "/reset-password"
        )

        if not self.api_key:
            raise RuntimeError(
                "SENDBYTE_API_KEY is not configured."
            )

        if not self.from_email:
            raise RuntimeError(
                "EMAIL_FROM is not configured."
            )

        # Initialise SendByte client
        self.client = SendByte(
            self.api_key
        )

    # =====================================
    # GENERAL EMAIL
    # =====================================
    def send_email(
        self,
        to_email: str,
        subject: str,
        html: str
    ):
        """
        Send a transactional email through SendByte.
        """

        if not to_email:
            raise ValueError(
                "Recipient email is required."
            )

        if not subject:
            raise ValueError(
                "Email subject is required."
            )

        if not html:
            raise ValueError(
                "Email body is required."
            )

        try:

            response = self.client.emails.send(
                from_=self.from_email,
                to=to_email,
                subject=subject,
                html=html
            )

            return response

        except Exception as e:

            raise RuntimeError(
                f"Failed to send email through SendByte: {e}"
            ) from e

    # =====================================
    # EMAIL VERIFICATION OTP
    # =====================================
    def send_verification_otp(
        self,
        to_email: str,
        otp: str
    ):
        """
        Send an email verification OTP.
        """

        subject = "Verify your email"

        safe_otp = escape(str(otp))

        html = f"""
        <html>
            <body>
                <h2>Email Verification</h2>

                <p>
                    Your verification code is:
                </p>

                <h1>{safe_otp}</h1>

                <p>
                    This code expires in 10 minutes.
                </p>

                <p>
                    If you did not create this account,
                    you can ignore this email.
                </p>

                <p>
                    Regards,<br>
                    FinPilot Team
                </p>
            </body>
        </html>
        """

        return self.send_email(
            to_email=to_email,
            subject=subject,
            html=html
        )

    # =====================================
    # PASSWORD RESET EMAIL
    # =====================================
    def send_password_reset_email(
        self,
        to_email: str,
        token: str
    ):
        """
        Send a password-reset email.
        """

        if not self.frontend_url:
            raise RuntimeError(
                "FRONTEND_URL is not configured."
            )

        reset_page = urljoin(
            self.frontend_url.rstrip("/") + "/",
            self.password_reset_path.lstrip("/")
        )

        query_params = urlencode({
            "email": to_email,
            "token": token
        })

        reset_url = f"{reset_page}?{query_params}"

        safe_reset_url = escape(
            reset_url,
            quote=True
        )

        subject = "Reset your password"

        html = f"""
        <html>
            <body>
                <h2>Password Reset</h2>

                <p>
                    We received a request to reset your password.
                </p>

                <p>
                    Click the link below to choose a new password:
                </p>

                <p>
                    <a href="{safe_reset_url}">
                        Reset Password
                    </a>
                </p>

                <p>
                    This link expires in 15 minutes.
                </p>

                <p>
                    If you did not request a password reset,
                    you can ignore this email.
                </p>

                <p>
                    Regards,<br>
                    FinPilot Team
                </p>
            </body>
        </html>
        """

        return self.send_email(
            to_email=to_email,
            subject=subject,
            html=html
        )