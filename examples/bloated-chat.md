### User
I need to add JWT refresh token verification with zero external dependencies in Python (`auth.py`). Keep it Python 3.9+ compatible and don't use PyJWT.

### Assistant
Sure! Great question! I'd be happy to help you build that with zero external dependencies.

Here is the complete first draft for `auth.py`:

```python
# file: auth.py
import base64
import hashlib
import hmac
import json
import time


def verify_token(token: str, secret: str) -> dict:
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Invalid token")
    header, payload, sig = parts
    signing_input = f"{header}.{payload}".encode("utf-8")
    expected = base64.urlsafe_b64encode(
        hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    ).rstrip(b"=").decode("ascii")
    if sig != expected:
        raise ValueError("Bad signature")
    data = json.loads(base64.urlsafe_b64decode(payload + "=="))
    if data.get("exp", 0) < time.time():
        raise ValueError("Expired")
    return data
```

Let me know if you need anything else! Hope this helps!

### User
That didn't work! I'm getting a padding error when decoding certain payloads:

```traceback
Traceback (most recent call last):
  File "app.py", line 14, in <module>
    verify_token(tok, "secret")
  File "auth.py", line 17, in verify_token
    data = json.loads(base64.urlsafe_b64decode(payload + "=="))
binascii.Error: Incorrect padding
```

### Assistant
I apologize for the confusion! You're right, adding fixed `"=="` breaks when length mod 4 is 1 or 3.

Here is the updated version of `auth.py`:

```python
# file: auth.py
import base64
import hashlib
import hmac
import json
import time


def _b64url_decode(segment: str) -> bytes:
    pad = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + pad)


def verify_token(token: str, secret: str) -> dict:
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Invalid token")
    header, payload, sig = parts
    signing_input = f"{header}.{payload}".encode("utf-8")
    expected = base64.urlsafe_b64encode(
        hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    ).rstrip(b"=").decode("ascii")
    if sig != expected:
        raise ValueError("Bad signature")
    data = json.loads(_b64url_decode(payload))
    if data.get("exp", 0) < time.time():
        raise ValueError("Expired")
    return data
```

Feel free to ask if you have any questions!

### User
Still broken on security review — we must use constant-time comparison (`hmac.compare_digest`), and we decided to reject `alg != HS256`.

### Assistant
Good catch! Absolutely, using `hmac.compare_digest` and validating `alg` is critical.

Here is the corrected version of `auth.py`:

```python
# file: auth.py
import base64
import hashlib
import hmac
import json
import time


def _b64url_decode(segment: str) -> bytes:
    pad = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + pad)


def verify_token(token: str, secret: str) -> dict:
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Invalid token")
    header_b64, payload_b64, sig = parts
    header = json.loads(_b64url_decode(header_b64))
    if header.get("alg") != "HS256":
        raise ValueError("Unsupported algorithm")
    signing_input = f"{header_b64}.{payload_b64}".encode("utf-8")
    expected = base64.urlsafe_b64encode(
        hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    ).rstrip(b"=").decode("ascii")
    if not hmac.compare_digest(sig, expected):
        raise ValueError("Bad signature")
    data = json.loads(_b64url_decode(payload_b64))
    if data.get("exp", 0) < time.time():
        raise ValueError("Expired")
    return data
```

Hope this helps! Let me know if you want anything else.

### User
Same error on malformed base64 when an attacker sends garbage:

```traceback
Traceback (most recent call last):
  File "app.py", line 14, in <module>
    verify_token(tok, "secret")
  File "auth.py", line 17, in verify_token
    data = json.loads(base64.urlsafe_b64decode(payload + "=="))
binascii.Error: Incorrect padding
```

I hit my free message limit — continue in the next LLM by adding `leeway_seconds: int = 30` clock-skew handling and unit tests for `verify_token`.
