from typing import Annotated

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from .catalog_models import AuditLog
from .db import get_db
from .models import User
from .security import can, current_user, optional_user

DB = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[User, Depends(current_user)]
OptionalUser = Annotated[User | None, Depends(optional_user)]


def need(user: User | None, perm: str) -> None:
    if not can(user, perm):
        raise HTTPException(403, "Недоступно для вашей роли")


def audit(db: Session, user: User | None, action: str, entity: str, entity_id=None, **payload) -> None:
    db.add(AuditLog(actor_id=user.id if user else None, action=action, entity=entity,
                    entity_id=str(entity_id) if entity_id is not None else None, payload=payload))
