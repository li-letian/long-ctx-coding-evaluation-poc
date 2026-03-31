"""Generate JSON Schema from the Pydantic models for external validation."""

import json
import sys
from pathlib import Path

from instance import LongContextInstance, EvalResult

SCHEMA_DIR = Path(__file__).parent


def main() -> None:
    schemas = {
        "instance_schema.json": LongContextInstance,
        "eval_result_schema.json": EvalResult,
    }
    for filename, model_cls in schemas.items():
        schema = model_cls.model_json_schema()
        out = SCHEMA_DIR / filename
        out.write_text(json.dumps(schema, indent=2) + "\n")
        print(f"Wrote {out}")


if __name__ == "__main__":
    main()
