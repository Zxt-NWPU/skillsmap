"""Small, optional soft-evidence BKT baseline; no training or external deps."""

import json

from skillsmap_algorithms.learner_modeling.soft_bkt import (
    load_default_config,
    update_probability,
    update_sequence,
)

__all__ = ["load_default_config", "update_probability", "update_sequence"]


if __name__ == "__main__":
    print(json.dumps(load_default_config(), ensure_ascii=False, indent=2))
