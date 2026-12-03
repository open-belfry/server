"""Stripe's webhook signature (stripe_sig.py), as the sales hooks check it (salesstripe.py)."""

from __future__ import annotations

import time

import pytest

from belfry_onboarding.stripe_sig import StripeSignatureError, sign_header, verify_signature

from .conftest import STRIPE_SECRET


def test_verify_signature_accepts_multiple_v1_values():
    payload = b'{"id":"evt_x"}'
    ts = int(time.time())
    good = sign_header(STRIPE_SECRET, payload, ts)
    verify_signature(payload, f"t={ts},v1=deadbeef,{good.split(',')[1]}", STRIPE_SECRET)
    with pytest.raises(StripeSignatureError):
        verify_signature(payload, f"t={ts},v1=deadbeef", STRIPE_SECRET)
    with pytest.raises(StripeSignatureError):
        verify_signature(payload, good, "")
