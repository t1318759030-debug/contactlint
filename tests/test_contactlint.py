import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from contactlint.cli import main, render_json, render_md, render_text
from contactlint.engine import (audit, cleaned_rows, mask_phone, merge_plan_rows,
                                normalize_phone, parse_csv_text, parse_vcf_text, phone_kind)

DEMO = """姓名,手机,邮箱,公司,职位
张三,+86 138-0000-0001,zhangsan@example.com,客户甲公司,采购
张三丰,13800000001,,客户甲公司,
李四,13900000002,lisi@example.com,客户乙公司,经理
李四,13700000003,,客户乙公司,经理
王五,12345,wangwu@bad,,
新建联系人,13600000004,,,
赵六,,,客户丙公司,
"""


def codes(rep):
    return [i.code for i in rep.issues]


def test_normalize_phone_variants():
    assert normalize_phone("+86 138-0000-0001") == "13800000001"
    assert normalize_phone("008613800000001") == "13800000001"
    assert normalize_phone("86 13800000001") == "13800000001"
    assert normalize_phone("（010）8888-8888") == "01088888888"
    assert normalize_phone("１３８０００００００１") == "13800000001"


def test_phone_kind():
    assert phone_kind("13800000001") == "mobile"
    assert phone_kind("01088888888") == "landline"
    assert phone_kind("4001234567") == "service"
    assert phone_kind("12345") == "invalid"
    assert phone_kind("23800000001") == "invalid"


def test_mask_phone():
    assert mask_phone("13800000001") == "138****0001"
    assert "0000" not in mask_phone("13800000001").replace("****", "")


def test_demo_issues():
    rep = audit(parse_csv_text(DEMO), source="demo.csv")
    c = codes(rep)
    assert "same-phone-diff-name" in c
    assert "same-name-multi-phone" in c
    assert "bad-phone" in c
    assert "bad-email" in c
    assert "default-name" in c
    assert "unreachable" in c
    assert rep.score < 100


def test_report_masks_by_default():
    rep = audit(parse_csv_text(DEMO))
    assert "13800000001" not in render_text(rep)
    assert "138****0001" in render_text(rep)
    full = audit(parse_csv_text(DEMO), show_full=True)
    assert "13800000001" in render_text(full)


def test_clean_scores_100():
    rep = audit(parse_csv_text("姓名,手机,邮箱\n张三,13800000001,a@example.com\n"))
    assert rep.issues == [] and rep.score == 100


def test_exact_duplicate_and_same_person():
    text = "姓名,手机\n张三,13800000001\n张三,+86 138-0000-0001\n"
    rep = audit(parse_csv_text(text))
    assert "exact-duplicate" in codes(rep)
    assert "same-person-duplicate" in codes(rep)


def test_same_email_diff_name():
    text = "姓名,手机,邮箱\n张三,13800000001,a@example.com\n李四,13900000002,A@example.com\n"
    assert "same-email-diff-name" in codes(audit(parse_csv_text(text)))


def test_empty_and_numeric_name():
    text = "姓名,手机,邮箱\n,,\n13800000001,13900000002,\n"
    c = codes(audit(parse_csv_text(text)))
    assert "empty" in c and "numeric-name" in c


def test_require_org():
    text = "姓名,手机,公司\n张三,13800000001,\n"
    assert "no-org" not in codes(audit(parse_csv_text(text)))
    assert "no-org" in codes(audit(parse_csv_text(text), require_org=True))


def test_english_headers_and_tsv():
    text = "name\tphone\temail\tcompany\nAlice\t13800000001\ta@example.com\tAcme\n"
    contacts = parse_csv_text(text)
    assert contacts[0].name == "Alice" and contacts[0].org == "Acme"


def test_no_header_positional():
    contacts = parse_csv_text("张三,13800000001,a@example.com\n")
    assert contacts[0].name == "张三" and contacts[0].phones == ["13800000001"]


def test_multi_phone_cell():
    contacts = parse_csv_text("姓名,手机\n张三,13800000001;13900000002\n")
    assert len(contacts[0].phones) == 2


def test_vcf_parse():
    text = ("BEGIN:VCARD\nVERSION:3.0\nFN:张三\nTEL;TYPE=CELL:+86 138-0000-0001\n"
            "EMAIL:a@example.com\nORG:客户甲公司\nTITLE:采购\nEND:VCARD\n"
            "BEGIN:VCARD\nFN:张三丰\nTEL:13800000001\nEND:VCARD\n")
    contacts = parse_vcf_text(text)
    assert len(contacts) == 2 and contacts[0].org == "客户甲公司"
    assert "same-phone-diff-name" in codes(audit(contacts))


def test_merge_plan_and_cleaned():
    rep = audit(parse_csv_text(DEMO))
    plan = merge_plan_rows(rep)
    assert plan and all("人工决定(保留/合并/删除)" in r for r in plan)
    rows = cleaned_rows(parse_csv_text("姓名,手机\n张三,+86 138-0000-0001\n张三,13800000001\n李四,13900000002\n"))
    assert len(rows) == 2 and rows[0]["电话"] == "13800000001"


def test_cleaned_keeps_same_phone_diff_name():
    rows = cleaned_rows(parse_csv_text("姓名,手机\n张三,13800000001\n张三丰,13800000001\n"))
    assert len(rows) == 2  # 不替主人决定谁对


def test_render_md_json():
    rep = audit(parse_csv_text(DEMO), source="demo.csv")
    assert "健康分" in render_md(rep)
    data = json.loads(render_json(rep))
    assert data["contacts"] == 7 and data["score"] == rep.score


def test_cli_exit_codes_and_outputs(tmp_path):
    demo = tmp_path / "demo.csv"; demo.write_text(DEMO, encoding="utf-8")
    clean = tmp_path / "clean.csv"; clean.write_text("姓名,手机\n张三,13800000001\n", encoding="utf-8")
    plan = tmp_path / "plan.csv"; cleaned = tmp_path / "cleaned.csv"
    assert main([str(demo), "--plan", str(plan), "--cleaned", str(cleaned)]) == 1
    assert main([str(clean)]) == 0
    assert main([str(tmp_path / "missing.csv")]) == 2
    assert main([str(demo), "--cleaned", str(demo)]) == 2  # 拒绝覆盖原文件
    with open(plan, encoding="utf-8-sig") as f:
        assert list(csv.DictReader(f))
    with open(cleaned, encoding="utf-8-sig") as f:
        assert len(list(csv.DictReader(f))) == 7
