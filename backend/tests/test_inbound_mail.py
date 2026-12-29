import os
import unittest
from email.message import EmailMessage
from unittest.mock import patch

from app import inbound_mail as mail


ID = "01234567-89ab-4cde-8f01-23456789abcd"
SUBJECT = f"New Product Inquiry - Example - {ID}"
FORM = f"姓名：张三\n邮箱：Buyer@example.test\nInquiry ID: {ID}\n公司：Example\n留言：询价\n数量：50"


def eml(body, sender="noreply@formsubmit.co", subject=SUBJECT, html=False, **extra):
    msg = EmailMessage()
    msg["From"] = sender
    if subject:
        msg["Subject"] = subject
    for key, value in extra.items():
        msg[key.replace("_", "-")] = value
    msg.set_content(body, subtype="html" if html else "plain")
    return msg


class Parsing(unittest.TestCase):
    def test_formsubmit_aliases(self):
        for label in ("Inquiry_ID", "inquiryId"):
            table = "<table>" + "".join(
                f"<tr><th>{key}</th><td>{value}</td></tr>"
                for key, value in (("Name", "Value"), ("Name", "Buyer"),
                                   ("Email", "buyer@example.test"), (label, ID),
                                   ("Phone / WhatsApp", "+123"), ("productCategories", "A"),
                                   ("specificModels", "B"), ("quantity", "20"))
            ) + "</table>"
            item = mail.parse_eml(eml(table, html=True).as_bytes())
            self.assertEqual((item.name, item.phone, item.external_id), ("Buyer", "+123", ID))
            self.assertEqual((item.categories, item.message, item.models, item.quantity), ("A", "", "B", "20"))
            self.assertTrue(item.requires_identity)

    def test_ambiguous_and_wrong_id(self):
        msg = eml("Hello", "a@example.test", "Hi")
        self.assertEqual(mail.parse_eml(msg.as_bytes()).disposition, "review")
        msg = eml(FORM.replace(ID, ID[::-1]), Authentication_Results="mx.test; dmarc=pass header.from=formsubmit.co")
        self.assertEqual(mail.parse_eml(msg.as_bytes()).disposition, "review")
        msg = eml(FORM, Authentication_Results="mx.test; dmarc=pass header.from=formsubmit.co.invalid")
        self.assertEqual(mail.parse_eml(msg.as_bytes()).disposition, "review")
        self.assertEqual(mail.parse_message("a@example.test", "Fw: quote", "Hi").disposition, "review")

    def test_mime_charset_and_attachment(self):
        msg = eml("请报价", "a@example.test", "采购需求")
        msg.set_content("请报价", charset="gb18030")
        msg.add_attachment(b"secret", maintype="text", subtype="plain", filename="file.txt")
        item = mail.parse_eml(msg.as_bytes())
        self.assertEqual((item.subject, item.message), ("采购需求", "请报价"))

    @patch.dict(os.environ, SALES_IMAP_AUTH_ID="mx.example.test")
    def test_table_and_plain(self):
        table = "<table>" + "".join(
            f"<tr><th>{label}</th><td>{value}</td></tr>"
            for label, value in (("Name", "A"), ("Email", "buyer@example.test"),
                                 ("Inquiry ID", ID), ("Specific Models / Requirements", "X-1"),
                                 ("Message", "price &amp; samples"), ("Quantity", "50"))
        ) + "</table>"
        for html, body in [(True, table), (False, FORM)]:
            msg = eml(body, html=html, Reply_To="buyer@example.test",
                      Authentication_Results="mx.example.test; dmarc=pass header.from=formsubmit.co")
            item = mail.parse_eml(msg.as_bytes())
            self.assertEqual((item.channel, item.external_id, item.disposition, item.quantity),
                             ("website", ID, "accept", "50"))
            self.assertEqual(item.email, "buyer@example.test")
            self.assertEqual(item.models if html else item.name, "X-1" if html else "张三")

    def test_no_forged_form(self):
        for sender, reply, auth in [
            ("buyer@example.test", "buyer@example.test", "dmarc=pass header.from=formsubmit.co"),
            ("notice@formsubmit.co", "other@example.test", "dmarc=pass header.from=formsubmit.co"),
            ("notice@formsubmit.co", "buyer@example.test", "dmarc=fail header.from=formsubmit.co"),
        ]:
            msg = eml(FORM, sender, Reply_To=reply, Authentication_Results=auth)
            self.assertEqual(mail.parse_eml(msg.as_bytes()).disposition, "review")
        self.assertEqual(mail.parse_message("notice@formsubmit.co", SUBJECT, FORM).disposition, "review")

    def test_legacy(self):
        msg = eml("Name: A\nEmail: a@example.test\nMessage: quote", subject="",
                  Message_ID="<old@example.test>")
        item = mail.parse_eml(msg.as_bytes())
        self.assertEqual((item.channel, item.disposition), ("website", "review"))
        self.assertTrue(item.external_id.startswith("legacy-"))
        self.assertEqual(item.external_id, mail.parse_eml(msg.as_bytes()).external_id)

    def test_direct_and_replies(self):
        for name in ["a", "b"]:
            msg = eml("请报价", f"{name}@example.test", "", Date="Mon, 1 Jan 2024 10:00:00 +0800")
            msg.add_attachment(b"private", maintype="text", subtype="plain", filename="secret.txt")
            item = mail.parse_eml(msg.as_bytes())
            self.assertEqual(item.received_at, "2024-01-01T02:00:00+00:00")
            self.assertEqual((item.message, item.disposition), ("请报价", "accept"))
            self.assertEqual(item.email, name + "@example.test")
            self.assertEqual(item.external_id, mail.parse_eml(msg.as_bytes()).external_id)
        msg = eml("quote", "a@example.test", "Re: quote", References="<a@test> <b@test>",
                  In_Reply_To="<c@test>")
        self.assertEqual(mail.parse_eml(msg.as_bytes()).reply_reference, "<c@test>")
        del msg["In-Reply-To"]
        self.assertEqual(mail.parse_eml(msg.as_bytes()).reply_reference, "<b@test>")
        self.assertEqual(mail.parse_eml(msg.as_bytes()).disposition, "review")

    def test_ignore(self):
        for sender, subject, body in [("a@example.test", "quote", "test"),
                                       ("mailer-daemon@example.test", "failed", "test"),
                                       ("b@example.test", "newsletter", "discount")]:
            self.assertEqual(mail.parse_message(sender, subject, body,
                                                own_address="a@example.test").disposition, "ignore")
        msg = eml("quote", "b@example.test", "", Auto_Submitted="auto-replied")
        self.assertEqual(mail.parse_eml(msg.as_bytes()).disposition, "ignore")


class Fake:
    def __init__(self, *args, **kwargs):
        self.calls = []
        self.raw = eml("quote", "buyer@example.test", "", Message_ID="<one@example.test>").as_bytes()

    def login(self, *args):
        return "OK", []

    def select(self, folder, readonly=False):
        assert readonly
        return "OK", [b"4"]

    def response(self, key):
        return key, [b"9"]

    def uid(self, command, *args):
        self.calls.append((command, args))
        if command == "SEARCH":
            return "OK", [b"1 2 3 4"]
        assert command == "FETCH"
        uid, query = args
        header = f"1 (UID {uid} ".encode()
        if "SIZE" in query:
            size = len(self.raw) if uid != "3" else mail.MAX_BYTES + 1
            return "OK", [header + f"RFC822.SIZE {size})".encode()]
        assert "BODY.PEEK" in query and uid != "3"
        return "OK", [(header, self.raw), b")"]

    def logout(self):
        pass


class Sync(unittest.TestCase):
    def test_failure_hides_password(self):
        env = {"SALES_IMAP_USER": "me@example.test", "SALES_IMAP_HOST": "mx.example.test",
               "SALES_IMAP_PASSWORD": "placeholder"}
        with patch.dict(os.environ, env, clear=True), patch.object(
                mail.imaplib, "IMAP4_SSL", side_effect=OSError("placeholder")):
            with self.assertRaises(mail.MailError) as error:
                mail.fetch_imap()
            self.assertNotIn("placeholder", str(error.exception))

    def test_cursor_and_dedup(self):
        fake = Fake()
        env = {"SALES_IMAP_USER": "me@example.test", "SALES_IMAP_HOST": "mx.example.test",
               "SALES_IMAP_PASSWORD": "placeholder"}
        with patch.dict(os.environ, env, clear=True), patch.object(mail.imaplib, "IMAP4_SSL", return_value=fake):
            self.assertNotIn("placeholder", str(mail.imap_status()))
            result = mail.fetch_imap(1, "9", 2)
            self.assertEqual((result["last_uid"], result["skipped"], result["has_more"]), (3, 1, True))
            result = mail.fetch_imap(2, "8", 4)
            self.assertTrue(result["reset"])
            self.assertEqual((len(result["messages"]), result["skipped"]), (1, 3))
            self.assertEqual(sum(result["skip_reasons"].values()), 3)
            self.assertFalse(mail.fetch_imap(4, "9")["messages"])
            self.assertEqual(mail.fetch_imap(limit=1)["last_uid"], 4)

    def test_no_config(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(mail.imap_status()["configured"])
            with self.assertRaises(mail.MailError):
                mail.fetch_imap()

    def test_distinct_message_content_and_parser_failure(self):
        env = {"SALES_IMAP_USER": "me@example.test", "SALES_IMAP_HOST": "mx.example.test",
               "SALES_IMAP_PASSWORD": "placeholder"}
        raw = [eml(f"Quote {n}", "buyer@example.test", "", Message_ID="<same@test>").as_bytes()
               for n in range(3)]
        with patch.dict(os.environ, env, clear=True), patch.object(mail.imaplib, "IMAP4_SSL", Fake), patch.object(
                mail, "_read", side_effect=[(data, len(data)) for data in raw] + [(None, -1)]):
            original = mail.parse_eml
            with patch.object(mail, "parse_eml", side_effect=[original(raw[0]), IndexError(), original(raw[2])]):
                result = mail.fetch_imap()
        self.assertEqual([item.message for item in result["messages"]], ["Quote 0", "Quote 2"])
        self.assertEqual(result["skip_reasons"], {"邮件解析失败": 1})
        self.assertEqual(result["last_uid"], 3)
        self.assertTrue(result["has_more"] and result["deferred_reason"])
