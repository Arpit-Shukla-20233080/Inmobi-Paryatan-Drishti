"""Check the configured native Ollama model with invented, non-project inputs."""

import argparse
import asyncio
import json
from pathlib import Path
import sys
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.ai.ollama_client import OllamaClient
from app.core.config import Settings


class EquipmentObservation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    equipment_id: str = Field(min_length=1, max_length=32)
    condition: Literal["operational", "needs_service"]
    missing_information: list[str] = Field(max_length=3)


async def run(args):
    settings = Settings()
    async with OllamaClient(settings) as client:
        status = await client.get_model_status()
        report = {"status_before": status.model_dump(mode="json")}
        if status.installed is not True or args.status_only:
            return report, status.installed is True
        checks = {}
        if args.preload or args.preload_only:
            preload = await client.preload_model()
            checks["preload"] = preload.status == "SUCCEEDED"
            report["preload"] = preload.model_dump(mode="json", exclude={"value"})
        if not args.preload_only and all(checks.values()):
            text = await client.generate_text("Reply with exactly the word READY.")
            checks["plain_text_generation"] = text.status == "SUCCEEDED" and bool(text.value and text.value.strip())
            report["text"] = text.model_dump(mode="json", exclude={"value"})
            structured = await client.generate_structured(
                "Lamp LAMP-7 is operational. Its battery capacity was not recorded. "
                "Return equipment_id LAMP-7, condition operational, and the single item "
                '"battery capacity" in missing_information.',
                EquipmentObservation,
            )
            value = structured.value
            checks["structured_json_validation"] = value is not None
            checks["generic_observation_matches"] = (
                value is not None and value.equipment_id == "LAMP-7" and value.condition == "operational"
                and value.missing_information == ["battery capacity"]
            )
            report["structured"] = structured.model_dump(mode="json", exclude={"value"})
            oversized = await client.generate_text("x" * settings.llm_context_length)
            checks["oversized_input_rejected"] = (
                oversized.error_code == "INPUT_CONTEXT_LIMIT" and oversized.attempt_count == 0 and oversized.value is None
            )
            report["oversized_input"] = oversized.model_dump(mode="json", exclude={"value"})
        report["status_after"] = (await client.get_model_status()).model_dump(mode="json")
        if args.preload or args.preload_only:
            checks["loaded_in_memory"] = report["status_after"]["loaded"] is True
        report["checks"] = checks
        return report, all(checks.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--status-only", action="store_true")
    mode.add_argument("--preload-only", action="store_true")
    mode.add_argument("--preload", action="store_true", help="Preload before text and structured checks")
    args = parser.parse_args()
    try:
        report, passed = asyncio.run(run(args))
    except ValidationError:
        report, passed = {"error_code": "INVALID_CONFIGURATION"}, False
    print(json.dumps({**report, "passed": passed}, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
