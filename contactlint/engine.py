"""ContactLint engine: audit a contacts CSV/TSV/vCard file. Stdlib only, read-only.

It never merges or deletes contacts on its own: it reports duplicate groups,
bad numbers and missing fields, and (only on explicit request) writes a
reviewable merge plan / a cleaned copy. Reports mask phone numbers by
default so a report can be shared without leaking the address book.
"""
from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

MOBILE_RE = re.compile(r"^1[3-9]\d{9}$")
LANDLINE_RE = re.compile(r"^0\d{2,3}\d{7,8}$")          # 区号+座机, 已去分隔符
SERVICE_RE = re.compile(r"^(400|800)\d{7}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
DEFAULT_NAMES = {"新建联系人", "未命名", "未知", "无名", "联系人", "new contact", "unnamed", "unknown", "no name"}

HEADER_ALIASES = {
    "name": ("姓名", "名字", "联系人", "name", "full name", "fullname", "fn", "display name"),
    "phone": ("手机", "手机号", "移动电话", "电话", "联系电话", "phone", "mobile", "tel", "telephone", "cell"),
    "email": ("邮箱", "电子邮箱", "邮件", "email", "e-mail", "mail"),
    "org": ("公司", "单位", "企业", "组织", "org", "company", "organization", "organisation"),
    "title": ("职位", "职务", "岗位", "title", "job title", "position", "role"),
}


@dataclass
class Contact:
    row: int                      # 1-based source row / card index
    name: str = ""
    phones: list[str] = field(default_factory=list)   # raw, as written
    emails: list[str] = field(default_factory=list)
    org: str = ""
    title: str = ""

    @property
    def norm_phones(self) -> list[str]:
        return [normalize_phone(p) for p in self.phones if p.strip()]

    @property
    def norm_emails(self) -> list[str]:
        return [e.strip().lower() for e in self.emails if e.strip()]


@dataclass
class Issue:
    level: str        # error | warning | info
    code: str
    rows: list[int]
    message: str


@dataclass
class Report:
    source: str
    contacts: list[Contact]
    issues: list[Issue]

    @property
    def score(self) -> int:
        if not self.contacts:
            return 100
        penalty = sum({"error": 6, "warning": 3, "info": 1}[i.level] for i in self.issues)
        # scale so a few issues in a huge book don't zero the score
        per = penalty * 10 / max(len(self.contacts), 10)
        return max(0, round(100 - per))

    def counts(self) -> dict[str, int]:
        c = {"error": 0, "warning": 0, "info": 0}
        for i in self.issues:
            c[i.level] += 1
        return c


def _fullwidth_to_half(s: str) -> str:
    return "".join(chr(ord(ch) - 0xFEE0) if "！" <= ch <= "～" else (" " if ch == "　" else ch) for ch in s)


def normalize_phone(raw: str) -> str:
    """Strip separators / country code so +86 138-0000-0000 == 13800000000."""
    s = _fullwidth_to_half(raw.strip())
    s = re.sub(r"[\s\-()（）.]", "", s)
    if s.startswith("+86"):
        s = s[3:]
    elif s.startswith("0086"):
        s = s[4:]
    elif s.startswith("86") and len(s) == 13 and MOBILE_RE.match(s[2:]):
        s = s[2:]
    return s


def phone_kind(norm: str) -> str:
    if MOBILE_RE.match(norm):
        return "mobile"
    if LANDLINE_RE.match(norm):
        return "landline"
    if SERVICE_RE.match(norm):
        return "service"
    return "invalid"


def mask_phone(norm: str) -> str:
    if len(norm) >= 11:
        return norm[:3] + "****" + norm[-4:]
    if len(norm) >= 7:
        return norm[:2] + "****" + norm[-2:]
    return "****"


def mask_email(email: str) -> str:
    if "@" not in email:
        return "****"
    local, domain = email.split("@", 1)
    return (local[:1] + "***@" + domain) if local else "***@" + domain


# ---------------------------------------------------------------- parsing

def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def parse_csv_text(text: str) -> list[Contact]:
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = "\t" if "\t" in sample.splitlines()[0] else ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    rows = [r for r in rows if len(r) > 1 or any(c.strip() for c in r)]
    if not rows:
        return []
    header = [_fullwidth_to_half(c).strip().lower() for c in rows[0]]
    col: dict[str, int] = {}
    for field_name, aliases in HEADER_ALIASES.items():
        for idx, h in enumerate(header):
            if h in aliases or any(h.startswith(a) for a in aliases if len(a) >= 2):
                col.setdefault(field_name, idx)
                break
    has_header = bool(col)
    if not has_header:      # positional fallback: 姓名,电话,邮箱,公司,职位
        col = {"name": 0, "phone": 1, "email": 2, "org": 3, "title": 4}
    contacts = []
    body = rows[1:] if has_header else rows
    start = 2 if has_header else 1
    for i, r in enumerate(body):
        def get(k: str) -> str:
            idx = col.get(k)
            return r[idx].strip() if idx is not None and idx < len(r) else ""
        phones = [p for p in re.split(r"[;；/、]", get("phone")) if p.strip()]
        emails = [e for e in re.split(r"[;；/、]", get("email")) if e.strip()]
        contacts.append(Contact(row=start + i, name=get("name"), phones=phones,
                                emails=emails, org=get("org"), title=get("title")))
    return contacts


def parse_vcf_text(text: str) -> list[Contact]:
    # unfold continuation lines
    lines: list[str] = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        elif raw.strip():
            lines.append(raw.strip())
    contacts: list[Contact] = []
    cur: Contact | None = None
    for line in lines:
        key, _, value = line.partition(":")
        key = key.split(";")[0].upper()
        value = value.strip()
        if key == "BEGIN" and value.upper() == "VCARD":
            cur = Contact(row=len(contacts) + 1)
        elif key == "END" and value.upper() == "VCARD" and cur is not None:
            contacts.append(cur)
            cur = None
        elif cur is not None:
            if key == "FN":
                cur.name = value
            elif key == "N" and not cur.name:
                cur.name = value.replace(";", "").strip()
            elif key == "TEL":
                cur.phones.append(value)
            elif key == "EMAIL":
                cur.emails.append(value)
            elif key == "ORG":
                cur.org = value.split(";")[0]
            elif key == "TITLE":
                cur.title = value
    return contacts


def load_contacts(path: str | Path) -> list[Contact]:
    p = Path(path)
    text = _decode(p.read_bytes())
    if p.suffix.lower() in (".vcf", ".vcard") or "BEGIN:VCARD" in text[:2000].upper():
        return parse_vcf_text(text)
    return parse_csv_text(text)


# ---------------------------------------------------------------- checks

def audit(contacts: list[Contact], source: str = "", require_org: bool = False,
          show_full: bool = False) -> Report:
    issues: list[Issue] = []
    show_p = (lambda n: n) if show_full else mask_phone
    show_e = (lambda e: e) if show_full else mask_email

    by_phone: dict[str, list[Contact]] = defaultdict(list)
    by_email: dict[str, list[Contact]] = defaultdict(list)
    by_name: dict[str, list[Contact]] = defaultdict(list)
    seen_exact: dict[tuple, Contact] = {}

    for c in contacts:
        name = c.name.strip()
        if not name and not c.norm_phones and not c.norm_emails:
            issues.append(Issue("error", "empty", [c.row], f"第{c.row}行是空联系人（无姓名无电话无邮箱）"))
            continue
        if not name:
            issues.append(Issue("warning", "no-name", [c.row], f"第{c.row}行没有姓名"))
        elif name.lower() in DEFAULT_NAMES:
            issues.append(Issue("warning", "default-name", [c.row], f"第{c.row}行姓名是默认名「{name}」"))
        elif name.isdigit():
            issues.append(Issue("warning", "numeric-name", [c.row], f"第{c.row}行姓名是纯数字「{name}」，疑似把号码填进了姓名列"))
        if not c.norm_phones and not c.norm_emails:
            issues.append(Issue("warning", "unreachable", [c.row], f"第{c.row}行「{name}」既无电话也无邮箱，联系不上"))
        for raw, norm in zip(c.phones, c.norm_phones):
            kind = phone_kind(norm)
            if kind == "invalid":
                issues.append(Issue("error", "bad-phone", [c.row],
                                    f"第{c.row}行「{name}」电话格式异常：{show_p(norm) if norm.isdigit() else raw}（规范化后 {len(norm)} 位）"))
            elif kind == "landline":
                issues.append(Issue("info", "landline", [c.row], f"第{c.row}行「{name}」是座机 {show_p(norm)}"))
            by_phone[norm].append(c)
        for e in c.norm_emails:
            if not EMAIL_RE.match(e):
                issues.append(Issue("error", "bad-email", [c.row], f"第{c.row}行「{name}」邮箱格式异常：{show_e(e)}"))
            by_email[e].append(c)
        if require_org and name and not c.org.strip():
            issues.append(Issue("info", "no-org", [c.row], f"第{c.row}行「{name}」缺公司/单位"))
        if name:
            by_name[name].append(c)
        exact = (name, tuple(sorted(c.norm_phones)), tuple(sorted(c.norm_emails)))
        if exact in seen_exact and (name or c.norm_phones):
            issues.append(Issue("warning", "exact-duplicate", [seen_exact[exact].row, c.row],
                                f"第{seen_exact[exact].row}行与第{c.row}行「{name}」完全重复"))
        else:
            seen_exact.setdefault(exact, c)

    for norm, group in by_phone.items():
        names = {c.name.strip() for c in group if c.name.strip()}
        rows = sorted({c.row for c in group})
        if len(rows) > 1 and len(names) > 1:
            issues.append(Issue("warning", "same-phone-diff-name", rows,
                                f"同一号码 {show_p(norm)} 挂了多个姓名：{'、'.join(sorted(names))}（第{'、'.join(map(str, rows))}行），疑似同人多名或号码转手"))
        elif len(rows) > 1 and len(names) == 1:
            issues.append(Issue("warning", "same-person-duplicate", rows,
                                f"「{next(iter(names))}」同一号码 {show_p(norm)} 出现 {len(rows)} 次（第{'、'.join(map(str, rows))}行），可合并"))
    for email, group in by_email.items():
        names = {c.name.strip() for c in group if c.name.strip()}
        rows = sorted({c.row for c in group})
        if len(rows) > 1 and len(names) > 1:
            issues.append(Issue("warning", "same-email-diff-name", rows,
                                f"同一邮箱 {show_e(email)} 挂了多个姓名：{'、'.join(sorted(names))}（第{'、'.join(map(str, rows))}行）"))
    for name, group in by_name.items():
        phones = {p for c in group for p in c.norm_phones}
        rows = sorted({c.row for c in group})
        if len(rows) > 1 and len(phones) > 1:
            issues.append(Issue("info", "same-name-multi-phone", rows,
                                f"「{name}」有 {len(phones)} 个不同号码（第{'、'.join(map(str, rows))}行），确认是同人多号还是同名不同人"))

    order = {"error": 0, "warning": 1, "info": 2}
    issues.sort(key=lambda i: (order[i.level], i.rows[0] if i.rows else 0, i.code))
    return Report(source=source, contacts=contacts, issues=issues)


def merge_plan_rows(report: Report) -> list[dict]:
    """Reviewable plan: one row per duplicate group. Never auto-applied."""
    rows = []
    for i in report.issues:
        if i.code in ("exact-duplicate", "same-person-duplicate",
                      "same-phone-diff-name", "same-email-diff-name", "same-name-multi-phone"):
            rows.append({"类型": i.code, "涉及行": "/".join(map(str, i.rows)),
                         "说明": i.message, "人工决定(保留/合并/删除)": ""})
    return rows


def cleaned_rows(contacts: list[Contact]) -> list[dict]:
    """Normalized copy: phones canonicalized, exact duplicates dropped.
    Same-phone-different-name rows are kept — that call is the owner's."""
    out, seen = [], set()
    for c in contacts:
        phones = sorted({normalize_phone(p) for p in c.phones if p.strip()})
        emails = sorted({e.strip().lower() for e in c.emails if e.strip()})
        key = (c.name.strip(), tuple(phones), tuple(emails))
        if key in seen or (not c.name.strip() and not phones and not emails):
            continue
        seen.add(key)
        out.append({"姓名": c.name.strip(), "电话": ";".join(phones),
                    "邮箱": ";".join(emails), "公司": c.org.strip(), "职位": c.title.strip()})
    return out
