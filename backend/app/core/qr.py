"""QR code module matrix for authenticator-app enrolment (pure Python, via segno)."""

import segno


def qr_rows(data: str) -> list[str]:
    """Return the QR matrix as rows of '1' (dark) / '0' (light), without the quiet zone.

    The client draws it with DOM nodes only, so the strict CSP (`img-src 'self'`) needs no change.
    """
    code = segno.make(data, error="m", micro=False)
    return ["".join("1" if cell else "0" for cell in row) for row in code.matrix]