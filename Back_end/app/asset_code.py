"""档案编号生成。

格式：ORG-CLASS-YYYYMM-SEQ
示例：DGCD-CON-202605-001
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models


ASSET_CLASSES: list[dict[str, str]] = [
    {"code": "ADM", "name": "行政类"},
    {"code": "CON", "name": "合同类"},
    {"code": "FIN", "name": "财务类"},
    {"code": "HR", "name": "人事类"},
]
ASSET_CLASS_CODES = {c["code"] for c in ASSET_CLASSES}

ORG_UNITS: list[dict[str, str]] = [
    {"code": "DGCD", "name": "成都"},
    {"code": "DGHN", "name": "海南"},
]
ORG_CODES = {c["code"] for c in ORG_UNITS}

CODE_PATTERN = re.compile(
    r"^([A-Z0-9]{2,8})-([A-Z0-9]{1,8})-(\d{6})-(\d{3,6})$"
)


def normalize_org(org: str | None) -> str:
    code = (org or "DGCD").strip().upper()
    if code not in ORG_CODES:
        raise ValueError("未知公司编码")
    return code


def normalize_class(asset_class: str | None) -> str:
    code = (asset_class or "").strip().upper()
    if code not in ASSET_CLASS_CODES:
        raise ValueError("未知文件分类")
    return code


def normalize_period(period: int | str | None = None) -> str:
    text = str(period).replace("-", "")[:6] if period else datetime.now().strftime("%Y%m")
    if not re.fullmatch(r"\d{6}", text):
        raise ValueError("年月格式应为 YYYYMM")
    month = int(text[4:6])
    if month < 1 or month > 12:
        raise ValueError("月份必须在 01-12 之间")
    return text


def build_code(org: str, asset_class: str, period: int | str, seq: int) -> str:
    """根据各段拼出完整档案编号。"""
    return (
        f"{normalize_org(org)}-"
        f"{normalize_class(asset_class)}-"
        f"{normalize_period(period)}-"
        f"{seq:03d}"
    )


def parse_code(code: str) -> Optional[dict]:
    """解析档案编号；不合法返回 None。"""
    if not code:
        return None
    m = CODE_PATTERN.match(code.strip().upper())
    if not m:
        return None
    org, cls, period, seq = m.groups()
    try:
        org = normalize_org(org)
        cls = normalize_class(cls)
        period = normalize_period(period)
    except ValueError:
        return None
    return {
        "org": org,
        "asset_class": cls,
        "period": period,
        "year": int(period[:4]),
        "month": int(period[4:6]),
        "seq": int(seq),
    }


def is_valid_code(code: str) -> bool:
    """格式合法。"""
    return parse_code(code) is not None


def next_sequence(db: Session, org: str, asset_class: str, period: int | str) -> int:
    """查询同公司+分类+年月的当前最大流水号 + 1。"""
    prefix = f"{normalize_org(org)}-{normalize_class(asset_class)}-{normalize_period(period)}-"
    rows = (
        db.execute(
            select(models.Asset.asset_code).where(
                models.Asset.asset_code.like(f"{prefix}%")
            )
        )
        .scalars()
        .all()
    )
    max_seq = 0
    for code in rows:
        parsed = parse_code(code)
        if parsed and parsed["seq"] > max_seq:
            max_seq = parsed["seq"]
    return max_seq + 1


def generate_next_code(
    db: Session,
    org: str,
    asset_class: str,
    period: Optional[int | str] = None,
) -> str:
    """生成下一个可用档案编号。"""
    p = normalize_period(period)
    seq = next_sequence(db, org, asset_class, p)
    return build_code(org, asset_class, p, seq)
