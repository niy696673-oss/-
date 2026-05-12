"""资产 CRUD 操作。"""
import secrets
from datetime import datetime
from typing import Optional, Tuple

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from . import asset_code as code_util
from . import models, schemas


def _new_public_token() -> str:
    return secrets.token_urlsafe(16)


def list_assets(
    db: Session,
    page: int = 1,
    page_size: int = 10,
    keyword: Optional[str] = None,
    status: Optional[str] = None,
    category: Optional[str] = None,
    asset_class: Optional[str] = None,
    org_code: Optional[str] = None,
    access_level: Optional[str] = None,
    current_user: Optional[models.User] = None,
) -> Tuple[int, list[models.Asset]]:
    stmt = select(models.Asset)
    stmt = apply_archive_permission(stmt, current_user)
    if keyword:
        like = f"%{keyword}%"
        stmt = stmt.where(
            or_(
                models.Asset.asset_code.like(like),
                models.Asset.brand.like(like),
                models.Asset.model.like(like),
                models.Asset.serial_number.like(like),
                models.Asset.owner.like(like),
                models.Asset.supplier.like(like),
                models.Asset.department.like(like),
            )
        )
    if status:
        stmt = stmt.where(models.Asset.status == status)
    if category:
        stmt = stmt.where(models.Asset.category == category)
    if asset_class:
        stmt = stmt.where(models.Asset.asset_class == asset_class.upper())
    if org_code:
        stmt = stmt.where(models.Asset.org_code == org_code.upper())
    if access_level:
        stmt = stmt.where(models.Asset.access_level == access_level)

    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    stmt = (
        stmt.order_by(models.Asset.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = db.execute(stmt).scalars().all()
    return total, list(items)


def user_role(user: Optional[models.User]) -> str:
    if not user:
        return "user"
    role = (getattr(user, "role", None) or "").strip().lower()
    if role:
        return role
    username = (user.username or "").lower()
    if username in {"dail", "admin", "xingzheng"}:
        return "admin"
    if "finance" in username or "caiwu" in username:
        return "finance"
    if username in {"hr", "renshi"} or "hr" in username:
        return "hr"
    if "contract" in username or "hetong" in username:
        return "contract"
    return "user"


def allowed_access_levels(user: Optional[models.User]) -> set[str]:
    role = user_role(user)
    if role == "admin":
        return {"general", "contract", "finance", "hr", "confidential"}
    if role == "finance":
        return {"general", "contract", "finance"}
    if role == "hr":
        return {"general", "contract", "hr"}
    if role == "contract":
        return {"general", "contract"}
    return {"general"}


def apply_archive_permission(stmt, user: Optional[models.User]):
    levels = allowed_access_levels(user)
    return stmt.where(
        or_(
            models.Asset.access_level.is_(None),
            models.Asset.access_level.in_(levels),
        )
    )


def can_access_asset(user: Optional[models.User], asset: models.Asset) -> bool:
    level = (asset.access_level or "general").lower()
    return level in allowed_access_levels(user)


def ledger_assets(
    db: Session,
    *,
    scope: str,
    year: int,
    month: Optional[int] = None,
    current_user: Optional[models.User] = None,
) -> list[models.Asset]:
    date_col = func.coalesce(models.Asset.purchase_date, models.Asset.created_at)
    stmt = select(models.Asset)
    stmt = apply_archive_permission(stmt, current_user)
    stmt = stmt.where(func.year(date_col) == year)
    if scope == "month":
        if month is None:
            raise HTTPException(status_code=400, detail="月度台账必须指定 month")
        stmt = stmt.where(func.month(date_col) == month)
    stmt = stmt.order_by(
        models.Asset.org_code.asc(),
        models.Asset.asset_class.asc(),
        models.Asset.asset_code.asc(),
    )
    return list(db.execute(stmt).scalars().all())


def get_asset(db: Session, asset_id: int) -> Optional[models.Asset]:
    return db.get(models.Asset, asset_id)


def get_asset_by_code(db: Session, asset_code: str) -> Optional[models.Asset]:
    return db.execute(
        select(models.Asset).where(models.Asset.asset_code == asset_code)
    ).scalar_one_or_none()


def get_asset_by_public_token(
    db: Session, token: str
) -> Optional[models.Asset]:
    if not token:
        return None
    return db.execute(
        select(models.Asset).where(models.Asset.public_token == token)
    ).scalar_one_or_none()


def ensure_public_token(db: Session, asset: models.Asset) -> models.Asset:
    """如果资产没有 public_token 就生成一个并保存。"""
    if asset.public_token:
        return asset
    asset.public_token = _new_public_token()
    db.commit()
    db.refresh(asset)
    return asset


def regenerate_public_token(db: Session, asset: models.Asset) -> models.Asset:
    """强制刷新 public_token，使旧二维码失效。"""
    asset.public_token = _new_public_token()
    db.commit()
    db.refresh(asset)
    return asset


def create_asset(db: Session, payload: schemas.AssetCreate) -> models.Asset:
    data = payload.model_dump()

    org_code = (data.get("org_code") or "DGCD").upper().strip()
    try:
        org_code = code_util.normalize_org(org_code)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    data["org_code"] = org_code

    asset_class = (data.get("asset_class") or "").upper().strip()
    try:
        asset_class = code_util.normalize_class(asset_class)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    data["asset_class"] = asset_class
    data["access_level"] = (data.get("access_level") or _default_access_level(asset_class)).strip()

    code = (data.get("asset_code") or "").strip().upper()
    if not code:
        period = (
            data["purchase_date"].strftime("%Y%m")
            if data.get("purchase_date")
            else datetime.now().strftime("%Y%m")
        )
        code = code_util.generate_next_code(
            db, org_code, asset_class, period
        )
    else:
        if not code_util.is_valid_code(code):
            raise HTTPException(
                status_code=400,
                detail="档案编号格式不正确，请使用「自动生成」或参照 DGCD-CON-202605-001 格式填写",
            )
        parsed = code_util.parse_code(code)
        if parsed and parsed["org"] != org_code:
            raise HTTPException(
                status_code=400,
                detail=f"档案编号中的公司({parsed['org']})与所选公司({org_code})不一致",
            )
        if parsed and parsed["asset_class"] != asset_class:
            raise HTTPException(
                status_code=400,
                detail=f"档案编号中的分类({parsed['asset_class']})与所选分类({asset_class})不一致",
            )
    data["asset_code"] = code
    data["public_token"] = _new_public_token()

    asset = models.Asset(**data)
    db.add(asset)
    db.commit()
    db.refresh(asset)
    return asset


def _default_access_level(asset_class: str) -> str:
    return {
        "FIN": "finance",
        "HR": "hr",
        "CON": "contract",
    }.get(asset_class, "general")


def update_asset(
    db: Session, asset: models.Asset, payload: schemas.AssetUpdate
) -> models.Asset:
    data = payload.model_dump(exclude_unset=True)
    if "org_code" in data and data["org_code"]:
        try:
            data["org_code"] = code_util.normalize_org(data["org_code"])
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
    if "asset_class" in data and data["asset_class"]:
        try:
            data["asset_class"] = code_util.normalize_class(data["asset_class"])
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
    if "access_level" in data and not data["access_level"]:
        data["access_level"] = None
    for key, value in data.items():
        setattr(asset, key, value)
    db.commit()
    db.refresh(asset)
    return asset


def delete_asset(db: Session, asset: models.Asset) -> None:
    db.delete(asset)
    db.commit()


def list_asset_files(db: Session, asset_id: int) -> list[models.AssetFile]:
    stmt = (
        select(models.AssetFile)
        .where(models.AssetFile.asset_id == asset_id)
        .order_by(models.AssetFile.id.desc())
    )
    return list(db.execute(stmt).scalars().all())


def get_asset_file(db: Session, file_id: int) -> Optional[models.AssetFile]:
    return db.get(models.AssetFile, file_id)


def create_asset_file(
    db: Session,
    *,
    asset_id: int,
    filename: str,
    object_key: str,
    file_url: str,
    content_type: Optional[str],
    size: int,
    uploader: Optional[str],
) -> models.AssetFile:
    record = models.AssetFile(
        asset_id=asset_id,
        filename=filename,
        object_key=object_key,
        file_url=file_url,
        content_type=content_type,
        size=size,
        uploader=uploader,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def delete_asset_file(db: Session, record: models.AssetFile) -> None:
    db.delete(record)
    db.commit()
