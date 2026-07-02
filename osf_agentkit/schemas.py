"""Argument schemas for the OSF AgentKit action provider.

Each schema documents the single input an agent must supply. The field
descriptions are written for an LLM planner: concrete, example-bearing, and
matched to how an agent would phrase the task.
"""

from pydantic import BaseModel, Field


class LookupEntitySchema(BaseModel):
    """Resolve a company or person against authoritative public registries."""

    query: str = Field(
        ...,
        description=(
            "An entity identifier for an exact match, OR a company/person name for "
            "candidate matches. Accepted identifiers: US healthcare provider NPI "
            "(10 digits), GLEIF LEI (20 chars), FDIC certificate number, or SEC EDGAR "
            "CIK. Examples: 'Apple Inc', '254900XAWYYH4QOUWQ70' (LEI), '1174150262' (NPI)."
        ),
    )


class ScreenEntitySchema(BaseModel):
    """Sanctions/watchlist screening of a single name."""

    name: str = Field(
        ...,
        description=(
            "Full name of the person or entity to screen against the OFAC SDN, EU "
            "consolidated, and UK OFSI sanctions lists. Example: 'Vladimir Putin'."
        ),
    )


class CheckCveExploitedSchema(BaseModel):
    """Check whether a CVE is actively exploited."""

    cve_id: str = Field(
        ...,
        description=(
            "A CVE identifier in canonical form 'CVE-YYYY-NNNN' (4+ digits in the "
            "sequence number). Example: 'CVE-2021-44228' (Log4Shell)."
        ),
    )
