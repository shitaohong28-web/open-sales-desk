import os
import re
from typing import Dict

from .client import OpenAIClient
from .request_topics import acknowledge
from .prompts import SYSTEM_PROMPT, build_inquiry_prompt


def _is_truthy(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


class InquiryAnalyzer:
    def __init__(self, mock_ai: bool = None) -> None:
        self.mock_ai = (
            _is_truthy(os.getenv("MOCK_AI", "true"))
            if mock_ai is None
            else mock_ai
        )

    def analyze(self, inquiry_text: str) -> Dict[str, str]:
        text = inquiry_text.strip()
        if not text:
            raise ValueError("Inquiry text cannot be empty.")
        if self.mock_ai:
            return self._mock_analysis(text)
        return OpenAIClient().analyze(SYSTEM_PROMPT, build_inquiry_prompt(text))

    @staticmethod
    def _quantity(text: str) -> str:
        # Only count numbers explicitly attached to an order or a unit of goods.
        number = r"([1-9]\d{0,2}(?:,\d{3})+|[1-9]\d*)"
        units = (
            r"(?:pcs?|pieces?|units?|sets?|boxes|cartons?|pairs?|packs?|items?|dozens?)\b"
            r"|[件个套只箱台双包支瓶张条把组盒批]"
        )
        quantity = ""
        for pattern in (
            rf"(?:\b(?:qty|quantity|order quantity|order size)\b|采购数量|数量|订购量|订货量)\s*[:：=]?\s*{number}",
            rf"(?<![A-Za-z0-9_./$€£¥￥-]){number}\s*(?:{units})",
            rf"(?:\b(?:need|order|purchase|buy|want|request)\b|需要|采购|订购|购买)\s*{number}\s+(?=[a-z])",
        ):
            for match in re.finditer(pattern, text, re.I):
                start, end = match.span(1)
                if re.match(
                    r"[/.-]\d|,\d|[a-z0-9_-]+[-_]\d|\s*(?:%|USD\b|EUR\b|RMB\b|元|美元|"
                    r"mm\b|cm\b|kg\b|days?\b|weeks?\b|天|周|年|月|日)",
                    text[end:], re.I,
                ):
                    continue
                if re.search(
                    r"(?:\b(?:moq|price|cost|model|sku|ref|year|date|phone|tel)\b|"
                    r"起订量|单价|型号|日期)\s*[:：#=]?\s*$", text[:start], re.I,
                ):
                    continue
                quantity = match.group(1)
                break
            if quantity:
                break
        return quantity

    @staticmethod
    def _mock_analysis(text: str) -> Dict[str, str]:
        # Added messages precede the original request. Prefer a new quantity when specified.
        quantity = ""
        for excerpt in text.split("\n\n"):
            quantity = InquiryAnalyzer._quantity(excerpt)
            if quantity:
                break

        countries = {
            "usa": "United States", "united states": "United States", "美国": "United States",
            "germany": "Germany", "德国": "Germany", "france": "France", "法国": "France",
            "spain": "Spain", "西班牙": "Spain", "italy": "Italy", "意大利": "Italy",
            "uk": "United Kingdom", "united kingdom": "United Kingdom", "英国": "United Kingdom",
            "japan": "Japan", "日本": "Japan", "canada": "Canada", "加拿大": "Canada",
            "australia": "Australia", "澳大利亚": "Australia", "澳洲": "Australia",
            "china": "China", "中国": "China", "india": "India", "印度": "India",
        }
        country = next((
            label for key, label in countries.items()
            if re.search(rf"(?<![a-z0-9]){key}(?![a-z0-9])" if key.isascii() else key, text, re.I)
        ), "")

        model = re.search(
            r"(?:\b(?:model(?:\s+(?:no\.?|number))?|sku|item no\.?)\b|产品型号|型号|货号)"
            r"\s*[:：#=]?\s*([A-Z0-9_./-]*\d[A-Z0-9_-]*)"
            r"|(?<![A-Z0-9_-])([A-Z]{1,12}[-_]\d+[A-Z0-9_-]*)(?![A-Z0-9_-])",
            text, re.I,
        )
        product = (model.group(1) or model.group(2)) if model else ""
        if not product:
            named = re.search(
                r"(?:\b(?:product(?: name)?|item)\b|产品名称|产品|品名)\s*[:：]\s*([^,，;；\r\n。]{1,100})",
                text, re.I,
            )
            if named:
                product = named.group(1).strip()
        if not product:
            match = re.search(
                r"\b(?:solar(?: garden)? lights?|lights?|furniture|bottles?|bags?|textiles?|hinges?)\b",
                text, re.I,
            )
            product = match.group(0) if match else "Product not specified"

        material_match = re.search(
            r"\b(?:stainless steel|alumini?um|plastic|cotton|wood|glass)\b|不锈钢|铝合金|塑料|棉布|木材|玻璃",
            text, re.I,
        )
        material = material_match.group(0).title() if material_match else ""
        # Preserve the actual request, including qualifiers and negative statements.
        requirement = re.compile(
            r"\b(?:CE|FDA|OEM|ODM|custom(?:ization|ised|ized)?|packaging|samples?|delivery|"
            r"quotes?|quotation|pric(?:e|ing)|certificates?|certification|lead time|shipping|"
            r"specifications?|requirements?|need|want|please|request|require|order|buy|purchase)\b"
            r"|询价|报价|价格|样品|定制|包装|交期|交货|认证|运费|采购|需求|要求|需要|希望|请|订购",
            re.I,
        )
        clauses = re.split(r"[\r\n;；。！？!?]+|(?<=\.)\s+", text)
        requirements = "; ".join(clause.strip() for clause in clauses if requirement.search(clause))
        urgency = "medium"
        if re.search(r"\b(?:not urgent|no rush|not in a hurry)\b|不急|不紧急|无需加急", text, re.I):
            urgency = "low"
        elif re.search(r"\b(?:urgent(?:ly)?|asap|immediately|as soon as possible)\b|紧急|加急|尽快|马上", text, re.I):
            urgency = "high"

        return {
            "customer_country": country,
            "product": product,
            "quantity": quantity,
            "material": material,
            "requirements": requirements,
            "urgency": urgency,
            "suggested_reply": (
                "Dear Customer,\n\nThank you for your inquiry. We are pleased to "
                + (f"assist with your request for {product}. " if product != "Product not specified" else "assist with your request. ")
                + acknowledge(text) +
                "Please confirm your destination port, target delivery date, and "
                "preferred specifications so we can prepare an accurate quotation.\n\n"
                "Best regards,\nSales Team"
            ),
        }
