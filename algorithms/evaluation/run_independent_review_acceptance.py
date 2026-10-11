"""Retired historical entry point for a GLM independent-review live probe.

Old reports remain readable, but the local WorkBuddy-only runtime has no
independent reviewer source. This entry point never loads private settings or
contacts a model. Human review remains available through the normal service.
"""

import argparse
import json


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Refuse: no independent reviewer is configured")
    parser.parse_args(argv)
    report = {
        "status": "not_configured",
        "reason": "independent_reviewer_source_unavailable",
        "provider": None,
        "model": None,
        "model_calls": 0,
        "search_calls": 0,
        "publication_authorized": False,
        "human_review_available": "through the normal server-authorized workflow",
    }
    print(json.dumps(report, ensure_ascii=False))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
