"""Offline MIME parsing and read-only IMAP intake. No persistence or mail logging."""
import hashlib
import imaplib
import os
import re
import ssl
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime
from html.parser import HTMLParser

MAX_BYTES = 2 * 1024 * 1024
MAX_BATCH = 12 * 1024 * 1024


@dataclass
class Incoming:
    channel: str = ""
    external_id: str = ""
    email: str = ""
    name: str = ""
    company: str = ""
    country: str = ""
    subject: str = ""
    message: str = ""
    received_at: str = ""
    models: str = ""
    quantity: str = ""
    phone: str = ""
    message_id: str = ""
    reply_reference: str = ""
    disposition: str = ""
    reason: str = ""
    categories: str = ""
    requires_identity: bool = False


def _utc(value):
    try:
        try:
            timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            timestamp = parsedate_to_datetime(value)
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        return timestamp.astimezone(timezone.utc).isoformat()
    except (ValueError, OverflowError, TypeError, IndexError):
        return ""


def _address(value):
    entries = getaddresses([value])
    if len(entries) != 1:
        return "", ""
    name, address = entries[0]
    if not re.fullmatch(r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+", address):
        return "", ""
    return name, address.lower()


class _HTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self.hidden = True
        if tag in ("br", "p", "div", "tr", "li"):
            self.parts.append("\n")
        if tag in ("td", "th"):
            self.parts.append("\t")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head"):
            self.hidden = False
        if tag in ("p", "div", "tr", "li"):
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.parts.append(data.strip() if self.parts and self.parts[-1] == "\t" else data)


_FIELDS = {
    "name": "name|full name|contact name|姓名|联系人|客户姓名",
    "email": "email|e-mail|email address|邮箱|电子邮箱|邮件地址",
    "company": "company|company name|公司|公司名称|企业名称",
    "country": "country|country / region|国家|国家/地区|地区",
    "phone": "phone|telephone|whatsapp|phone / whatsapp|电话|手机|联系电话",
    "message": "message|inquiry|comments|留言|询盘内容|需求|消息",
    "models": "specific models / requirements|specific models|specificmodels|models|model number|型号|具体型号|产品型号",
    "quantity": "quantity|qty|数量|采购数量",
    "id": "inquiry id|inquiryid|询盘编号|询盘id",
    "categories": "product categories|categories|产品类别|产品分类",
    "other": "customertype|businesstype|targetmarket|customer type|business type|target market|sourceurl|source url|productid|locale|product|uploaded file|specifications|source",
}
def field_key(label: str) -> str:
    return re.sub(r"[\s_/-]+", "", label.casefold().strip().rstrip(":："))


_LABELS = {field_key(label): key for key, aliases in _FIELDS.items() for label in aliases.split("|")}


def website_field(label: str) -> str:
    return _LABELS.get(field_key(label), "")


def is_relay(address: str) -> bool:
    domain = address.strip().casefold().rpartition("@")[2].rstrip(".")
    return domain == "formsubmit.co" or domain.endswith(".formsubmit.co")
_UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
_FORM = re.compile(r"^New .+? Inquiry\s*-\s*(.+?)\s*-\s*(" + _UUID + r")$", re.I)
_MACHINE = re.compile(
    r"delivery (?:status|failure)|undeliverable|returned mail|out of office|auto.?reply|"
    r"automatic reply|newsletter|unsubscribe|退信|自动回复|营销推广", re.I
)
_BUY = re.compile(
    r"\b(?:rfq|quotation|quote|price list|pricing|moq|purchase order|proforma invoice)\b|"
    r"\b(?:what|how much|please|send|provide|request|need|confirm)\b.{0,45}\b(?:prices?|costs?|lead time)\b|"
    r"\b(?:please|could you|can you|want to|would like to|looking to)\b.{0,70}"
    r"\b(?:buy|order|purchase|supply|provide|send|confirm)\b.{0,60}"
    r"\b(?:price|samples?|catalog(?:ue)?|units?|pcs|products?|items?|cost|availability)\b|"
    r"报价|询价|多少钱|采购|起订量|价格表|订购|样品", re.I
)


def _fields(body):
    fields = {}
    current = ""
    for line in body.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = re.split(r"\s*[:：\t]\s*", line, maxsplit=1)
        label = field_key(parts[0])
        if label == "name" and len(parts) == 2 and parts[1].casefold() == "value":
            current = ""
            continue
        key = website_field(label)
        if key:
            current = key
            value = parts[1] if len(parts) == 2 else ""
            if key in fields and key != "other" and fields[key].strip() != value.strip():
                fields["duplicate"] = "1"
            fields[key] = value
        elif current in ("message", "models", "categories") or (current and not fields[current]):
            fields[current] = (fields[current] + "\n" + line).strip()
    return {key: "" if value.casefold() in ("not provided", "未提供") else value
            for key, value in fields.items()}


def parse_message(sender: str, subject: str, body: str, message_id: str = "",
                  received_at: str = "", reply_to: str = "", own_address: str = "") -> Incoming:
    name, address = _address(sender)
    reply_name, reply = _address(reply_to)
    own = _address(own_address)[1]
    subject = subject.strip()
    message_id = message_id.strip()
    digest = hashlib.sha256("\0".join((address, subject, body, received_at, reply_to)).encode()).hexdigest()
    item = Incoming(channel="email", external_id=message_id or digest, email=reply or address,
                    name=reply_name or name, subject=subject, message=body.strip(),
                    received_at=_utc(received_at), message_id=message_id,
                    disposition="review", reason="普通邮件待核实")
    relay = address.endswith("@formsubmit.co")
    machine = re.match(r"(?:mailer-daemon|postmaster|no-?reply|bounce|notifications?)@", address)
    if (own and address == own) or (machine and not relay) or _MACHINE.search(subject):
        item.disposition, item.reason = "ignore", "自动通知或自发邮件"
        return item
    if not relay and re.search(r"unsubscribe|manage (?:your )?subscription|取消订阅|退订", body, re.I):
        item.disposition, item.reason = "ignore", "营销订阅邮件"
        return item
    if re.search(r"<(?:html|body|table|tr|td|div|p|br)\b", body, re.I):
        parser = _HTML()
        parser.feed(body)
        body = "".join(parser.parts)
        # Remove redundant whitespace between HTML tags without losing line breaks.
        body = re.sub(r"\n\s*\n", "\n", body)
        item.message = body.strip()
    match = _FORM.fullmatch(subject)
    fields = _fields(body)
    if match or fields.get("id") or relay:
        item.requires_identity = True
        customer = _address(fields.get("email", ""))[1]
        identifier = fields.get("id", "").lower()
        if relay and customer and customer == own:
            item.disposition, item.reason = "ignore", "来自本邮箱的表单测试"
            return item
        if not relay or not customer or is_relay(customer) or "duplicate" in fields:
            item.reason = "表单来源或客户身份待核实"
            return item
        if (reply_to and reply != customer) or (match and identifier and identifier != match[2].lower()):
            item.reason = "表单编号或回复地址不一致"
            return item
        identifier = identifier or (match[2].lower() if match else "")
        if re.fullmatch(_UUID, identifier):
            item.channel, item.external_id = "website", identifier
        elif not identifier and fields.get("name") and (fields.get("message") or fields.get("models")):
            item.channel = "website"
            item.external_id = "legacy-" + hashlib.sha256(item.external_id.encode()).hexdigest()
        item.email = customer
        item.name = fields.get("name", "")
        item.company = fields.get("company") or (match[1] if match else "")
        item.country = fields.get("country", "")
        item.phone = fields.get("phone", "")
        item.models = fields.get("models", "")
        item.quantity = fields.get("quantity", "")
        item.categories = fields.get("categories", "")
        item.message = fields.get("message", "")
        item.reason = "表单来源待核验" if re.fullmatch(_UUID, identifier) else "表单编号缺失或无效"
        if not any((item.message, item.models, item.quantity)):
            item.reason = "表单需求缺失"
        return item
    if not address or (reply_to and reply != address) or not item.message:
        item.reason = "发件人或正文待核实"
        item.requires_identity = not address or bool(reply_to and reply != address)
    elif re.search(r"\b(?:seo services|guest posts?|backlinks?|digital marketing|email marketing)\b|"
                   r"网站推广|广告投放|搜索引擎优化", subject + "\n" + item.message, re.I):
        item.disposition, item.reason = "ignore", "营销推广邮件"
    elif re.match(r"^(?:re|fw|fwd|回复|转发)\s*[:：]", subject, re.I):
        item.reason = "往来邮件待关联"
    elif _BUY.search(subject + "\n" + item.message):
        item.disposition, item.reason = "accept", "明确商业询价"
    return item


def _body(part):
    if part.get_content_disposition() == "attachment" or part.get_filename():
        return ""
    if part.is_multipart():
        if part.get_content_maintype() != "multipart":
            return ""
        children = list(part.iter_parts())
        if part.get_content_subtype() == "alternative":
            children.sort(key=lambda child: child.get_content_type() != "text/plain")
        for child in children:
            text = _body(child)
            if text.strip():
                return text
        return ""
    if part.get_content_type() not in ("text/plain", "text/html"):
        return ""
    data = part.get_payload(decode=True) or b""
    for encoding in (part.get_content_charset(), "utf-8", "gb18030"):
        if encoding:
            try:
                return data.decode(encoding)
            except (LookupError, UnicodeError):
                continue
    return data.decode("utf-8", errors="replace")


def parse_eml(raw: bytes, own_address: str = "") -> Incoming:
    if len(raw) > MAX_BYTES:
        return Incoming(disposition="ignore", reason="邮件超出大小限制")
    mail = BytesParser(policy=policy.default).parsebytes(raw)
    item = parse_message(str(mail.get("From", "")), str(mail.get("Subject", "")),
                         _body(mail), str(mail.get("Message-ID", "")), str(mail.get("Date", "")),
                         str(mail.get("Reply-To", "")), own_address)
    for header in ("In-Reply-To", "References"):
        ids = re.findall(r"<[^<>\s]+>", str(mail.get(header, "")))
        if ids:
            item.reply_reference = ids[-1]
            break
    if (str(mail.get("Auto-Submitted", "no")).lower() != "no"
            or mail.get("List-Unsubscribe") or mail.get("List-Id")
            or str(mail.get("Precedence", "")).lower() in ("bulk", "junk", "list")
            or mail.get_content_type() == "multipart/report"):
        item.disposition, item.reason = "ignore", "自动通知或群发邮件"
    elif any(len(mail.get_all(key, [])) > 1 for key in ("From", "Reply-To", "Message-ID")):
        item.disposition, item.reason = "review", "邮件头重复"
        item.requires_identity = True
    elif item.reply_reference and item.disposition == "accept":
        item.disposition, item.reason = "review", "往来邮件待关联"
    elif item.channel == "website" and item.reason == "表单来源待核验":
        # The receiving mail server must strip untrusted Authentication-Results.
        auth = str(mail.get("Authentication-Results", ""))
        server, _, results = auth.partition(";")
        host = os.getenv("SALES_IMAP_HOST", "").strip().lower()
        trusted = os.getenv("SALES_IMAP_AUTH_ID", "").strip().lower()
        if not trusted and host in {"imap.gmail.com", "imap.googlemail.com"}:
            trusted = "mx.google.com"
        if (trusted and server.strip().lower() == trusted and len(mail.get_all("Authentication-Results", [])) == 1
                and re.search(r"(?:^|;)\s*dmarc=pass\b[^;]*\bheader\.from=formsubmit\.co(?:\s|;|$)",
                              results, re.I)):
            item.disposition, item.reason = "accept", "已核验表单通知"
            item.requires_identity = False
    return item


class MailError(RuntimeError):
    pass


def imap_status() -> dict:
    missing = [key for key in ("SALES_IMAP_HOST", "SALES_IMAP_USER", "SALES_IMAP_PASSWORD")
               if not os.getenv(key, "").strip()]
    folder = os.getenv("SALES_IMAP_FOLDER", "").strip() or "INBOX"
    try:
        port = int(os.getenv("SALES_IMAP_PORT", "").strip() or "993")
    except ValueError:
        port = 0
    if not 1 <= port <= 65535:
        missing.append("SALES_IMAP_PORT")
    if not re.fullmatch(r"[A-Za-z0-9_./ &+-]{1,120}", folder):
        missing.append("SALES_IMAP_FOLDER")
        folder = ""
    return {"configured": not missing, "missing": missing, "port": port, "folder": folder}


def _uid(client, command, *args):
    status, data = client.uid(command, *args)
    if status != "OK":
        raise MailError("邮箱读取失败")
    return data


def _read(client, uid, budget):
    info = _uid(client, "FETCH", str(uid), "(UID RFC822.SIZE)")
    match = re.search(rb"\bRFC822\.SIZE (\d+)", info[0] or b"")
    if not match:
        raise MailError("邮件大小不可用")
    size = int(match[1])
    if size > MAX_BYTES:
        return None, 0
    if size > budget:
        return None, -1
    data = _uid(client, "FETCH", str(uid), "(UID BODY.PEEK[]<0.%d>)" % size)
    parts = [part for part in data if isinstance(part, tuple)]
    if len(parts) != 1 or len(parts[0][1]) != size:
        raise MailError("邮件内容不完整")
    header, raw = parts[0]
    if not re.search(rb"\bUID " + str(uid).encode() + rb"\b", header):
        raise MailError("邮件编号不一致")
    return raw, size


def fetch_imap(last_uid: int = 0, uidvalidity: str = "", limit: int = 50) -> dict:
    if type(last_uid) is not int or not 0 <= last_uid < 2**32 or type(limit) is not int or not 1 <= limit <= 100:
        raise MailError("邮箱游标或读取数量无效")
    config = imap_status()
    if not config["configured"]:
        raise MailError("邮箱未配置")
    client = None
    try:
        user = os.environ["SALES_IMAP_USER"].strip()
        client = imaplib.IMAP4_SSL(os.environ["SALES_IMAP_HOST"].strip(), config["port"],
                                   ssl_context=ssl.create_default_context(), timeout=15)
        client.login(user, os.environ["SALES_IMAP_PASSWORD"])
        status, _ = client.select('"' + config["folder"] + '"', readonly=True)
        if status != "OK":
            raise MailError("邮箱文件夹不可用")
        validity = client.response("UIDVALIDITY")[1][0].decode("ascii")
        if not validity.isdigit():
            raise MailError("邮箱版本不可用")
        reset = bool(uidvalidity and uidvalidity != validity)
        if reset:
            last_uid = 0
        search = _uid(client, "SEARCH", None, "UID", f"{last_uid + 1}:*")
        # IMAP reverses an out-of-range start:* sequence if the maximum UID is lower.
        uids = sorted({int(value) for value in search[0].split() if int(value) > last_uid})
        if not last_uid:
            uids = uids[-limit:]
        messages, skipped, budget = [], Counter(), MAX_BATCH
        seen = set()
        deferred_reason = ""
        for uid in uids[:limit]:
            raw, size = _read(client, uid, budget)
            if size < 0:
                deferred_reason = "本批容量已满，剩余邮件下次读取"
                break
            budget -= size
            last_uid = uid
            if raw is None:
                skipped["邮件超出大小限制"] += 1
                continue
            digest = hashlib.sha256(raw).digest()
            if digest in seen:
                skipped["本批邮件内容完全相同"] += 1
                continue
            seen.add(digest)
            try:
                item = parse_eml(raw, user)
            except Exception:
                # Malformed headers and MIME parts can raise different parser errors.
                # Never persist an unreadable message or its exception text.
                skipped["邮件解析失败"] += 1
                continue
            if item.disposition == "ignore":
                skipped[item.reason or "已排除"] += 1
                continue
            messages.append(item)
        return {"messages": messages, "last_uid": last_uid, "uidvalidity": validity,
                "skipped": sum(skipped.values()), "skip_reasons": dict(skipped),
                "deferred_reason": deferred_reason, "has_more": bool(uids and last_uid < uids[-1]), "reset": reset}
    except Exception:
        raise MailError("邮箱读取失败，请检查配置和连接") from None
    finally:
        if client is not None:
            try:
                client.logout()
            except Exception:
                pass
