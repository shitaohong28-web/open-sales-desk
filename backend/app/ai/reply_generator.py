import json
import os
import re

from typing import Any, Optional

from .request_topics import acknowledge

from .client import AIServiceError, OpenAIClient
from .prompts import REPLY_SYSTEM_PROMPT, build_reply_prompt


REPLY_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "subject": {"type": "string"},
        "body": {"type": "string"},
        "follow_up_question": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
    "required": ["subject", "body", "follow_up_question"],
    "additionalProperties": False,
}


def _is_truthy(value: Optional[str]) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


class ReplyGenerator:
    def __init__(self) -> None:
        self.mock_ai = _is_truthy(os.getenv("MOCK_AI", "true"))

    def generate(
        self,
        inquiry_text: str,
        matched_products: list[dict[str, Any]],
        reply_type: str,
        language: str,
        tone: str,
        knowledge_context: Optional[list[dict[str, Any]]] = None,
    ) -> dict[str, Any]:
        knowledge_context = sorted(
            knowledge_context or [],
            key=lambda item: {"HIGH": 0, "MEDIUM": 1, "LOW": 2}.get(
                str(item.get("importance", "LOW")), 3
            ),
        )
        if self.mock_ai:
            return self._generate_mock(
                inquiry_text, matched_products, reply_type, knowledge_context
            )

        # Keep raw source paths, approval records and internal metadata on this server.
        excerpts = [
            {key: value for key, value in self._citation(row).items() if key != "provenance"}
            for row in knowledge_context
        ]
        products = [
            {key: row[key] for key in ("model_number", "product_name", "category",
                                       "material", "size", "surface_finish", "packaging",
                                       "moq", "oem_odm", "description")
             if isinstance(row.get(key), (str, int, float))}
            for row in matched_products
        ]
        payload = OpenAIClient().generate_structured(
            REPLY_SYSTEM_PROMPT,
            build_reply_prompt(
                inquiry_text,
                json.dumps(products, ensure_ascii=False),
                json.dumps(excerpts, ensure_ascii=False),
                reply_type,
                language,
                tone,
            ),
            "sales_reply",
            REPLY_JSON_SCHEMA,
        )
        questions = payload.get("follow_up_question", [])
        if not isinstance(questions, list):
            raise AIServiceError("OpenAI returned an invalid follow-up question list.")
        return {
            "subject": str(payload.get("subject", "")),
            "body": str(payload.get("body", "")),
            "follow_up_question": [str(item) for item in questions],
            "knowledge_sources": [
                self._citation(item) for item in knowledge_context
            ],
        }

    @staticmethod
    def _citation(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "document_name": str(
                item.get("document_name") or item.get("name") or ""
            ),
            "chunk_id": int(item.get("chunk_id") or 0),
            "content": str(item.get("content") or item.get("excerpt") or ""),
            "category": str(item.get("category") or "faq"),
            "importance": str(item.get("importance") or "LOW"),
            **({"provenance": item["provenance"]} if item.get("provenance") else {}),
        }

    @staticmethod
    def _generate_mock(
        inquiry_text: str,
        matched_products: list[dict[str, Any]],
        reply_type: str,
        knowledge_context: list[dict[str, Any]],
    ) -> dict[str, Any]:
        subjects = {
            "initial": "Your Product Inquiry",
            "follow_up": "Follow-up on Your Inquiry",
            "product_introduction": "Product Recommendation",
            "requirement_confirmation": "Confirmation of Your Requirements",
        }
        openings = {
            "initial": "Thank you for your inquiry and interest in our products.",
            "follow_up": "I am following up regarding your recent product inquiry.",
            "product_introduction": "Thank you for the opportunity to introduce a suitable product.",
            "requirement_confirmation": "Thank you for sharing your requirements.",
        }

        product_paragraphs: list[str] = []
        for product in matched_products[:3]:
            name = str(product.get("product_name") or "").strip()
            model = str(product.get("model_number") or "").strip()
            if not name and not model:
                continue
            identity = name
            if model:
                identity = f"{identity} (Model {model})" if identity else f"Model {model}"
            facts = [
                value
                for value in (
                    f"Material: {product.get('material')}" if product.get("material") else "",
                    str(product.get("description") or "").strip(),
                    f"OEM/ODM: {product.get('oem_odm')}" if product.get("oem_odm") else "",
                )
                if value
            ]
            knowledge_summary = str(product.get("knowledge_summary") or "").strip()
            if knowledge_summary:
                facts.append(knowledge_summary)
            selling_points = product.get("selling_points") or []
            if isinstance(selling_points, list):
                facts.extend(str(item).strip() for item in selling_points if str(item).strip())
            paragraph = f"Based on your requirements, {identity} may be a suitable option."
            if facts:
                paragraph += " " + " ".join(facts[:3])
            product_paragraphs.append(paragraph)

        product_section = "\n\n".join(product_paragraphs) or (
            "We will review your requirements and recommend a suitable model "
            "after the key specifications are confirmed."
        )

        knowledge_paragraphs = []
        for item in knowledge_context[:2]:
            excerpt = " ".join(
                str(item.get("content") or item.get("excerpt") or "").split()
            )
            if excerpt:
                knowledge_paragraphs.append(
                    f"According to our company information, {excerpt[:350]}"
                )
        knowledge_section = ""
        if knowledge_paragraphs:
            knowledge_section = "\n\n" + "\n\n".join(knowledge_paragraphs)

        acknowledgment = acknowledge(inquiry_text)
        lowered = inquiry_text.lower()
        questions: list[str] = []
        if not re.search(r"\b\d+\s*(pcs?|pieces?|sets?|units?|containers?)\b", lowered):
            questions.append("What quantity do you require?")
        if not re.search(r"\b(material|steel|brass|aluminum|aluminium|zinc|plastic)\b", lowered):
            questions.append("Do you have a preferred material or specification?")
        if not re.search(
            r"\b(ship(?:ped|ping)?|deliver(?:ed|y)?|destination|port|country|city|address)\b"
            r"|\bto\s+[a-z]{3,}",
            lowered,
        ):
            questions.append("What is the destination country or port?")
        if not re.search(r"\b(urgent|deadline|delivery|lead time|need by|required by)\b", lowered):
            questions.append("What is your required delivery timeframe?")

        question_text = ""
        if questions:
            question_text = "\n\nTo prepare an accurate proposal, could you please confirm:\n"
            question_text += "\n".join(f"- {question}" for question in questions)

        body = (
            f"Dear Customer,\n\n{openings.get(reply_type, openings['initial'])}\n\n"
            f"{acknowledgment}{product_section}{knowledge_section}{question_text}\n\n"
            "Once these details are confirmed, "
            "we can provide the appropriate commercial information for your review."
            "\n\nBest regards,\nSales Team"
        )
        return {
            "subject": subjects.get(reply_type, subjects["initial"]),
            "body": body,
            "follow_up_question": questions,
            "knowledge_sources": [
                ReplyGenerator._citation(item) for item in knowledge_context
            ],
        }
