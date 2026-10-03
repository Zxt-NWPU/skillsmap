import importlib.util
from skillsmap.core.config import ROOT
from skillsmap.core.errors import ApiFailure
from jsonschema.exceptions import ValidationError

path = ROOT / "packages/contracts/api/validation.py"
spec = importlib.util.spec_from_file_location("skillsmap_contract_validation", path)
shared = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shared)


def validate(value, definition):
    try:
        shared.validate(value, definition)
    except ValidationError as error:
        raise ApiFailure(
            "VALIDATION_FAILED", "载荷不符合共享契约：" + ".".join(map(str, error.path))
        ) from error


def validate_graph(value):
    try:
        shared.validate_graph(value)
    except (ValidationError, ValueError) as error:
        raise ApiFailure("INVALID_GRAPH", "候选图包含无效结构") from error
