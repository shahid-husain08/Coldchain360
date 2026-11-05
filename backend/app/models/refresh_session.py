import uuid
from datetime import datetime, timezone
from typing import Optional, TYPE_CHECKING
from sqlalchemy import String, DateTime, ForeignKey, ForeignKeyConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base

if TYPE_CHECKING:
    from app.models.organization import Organization, User


class RefreshSession(Base):
    """
    Opaque refresh token session record.
    Stores ONLY SHA-256 hash of tokens for security.
    Implements token family tracking for rotation and reuse detection.
    """
    __tablename__ = "refresh_sessions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        nullable=False,
        index=True
    )

    # SHA-256 hash of the opaque token string
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)

    # Family ID groups tokens across rotation events for reuse detection
    family_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True, default=uuid.uuid4)

    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    replaced_by_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="refresh_sessions")
    organization: Mapped["Organization"] = relationship("Organization", overlaps="refresh_sessions,user")

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "user_id"],
            ["users.organization_id", "users.id"],
            ondelete="CASCADE",
            name="fk_refresh_sessions_org_user"
        ),
    )

    @property
    def is_active(self) -> bool:
        """A session is active if not revoked and not expired."""
        now = datetime.now(timezone.utc)
        exp = self.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        return self.revoked_at is None and exp > now

    def revoke(self) -> None:
        """Mark this refresh session as revoked."""
        if self.revoked_at is None:
            self.revoked_at = datetime.now(timezone.utc)

    def __repr__(self) -> str:
        status = "revoked" if self.revoked_at else "active"
        return f"<RefreshSession id={self.id} user={self.user_id} family={self.family_id} status={status}>"
