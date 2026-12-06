"""Pre-post reviewer for X drafts.

Given a draft, produce a multi-persona critique and three rewrites.
This package does not predict engagement, post to X, take payment, or
create accounts.
"""

__version__ = "0.1.0"

BANNER = "simulated review, not a traffic forecast"
DISCLAIMER = (
    "Simulated review, not a traffic forecast. "
    "Critique and rewrites only. This does not predict likes, reposts, "
    "impressions, reach, or virality."
)

PERSONAS = (
    ("skeptical_peer", "Skeptical peer"),
    ("busy_scanner", "Busy scanner"),
    ("careful_editor", "Careful editor"),
)
REWRITES = (
    ("tighter", "Tighter"),
    ("more_specific", "More specific"),
    ("lower_claim", "Lower claim"),
)

MAX_DRAFT_CHARS = 20_000
PROBE_CAP_USD = "0.25"
STOP_USD = "3.00"
DEFAULT_MODEL = "grok-4.7"
XAI_CHAT_URL = "https://api.x.ai/v1/chat/completions"
