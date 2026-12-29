import json
import os
from pathlib import Path

from . import budget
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
        block = budget.reason()
        if block:
            raise AIServiceError(block)
        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if not api_key:
            raise AIServiceError(
                "OPENAI_API_KEY is required when MOCK_AI=false."
            )
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise AIServiceError(
                "The openai package is not installed. Run pip install -r requirements.txt."
            ) from exc

        self._client = OpenAI(api_key=api_key, project=os.environ["OPENAI_PROJECT"],
                              base_url="https://api.openai.com/v1", max_retries=0, timeout=35.0)
        self._model = budget.MODEL

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        schema_name: str,
        schema: Dict[str, Any],
    ) -> Dict[str, Any]:
        try:
            size = len(json.dumps([system_prompt, user_prompt, schema_name, schema],
                                  ensure_ascii=False).encode("utf-8"))
            budget.reserve(size)
            response = self._client.responses.create(
                model=self._model, store=False, max_output_tokens=budget.OUTPUT_CAP,
                instructions=system_prompt,
                input=user_prompt,
                text={
                    "format": {
                        "type": "json_schema",
                        "name": schema_name,
                        "schema": schema,
                        "strict": True,
                    }
                },
            )
            payload = json.loads(response.output_text)
        except budget.BudgetError as exc:
            raise AIServiceError(str(exc)) from exc
        except Exception as exc:
            raise AIServiceError("外部模型未返回有效结果，请核对项目额度或稍后重试。") from exc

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
