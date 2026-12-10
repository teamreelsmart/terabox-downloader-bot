"""UPI payment URI and pure-Python QR PNG generator via segno."""

from __future__ import annotations

import io
from urllib.parse import quote

try:
    import segno
except ImportError:  # pragma: no cover
    segno = None


def build_upi_uri(
    upi_id: str,
    payee_name: str,
    amount_inr: int,
    user_id: int,
) -> str:
    """Build standard UPI deep-link URI with fixed amount and user_id as note."""
    pa = quote(upi_id.strip(), safe="@._-")
    pn = quote((payee_name or "TeraBox Bot").strip())
    tn = quote(str(user_id))
    return f"upi://pay?pa={pa}&pn={pn}&am={amount_inr}&cu=INR&tn={tn}"


def generate_upi_qr_png(
    upi_id: str,
    payee_name: str,
    amount_inr: int,
    user_id: int,
) -> bytes:
    """Generate a high-contrast QR code PNG in memory (no Pillow required)."""
    if segno is None:
        raise RuntimeError("segno is not installed.")
    uri = build_upi_uri(
        upi_id=upi_id,
        payee_name=payee_name,
        amount_inr=amount_inr,
        user_id=user_id,
    )
    qr = segno.make(uri, error="M")
    buf = io.BytesIO()
    qr.save(buf, kind="png", scale=9, border=2, dark="#111827", light="#FFFFFF")
    return buf.getvalue()
