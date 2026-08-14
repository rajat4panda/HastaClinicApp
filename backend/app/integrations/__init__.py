"""Third-party integration adapters.

Currently contains:
  * payment_gateway — Razorpay adapter (P2-01)
"""
from app.integrations.payment_gateway import (  # noqa: F401
    PaymentGatewayAdapter,
    RazorpayAdapter,
    default_adapter,
)
