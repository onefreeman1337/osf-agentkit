"""OSF action provider for Coinbase AgentKit.

Provenance-stamped sanctions, entity, and CVE data for AI agents, paid per call
over x402 (USDC on Base mainnet).
"""

from .provider import OSF, OsfActionProvider, osf_action_provider

__all__ = ["OSF", "OsfActionProvider", "osf_action_provider"]
__version__ = "0.1.1"
