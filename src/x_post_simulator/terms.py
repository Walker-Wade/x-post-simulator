"""Data terms for the optional backtest. The command prints this before it reads a file."""

from __future__ import annotations

import hashlib

DATA_TERMS = """DATA TERMS — public-account backtest experiment

This command is optional and off unless you pass --accept-data-terms.
It does not predict likes, reposts, impressions, reach, or virality.

By passing the flag you confirm:

1. You have read these terms in this run.
2. Every post in the file is one you are willing to analyze on this machine.
   The file shipped with this repository is fictional. A file of real public
   posts, if you supply one from outside the repository, stays local.
3. You will not use this tool to copy, republish, or bulk-archive other
   people's posts. This scaffold refuses files larger than 25 posts.
4. This program does not fetch posts from X and does not send backtest posts
   to a model. The score is tag overlap with notes stored in the file.
   It is not a measure of likes, reach, or virality.
5. You will not commit a scrape, a private post, or someone else's posts
   into this repository.
"""


def terms_sha256() -> str:
    return hashlib.sha256(DATA_TERMS.encode("utf-8")).hexdigest()
