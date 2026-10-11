"""Retired model reviewer entry point.

The local runtime has one WorkBuddy model identity. Reusing that model for
generation and review is not independent review, so this module performs no
transport and creates no report, signature, or publication authorization.
"""


class IndependentReviewerUnavailable(RuntimeError):
    pass


class IndependentGraphReviewer:
    """Compatibility name that fails closed; no model client is retained."""

    method_version = "retired-no-independent-review-source-v1"

    def __init__(self, *_args, **_kwargs):
        pass

    def review(self, _request):
        raise IndependentReviewerUnavailable(
            "No independent reviewer source is configured; candidate remains pending"
        )
