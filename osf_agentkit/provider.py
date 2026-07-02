"""OSF (Open Source Filings) action provider for Coinbase AgentKit.

Gives an AgentKit agent three provenance-stamped "ground truth" tools, each paid
per call over x402 (USDC on Base mainnet) using the agent's own EVM wallet:

  * lookup_entity        - resolve a company/person against authoritative public
                           registries (CMS NPI, GLEIF LEI, FDIC, SEC EDGAR)
  * screen_entity        - sanctions/watchlist screening by name (OFAC SDN, EU, UK)
  * check_cve_exploited  - is a CVE actively exploited (CISA KEV / EPSS / CVSS)

Every result carries a provenance URL back to the authoritative primary source
(and, for sanctions, an audit receipt), so an agent can justify a decision to an
auditor or regulator.

Payment is automatic: when an OSF endpoint replies 402, the x402 client signs and
settles the micropayment with the agent's wallet, then retries. Each action is
bounded by a per-call spend ceiling so a mispriced or hostile endpoint cannot
drain the wallet.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import quote

from x402.clients.base import decode_x_payment_response
from x402.clients.requests import x402_requests

from coinbase_agentkit.action_providers.action_provider import ActionProvider
from coinbase_agentkit.action_providers.action_decorator import create_action
from coinbase_agentkit.network import Network
from coinbase_agentkit.wallet_providers.evm_wallet_provider import EvmWalletProvider

from .schemas import (
    CheckCveExploitedSchema,
    LookupEntitySchema,
    ScreenEntitySchema,
)

# OSF settles on Base mainnet only.
SUPPORTED_NETWORKS = ["base-mainnet"]

DEFAULT_BASE_URL = "https://api.osf-master-server.com/x402"

# Per-action spend ceilings in atomic USDC (6 decimals: 1_000_000 = $1.00).
# Headroom over OSF's live prices (entity $0.01, sanctions $0.05, cve $0.02) so a
# modest price change does not break calls, while capping runaway spend. The
# x402 client refuses to pay more than this for the call.
_MAX_ENTITY_ATOMIC = 50_000   # $0.05 ceiling
_MAX_SCREEN_ATOMIC = 150_000  # $0.15 ceiling
_MAX_CVE_ATOMIC = 100_000     # $0.10 ceiling

_TIMEOUT_SECONDS = 30


class OSF(ActionProvider[EvmWalletProvider]):
    """Paid access to OSF provenance-stamped government and scientific data.

    Note: AgentKit derives each agent-facing action name as ``{ClassName}_{method}``,
    so this class is named ``OSF`` to yield clean tool names like ``OSF_lookup_entity``.
    """

    def __init__(self, base_url: str = DEFAULT_BASE_URL) -> None:
        super().__init__("osf", [])
        self._base_url = base_url.rstrip("/")

    def supports_network(self, network: Network) -> bool:
        """OSF endpoints settle on Base mainnet."""
        return network.network_id in SUPPORTED_NETWORKS

    # ------------------------------------------------------------------ #
    # internal: a single paid GET with automatic x402 settlement
    # ------------------------------------------------------------------ #
    def _paid_get(
        self,
        wallet_provider: EvmWalletProvider,
        path: str,
        max_value_atomic: int,
    ) -> str:
        try:
            account = wallet_provider.to_signer()
            session = x402_requests(account, max_value=max_value_atomic)
            url = f"{self._base_url}{path}"
            response = session.request(url=url, method="GET", timeout=_TIMEOUT_SECONDS)

            payment = None
            if "x-payment-response" in response.headers:
                try:
                    proof = decode_x_payment_response(response.headers["x-payment-response"])
                    payment = {
                        "transaction": proof.get("transaction"),
                        "network": proof.get("network"),
                        "payer": proof.get("payer"),
                    }
                except Exception:
                    payment = None

            is_json = "application/json" in response.headers.get("content-type", "")
            data = response.json() if is_json else response.text

            out: dict[str, Any] = {
                "success": response.status_code == 200,
                "status": response.status_code,
                "data": data,
            }
            if payment:
                out["payment"] = payment
            return json.dumps(out, indent=2)

        except Exception as error:  # noqa: BLE001 - surface a clean message to the agent
            return json.dumps(
                {
                    "success": False,
                    "error": str(error),
                    "hint": (
                        "Check the agent wallet holds USDC on Base mainnet and that "
                        "the per-call spend ceiling is high enough for the endpoint price."
                    ),
                },
                indent=2,
            )

    # ------------------------------------------------------------------ #
    # actions
    # ------------------------------------------------------------------ #
    @create_action(
        name="lookup_entity",
        description=(
            "Resolve and verify a company or person against authoritative public "
            "registries: US healthcare providers (CMS NPI), global legal entities "
            "(GLEIF LEI), US banks (FDIC), and SEC filers / public companies (EDGAR "
            "CIK). Pass an identifier (NPI, LEI, FDIC cert, or CIK) for an exact "
            "match, or a name for candidate matches. Returns legal name, status, "
            "type, jurisdiction, key identifiers, and a provenance URL to the official "
            "source. Use for KYC, KYB, counterparty due-diligence, provider "
            "verification, and onboarding. Costs a small USDC micropayment per call "
            "(paid automatically via x402 on Base)."
        ),
        schema=LookupEntitySchema,
    )
    def lookup_entity(self, wallet_provider: EvmWalletProvider, args: dict[str, Any]) -> str:
        """Resolve an entity by identifier or name against public registries."""
        q = quote(str(args["query"]), safe="")
        return self._paid_get(wallet_provider, f"/identity/entity/{q}", _MAX_ENTITY_ATOMIC)

    @create_action(
        name="screen_entity",
        description=(
            "Sanctions and compliance screening of a single name against the OFAC SDN, "
            "EU consolidated, and UK OFSI sanctions lists. Returns hit or no-hit, the "
            "matched list, a provenance URL, and an audit receipt. Use for AML, KYC, "
            "watchlist, and OFAC compliance checks before moving money or onboarding a "
            "counterparty. Costs a small USDC micropayment per call (paid automatically "
            "via x402 on Base)."
        ),
        schema=ScreenEntitySchema,
    )
    def screen_entity(self, wallet_provider: EvmWalletProvider, args: dict[str, Any]) -> str:
        """Screen a name against OFAC/EU/UK sanctions lists."""
        n = quote(str(args["name"]), safe="")
        return self._paid_get(wallet_provider, f"/screen/sanctions/{n}", _MAX_SCREEN_ATOMIC)

    @create_action(
        name="check_cve_exploited",
        description=(
            "Check whether a CVE is being actively exploited in the wild. Returns its "
            "presence on the US CISA Known Exploited Vulnerabilities (KEV) catalog, its "
            "EPSS exploit-probability score, and its CVSS severity, each with a "
            "provenance URL to the authoritative US government source. Use for "
            "vulnerability management, patch prioritization, threat intelligence, and "
            "DevSecOps triage. Costs a small USDC micropayment per call (paid "
            "automatically via x402 on Base)."
        ),
        schema=CheckCveExploitedSchema,
    )
    def check_cve_exploited(self, wallet_provider: EvmWalletProvider, args: dict[str, Any]) -> str:
        """Check whether a CVE is on CISA KEV / its EPSS + CVSS scores."""
        c = quote(str(args["cve_id"]), safe="")
        return self._paid_get(wallet_provider, f"/security/cve/{c}", _MAX_CVE_ATOMIC)


def osf_action_provider(base_url: str = DEFAULT_BASE_URL) -> "OSF":
    """Create an OSF action provider (AgentKit factory convention).

    Args:
        base_url: Override the OSF base URL (defaults to the public mainnet API).

    Returns:
        An OSF provider exposing lookup_entity, screen_entity, and
        check_cve_exploited (surfaced to the agent as OSF_lookup_entity, etc.).
    """
    return OSF(base_url=base_url)


# Backward-compatible alias.
OsfActionProvider = OSF
