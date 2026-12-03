"""检查证据台账和报告的引用。

[INPUT]: 读取 UTF-8 CSV 台账和 Markdown 报告，使用 Python 标准库。
[OUTPUT]: 检查证据出处字段、引用格式与编号，以退出码表示是否通过。
[POS]: 在报告交付前检查文件之间的引用关系。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit


HEADER = (
    "evidence_id", "subject", "metric", "value", "unit", "basis",
    "source_url", "source_origin", "source_locator", "source_date",
    "retrieved_date", "timeliness", "grade", "status",
)
REQUIRED_FIELDS = (
    "evidence_id", "subject", "metric", "basis", "retrieved_date",
    "timeliness", "status",
)
SOURCE_FIELDS = ("source_url", "source_origin", "source_locator", "source_date")
MISSING_STATUSES = {"not_found", "access_blocked"}
STATUSES = {"usable", "lead", "conflict", "not_disclosed"} | MISSING_STATUSES
EVIDENCE_GRADES = {"primary", "secondary"}
GRADES = EVIDENCE_GRADES | {"lead"}
ID_PATTERN = r"E[0-9]{3,}"
REFERENCE_PATTERN = re.compile(r"\[\[([^\[\]\r\n]*)(\]\])?")


def is_iso_date(value: str) -> bool:
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def is_source_reference(value: str) -> bool:
    kind, _, target = value.partition(":")
    if kind in {"local", "input"}:
        return bool(target.strip())
    if any(character.isspace() for character in value):
        return False
    try:
        parsed = urlsplit(value)
        return parsed.scheme in {"http", "https"} and bool(parsed.hostname)
    except ValueError:
        return False


def row_errors(row: dict[str, str]) -> list[str]:
    errors = []
    status = row["status"]
    required = REQUIRED_FIELDS
    allowed_grades = GRADES
    if status in {"usable", "conflict"}:
        required += ("value", "unit") + SOURCE_FIELDS
        allowed_grades = EVIDENCE_GRADES
    elif status == "not_disclosed":
        required += SOURCE_FIELDS
        allowed_grades = {"primary"}

    missing = [field for field in required if not row[field]]
    if missing:
        errors.append(f"缺少字段 {'、'.join(missing)}")
    if status and status not in STATUSES:
        errors.append(f"status 无效：{status}")

    grade = row["grade"]
    if grade not in allowed_grades and (grade or status not in MISSING_STATUSES):
        errors.append("grade 与 status 不匹配")

    if row["retrieved_date"] and not is_iso_date(row["retrieved_date"]):
        errors.append("retrieved_date 需为有效日期 YYYY-MM-DD")
    source_date = row["source_date"]
    if source_date and source_date != "unknown" and not is_iso_date(source_date):
        errors.append("source_date 需为有效日期 YYYY-MM-DD 或 unknown")
    source_reference = row["source_url"]
    if "source_url" in required and source_reference and not is_source_reference(source_reference):
        errors.append("source_url 需为 HTTP(S) 网址、local:文件路径或 input:输入材料标识")
    return errors


def check(ledger_path: Path, report_path: Path) -> list[str]:
    errors = []
    evidence_ids = set()
    row_count = 0
    has_usable_row = False
    with ledger_path.open(encoding="utf-8-sig", newline="") as ledger:
        reader = csv.reader(ledger, strict=True)
        if tuple(next(reader, [])) != HEADER:
            return ["台账表头与模板不一致。"]
        for fields in reader:
            row_count += 1
            location = f"台账第 {reader.line_num} 行"
            if len(fields) != len(HEADER):
                errors.append(f"{location}应有 {len(HEADER)} 列，实有 {len(fields)} 列。")
                continue
            row = dict(zip(HEADER, (field.strip() for field in fields)))
            evidence_id = row["evidence_id"]
            if evidence_id and not re.fullmatch(ID_PATTERN, evidence_id):
                errors.append(f"{location}证据编号无效：{evidence_id}")
            elif evidence_id in evidence_ids:
                errors.append(f"{location}证据编号重复：{evidence_id}")
            elif evidence_id:
                evidence_ids.add(evidence_id)
            errors.extend(f"{location}：{issue}" for issue in row_errors(row))
            has_usable_row |= row["status"] == "usable"

    if row_count == 0:
        errors.append("台账至少需要一条证据行。")

    report = report_path.read_text(encoding="utf-8-sig")
    references = set()
    for citation in REFERENCE_PATTERN.finditer(report):
        reference, closing = citation.groups()
        if closing and re.fullmatch(ID_PATTERN, reference):
            references.add(reference)
        else:
            errors.append(f"报告证据引用格式无效：{citation.group(0)}。")
    for reference in sorted(references - evidence_ids):
        errors.append(f"报告引用了台账中不存在的证据编号 {reference}。")
    if has_usable_row and not references:
        errors.append("台账有可用证据，报告至少需要一处证据引用。")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="检查证据台账和报告引用。")
    parser.add_argument("ledger", type=Path, help="证据台账 CSV 文件")
    parser.add_argument("report", type=Path, help="研究报告 Markdown 文件")
    args = parser.parse_args()
    try:
        errors = check(args.ledger, args.report)
    except (OSError, UnicodeError, csv.Error) as exc:
        errors = [f"无法读取台账或报告：{exc}"]

    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1
    print("台账结构与报告引用检查通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
