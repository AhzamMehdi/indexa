"""Built-in audit rules. Importing this package registers them."""

from indexa.audit.rules import (  # noqa: F401
    ai_readiness,
    canonical,
    content,
    crawlability,
    headings,
    indexability,
    links,
    metadata,
    performance,
    security,
    sitemaps,
    structured_data,
)
