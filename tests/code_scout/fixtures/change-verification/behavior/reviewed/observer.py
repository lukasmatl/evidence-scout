"""Reviewed demo observer for a pre-produced price document."""

import hashlib
import json
from pathlib import Path

document = Path("outputs/price.json").read_text()
fixture = Path("reviewed/request.json").read_bytes()
print(
    json.dumps(
        {
            "observations": [
                {
                    "scenario_id": "price",
                    "fixture_sha256": hashlib.sha256(fixture).hexdigest(),
                    "document": document,
                    "health": {
                        "price-document": isinstance(json.loads(document), dict)
                    },
                }
            ]
        }
    )
)
