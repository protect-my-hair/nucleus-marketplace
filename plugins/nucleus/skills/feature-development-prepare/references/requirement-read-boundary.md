# Requirement Read Boundary

Feature development prepare can read requirement artifacts only when context declares them as read-only inputs.

Blocked cases:

- Required requirement artifact is missing.
- Requirement artifact has a write policy other than `read-only`.
- Requirement artifact path is outside `docs/requirement/**`.
- Planned writes include `docs/requirement/**`.

The runtime records path, hash, byte size, and a short summary. It does not copy requirement content into candidates.
