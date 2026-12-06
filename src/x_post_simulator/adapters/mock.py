"""Offline reviewer. No network, no key, no charge."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from x_post_simulator.cost import Caps, cost_block
from x_post_simulator.offline_review import review_parts
from x_post_simulator.schema import envelope


def review(
    draft: str,
    *,
    caps: Caps,
    cumulative: Decimal,
    accept_data_terms: bool = False,
) -> dict[str, Any]:
    from x_post_simulator.review_mvp import attach_local

    personas, rewrites, _notes = review_parts(draft)
    payload = envelope(
        draft=draft,
        adapter="mock",
        model=None,
        personas=personas,
        rewrites=rewrites,
        sent_off_machine=False,
        cost=cost_block(
            estimated=Decimal("0"),
            recorded=Decimal("0"),
            cumulative=cumulative,
            caps=caps,
            charged=False,
        ),
    )
    return attach_local(payload, draft, accept_data_terms=accept_data_terms)


MOCK = "mock"
