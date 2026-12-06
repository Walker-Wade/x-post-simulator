"""Model adapters. mock is the default and does not leave the machine."""

from x_post_simulator.adapters.grok_cli import GROK_CLI
from x_post_simulator.adapters.mock import MOCK
from x_post_simulator.adapters.xai_api import XAI_API

ADAPTERS = {
    "mock": MOCK,
    "grok_cli": GROK_CLI,
    "xai_api": XAI_API,
}
