import unittest

from app.ai.analyzer import InquiryAnalyzer


class LocalAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.analyze = InquiryAnalyzer(mock_ai=True).analyze

    def test_model_price_and_date_are_not_quantity(self):
        for text in (
            "Please quote EX-404 by 2027-03-12.",
            "Price: USD 18.40, model EX-404, date 12/09/2027",
            "型号：EX-404，2027年3月12日交货，单价12元",
            "SKU: 404. MOQ: 200 pcs. Please confirm price.",
            "Need 20 days for delivery. Ref: 2027.",
            "Please order EX-404. Quantity: 2027-03-12",
            "Size: 10x20 mm. Model: EX-404",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.analyze(text)["quantity"], "")

    def test_explicit_order_quantities(self):
        for text, count in (
            ("EX-404, 1,200 pcs for delivery in May", "1,200"),
            ("Model EX-404. Qty: 25", "25"),
            ("Need 1200 stainless steel lights", "1200"),
            ("请报价EX-404，采购500件", "500"),
            ("型号EX-404，数量：12", "12"),
            ("EX-404需要200套，另请提供样品", "200"),
            ("20 sets, quantity: 60 pieces", "60"),
            ("EX-404; 500pcs", "500"),
        ):
            with self.subTest(text=text):
                self.assertEqual(self.analyze(text)["quantity"], count)

    def test_request_preserves_wording_without_invented_certification(self):
        request = "Please send the price for EX-404, no certificate required"
        result = self.analyze(request + ". A buyer in Ukraine.")
        self.assertEqual(result["product"], "EX-404")
        self.assertEqual(result["requirements"], request + ".")
        self.assertEqual(result["customer_country"], "")
        self.assertNotIn("CE certification", result["requirements"])
        self.assertEqual(self.analyze("Price for EX-404")["requirements"], "Price for EX-404")

    def test_chinese_and_english_context(self):
        result = self.analyze("英国客户，型号EX-404。需要不锈钢材质；请尽快报价，含运费。")
        self.assertEqual(result["customer_country"], "United Kingdom")
        self.assertEqual(result["material"], "不锈钢")
        self.assertEqual(result["urgency"], "high")
        self.assertIn("请尽快报价，含运费", result["requirements"])
        self.assertEqual(self.analyze("Ship to UK, not urgent")["urgency"], "low")
        self.assertEqual(self.analyze("Ship to UK")["customer_country"], "United Kingdom")
        self.assertEqual(self.analyze("无需加急")["urgency"], "low")
        self.assertEqual(self.analyze("Model: EX-404. Please quote ASAP")["urgency"], "high")

    def test_return_contract_and_empty_input(self):
        result = self.analyze("Hello")
        self.assertEqual(set(result), {"customer_country", "product", "quantity", "material",
                                       "requirements", "urgency", "suggested_reply"})
        self.assertTrue(all(isinstance(value, str) for value in result.values()))
        self.assertEqual(result["requirements"], "")
        with self.assertRaises(ValueError):
            self.analyze(" ")
