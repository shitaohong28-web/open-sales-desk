import json
import os
from pathlib import Path

from . import budget, settings
from typing import Any, Dict

try:
    from dotenv import load_dotenv
except ImportError:
    def load_dotenv(path: Path) -> None:
        if not path.exists():
            return
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())

PROJECT_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(PROJECT_ROOT / ".env")

INQUIRY_JSON_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "customer_country": {"type": "string"},
        "product": {"type": "string"},
        "quantity": {"type": "string"},
        "material": {"type": "string"},
        "requirements": {"type": "string"},
        "urgency": {"type": "string", "enum": ["low", "medium", "high"]},
        "suggested_reply": {"type": "string"},
    },
    "required": [
        "customer_country",
        "product",
        "quantity",
        "material",
        "requirements",
        "urgency",
        "suggested_reply",
    ],
    "additionalProperties": False,
}


class AIServiceError(RuntimeError):
    """Raised when the configured AI provider cannot return a valid result."""


class OpenAIClient:
    def __init__(self) -> None:
        self._config = settings.current()
        block = budget.reason(self._config)
        if block:
            raise AIServiceError(block)

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        schema_name: str,
        schema: Dict[str, Any],
    ) -> Dict[str, Any]:
        try:
            from openai import OpenAI
            size = len(json.dumps([system_prompt, user_prompt, schema_name, schema],
                                  ensure_ascii=False).encode("utf-8"))
            config = self._config
            with OpenAI(api_key=config.api_key, project=config.project,
                        base_url="https://api.openai.com/v1", max_retries=0, timeout=35.0) as client:
                budget.reserve(size, config)
                response = client.responses.create(
                    model=config.model, store=False, max_output_tokens=budget.OUTPUT_CAP,
                    instructions=system_prompt, input=user_prompt,
                    text={"format": {"type": "json_schema", "name": schema_name,
                                     "schema": schema, "strict": True}},
                )
            payload = json.loads(response.output_text)
        except budget.BudgetError as exc:
            raise AIServiceError(str(exc)) from None
        except Exception:
            # SDK messages and traces can contain tokens and submitted text.
            raise AIServiceError("外部模型未返回有效结果，请核对密钥、项目、模型权限与额度。") from None

        if not isinstance(payload, dict):
            raise AIServiceError("OpenAI returned an invalid structured payload.")
        return payload

    def analyze(self, system_prompt: str, user_prompt: str) -> Dict[str, str]:
        payload = self.generate_structured(
            system_prompt,
            user_prompt,
            "inquiry_analysis",
            INQUIRY_JSON_SCHEMA,
        )
        return {field: str(payload.get(field, "")) for field in INQUIRY_JSON_SCHEMA["required"]}
