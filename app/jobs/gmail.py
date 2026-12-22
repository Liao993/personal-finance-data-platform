"""Send a report from the owner's Gmail address to itself (both e-mail jobs).

The address and app password live only in macOS Keychain; prod.sh pipes them
on stdin (line 1 = address, line 2 = app password), so they never show in a
command line, an environment variable or a log. SMTPS (TLS, port 465)."""
from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465


def read_credentials(stream) -> tuple[str, str]:
    """(address, app password) from two stdin lines; spaces in the app
    password (Google shows it in groups of 4) are dropped."""
    address = stream.readline().strip()
    password = stream.readline().strip().replace(" ", "")
    if "@" not in address or not password:
        raise ValueError("Expected the e-mail address and the app password on stdin.")
    return address, password


def deliver(message: EmailMessage, address: str, password: str) -> bool:
    """Send the message. False (with the reason printed) when it failed."""
    try:
        context = ssl.create_default_context()
        with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=context, timeout=30) as smtp:
            smtp.login(address, password)
            smtp.send_message(message)
    except smtplib.SMTPAuthenticationError:
        print("FAILED: Gmail refused the login. Make a new app password and run "
              "./prod.sh report-email setup again.")
        return False
    except (smtplib.SMTPException, OSError) as error:
        print(f"FAILED: could not send the e-mail ({type(error).__name__}).")
        return False
    return True
