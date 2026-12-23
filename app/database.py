from datetime import UTC, datetime
from pathlib import Path

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, String, Text, inspect
from sqlalchemy.orm import relationship

db = SQLAlchemy()


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(UTC)


class User(db.Model):
    """User model for storing Google OAuth user information"""

    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    google_user_id = Column(String(255), unique=True, nullable=False, index=True)
    email = Column(String(255))
    name = Column(String(255))
    created_at = Column(DateTime, default=utc_now)
    last_login = Column(DateTime, default=utc_now)
    session_version = Column(Integer, nullable=False, server_default="0")

    # Relationship to user spreadsheets
    spreadsheets = relationship(
        "UserSpreadsheet", back_populates="user", cascade="all, delete-orphan"
    )
    verb_interactions = relationship(
        "UserVerbInteraction", back_populates="user", cascade="all, delete-orphan"
    )
    google_sheets_connection = relationship(
        "GoogleSheetsConnection", cascade="all, delete-orphan", uselist=False
    )

    def __repr__(self):
        return f"<User {self.email}>"

    def get_active_spreadsheet(self):
        """Get the user's currently active spreadsheet"""
        return UserSpreadsheet.query.filter_by(user_id=self.id, is_active=True).first()

    def get_active_spreadsheet_id(self):
        """Get the ID of the user's active spreadsheet.

        Returns:
            Spreadsheet ID string if user has an active spreadsheet, None otherwise
        """
        active = self.get_active_spreadsheet()
        return active.spreadsheet_id if active else None

    def get_all_spreadsheets(self):
        """Get all spreadsheets for this user, ordered by last used"""
        return (
            UserSpreadsheet.query.filter_by(user_id=self.id)
            .order_by(UserSpreadsheet.last_used.desc())
            .all()
        )

    def add_spreadsheet(
        self, spreadsheet_id, spreadsheet_url=None, spreadsheet_name=None, make_active=True
    ):
        """Add a spreadsheet to user's account.

        Args:
            spreadsheet_id: Google Sheets spreadsheet ID
            spreadsheet_url: Optional spreadsheet URL
            spreadsheet_name: Optional spreadsheet name
            make_active: Whether to set this as the active spreadsheet (default True)

        Returns:
            UserSpreadsheet object
        """
        # Check if spreadsheet already exists for this user
        existing = UserSpreadsheet.query.filter_by(
            user_id=self.id, spreadsheet_id=spreadsheet_id
        ).first()

        if existing:
            # Update existing spreadsheet
            existing.last_used = utc_now()
            if spreadsheet_url:
                existing.spreadsheet_url = spreadsheet_url
            if not existing.spreadsheet_name:
                existing.spreadsheet_name = spreadsheet_name
            if make_active:
                # Deactivate all other spreadsheets
                UserSpreadsheet.query.filter_by(user_id=self.id, is_active=True).update(
                    {"is_active": False}
                )
                existing.is_active = True
            db.session.commit()
            return existing

        # Deactivate all other spreadsheets if this should be active
        if make_active:
            UserSpreadsheet.query.filter_by(user_id=self.id, is_active=True).update(
                {"is_active": False}
            )

        # Create new spreadsheet with default properties
        from app.models import UserSpreadsheetProperty

        default_properties = UserSpreadsheetProperty.get_default()

        new_spreadsheet = UserSpreadsheet(
            user_id=self.id,
            spreadsheet_id=spreadsheet_id,
            spreadsheet_url=spreadsheet_url,
            spreadsheet_name=spreadsheet_name,
            is_active=make_active,
            properties=default_properties.to_db_string(),
        )

        db.session.add(new_spreadsheet)
        db.session.commit()
        return new_spreadsheet

    def activate_spreadsheet(self, spreadsheet_id):
        """Set a specific spreadsheet as active for this user.

        Args:
            spreadsheet_id: Google Sheets spreadsheet ID to activate

        Returns:
            UserSpreadsheet object if found, None otherwise
        """
        # Deactivate all spreadsheets
        UserSpreadsheet.query.filter_by(user_id=self.id, is_active=True).update(
            {"is_active": False}
        )

        # Activate target spreadsheet
        target_spreadsheet = UserSpreadsheet.query.filter_by(
            user_id=self.id, spreadsheet_id=spreadsheet_id
        ).first()

        if target_spreadsheet:
            target_spreadsheet.is_active = True
            target_spreadsheet.last_used = utc_now()
            db.session.commit()
            return target_spreadsheet

        return None

    def rename_spreadsheet(self, spreadsheet_id, new_name: str | None):
        """Rename a spreadsheet for user's account.

        Args:
            spreadsheet_id: Google Sheets spreadsheet ID to rename
            new_name: New display name, or None to clear the custom name

        Returns:
            True if renamed successfully, False if not found
        """
        target_spreadsheet = UserSpreadsheet.query.filter_by(
            user_id=self.id, spreadsheet_id=spreadsheet_id
        ).first()

        if target_spreadsheet:
            target_spreadsheet.spreadsheet_name = new_name
            db.session.commit()
            return True

        return False

    def remove_spreadsheet(self, spreadsheet_id):
        """Remove a spreadsheet from user's account.

        Args:
            spreadsheet_id: Google Sheets spreadsheet ID to remove

        Returns:
            True if removed successfully, False if not found
        """
        spreadsheet = UserSpreadsheet.query.filter_by(
            user_id=self.id, spreadsheet_id=spreadsheet_id
        ).first()

        if spreadsheet:
            db.session.delete(spreadsheet)
            db.session.commit()
            return True

        return False

    def to_dict(self):
        return {
            "id": self.id,
            "google_user_id": self.google_user_id,
            "email": self.email,
            "name": self.name,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "last_login": self.last_login.isoformat() if self.last_login else None,
        }


class PracticeSession(db.Model):
    """One study or review session per local day, or one completed verb exercise."""

    __tablename__ = "practice_sessions"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    mode = Column(String(16), primary_key=True)
    session_id = Column(String(48), primary_key=True)
    set_id = Column(String(256))
    set_name = Column(Text)
    cards_count = Column(Integer)
    practice_date = Column(db.Date, nullable=False)
    started_at = Column(DateTime, nullable=False)
    last_activity_at = Column(DateTime, nullable=False)
    items_count = Column(Integer, nullable=False)
    correct_count = Column(Integer)


class RefreshToken(db.Model):
    """Retain the legacy refresh-token rows during the migration window."""

    __tablename__ = "refresh_tokens"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    token_encrypted = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, default=utc_now)
    last_used = Column(DateTime, nullable=False, default=utc_now)
    last_rotated = Column(DateTime, nullable=False, default=utc_now)


class GoogleSheetsConnection(db.Model):
    """Store one encrypted Google Sheets grant per LangTut user."""

    __tablename__ = "google_sheets_connections"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    google_user_id = Column(String(255), nullable=False)
    token_encrypted = Column(Text, nullable=False)
    granted_scopes = Column(JSON(none_as_null=True), nullable=True)
    created_at = Column(DateTime, nullable=False, default=utc_now)
    last_used = Column(DateTime, nullable=False, default=utc_now)
    last_rotated = Column(DateTime, nullable=False, default=utc_now)

    def encrypt_and_store(self, token: str) -> None:
        """Encrypt and store refresh token.

        Args:
            token: Plain text refresh token from Google OAuth
        """
        from app.utils import encrypt_token

        self.token_encrypted = encrypt_token(token)

    def get_decrypted_token(self) -> str:
        """Decrypt and return refresh token.

        Returns:
            Plain text refresh token

        Raises:
            ValueError: If token cannot be decrypted (corrupted or wrong key)
        """
        from app.utils import decrypt_token

        return decrypt_token(self.token_encrypted)

    def rotate_token(self, new_token: str) -> None:
        """Rotate refresh token (store new one).

        Called when Google provides a new refresh token during access token refresh.
        Updates the encrypted token and rotation timestamp.

        Args:
            new_token: New plain text refresh token from Google
        """
        from app.utils import encrypt_token

        self.token_encrypted = encrypt_token(new_token)
        self.last_rotated = utc_now()
        self.last_used = utc_now()

    def touch(self) -> None:
        """Update last_used timestamp.

        Called when the refresh token is used to obtain a new access token.
        """
        self.last_used = utc_now()


class UserSpreadsheet(db.Model):
    """Model for storing user's linked spreadsheets"""

    __tablename__ = "user_spreadsheets"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    spreadsheet_id = Column(String(255), nullable=False, index=True)
    spreadsheet_name = Column(String(255))  # User-defined name (future feature)
    spreadsheet_url = Column(Text)  # Full URL for reference
    is_active = Column(Boolean, default=False, index=True)
    created_at = Column(DateTime, default=utc_now)
    last_used = Column(DateTime, default=utc_now)
    properties = Column(Text)  # JSON string storage

    # Relationship to user
    user = relationship("User", back_populates="spreadsheets")

    # Unique constraint to prevent duplicate spreadsheets per user
    __table_args__ = (
        db.UniqueConstraint("user_id", "spreadsheet_id", name="unique_user_spreadsheet"),
    )

    def __repr__(self):
        return f"<UserSpreadsheet {self.spreadsheet_id} for user {self.user_id}>"

    def get_properties(self):
        """Get UserSpreadsheetProperty object from JSON string."""
        from app.models import UserSpreadsheetProperty

        return UserSpreadsheetProperty.from_db_string(self.properties)

    def set_properties(self, properties):
        """Set properties from UserSpreadsheetProperty object."""
        from app.models import UserSpreadsheetProperty

        if isinstance(properties, UserSpreadsheetProperty):
            self.properties = properties.to_db_string()
        elif isinstance(properties, dict):
            # Create UserSpreadsheetProperty from dict
            prop_obj = UserSpreadsheetProperty(**properties)
            self.properties = prop_obj.to_db_string()
        else:
            raise ValueError("Properties must be UserSpreadsheetProperty object or dict")

    def get_language_settings(self) -> dict:
        """Get language settings from properties."""
        props = self.get_properties()
        return props.get_language_dict()

    def set_language_settings(self, language_settings: dict):
        """Set language settings in properties."""
        props = self.get_properties()
        props.set_language_dict(language_settings)
        self.set_properties(props)

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "spreadsheet_id": self.spreadsheet_id,
            "spreadsheet_name": self.spreadsheet_name,
            "spreadsheet_url": self.spreadsheet_url,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "last_used": self.last_used.isoformat() if self.last_used else None,
            "properties": self.properties,
            "language_settings": self.get_language_settings(),  # Add language settings to dict
        }


class VerbInfinitive(db.Model):
    """Global irregular verb infinitive."""

    __tablename__ = "verb_infinitives"

    id = Column(Integer, primary_key=True)
    value = Column(String(255), nullable=False, unique=True, index=True)
    created_at = Column(DateTime, default=utc_now)

    forms = relationship("VerbForm", back_populates="infinitive", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<VerbInfinitive {self.value}>"


class VerbTense(db.Model):
    """Global irregular verb tense."""

    __tablename__ = "verb_tenses"

    id = Column(Integer, primary_key=True)
    value = Column(String(255), nullable=False, unique=True, index=True)
    display_order = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    forms = relationship("VerbForm", back_populates="tense", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<VerbTense {self.value}>"


class VerbForm(db.Model):
    """Irregular form value for one infinitive, tense, and person slot."""

    __tablename__ = "verb_forms"

    id = Column(Integer, primary_key=True)
    infinitive_id = Column(Integer, ForeignKey("verb_infinitives.id"), nullable=False, index=True)
    tense_id = Column(Integer, ForeignKey("verb_tenses.id"), nullable=False, index=True)
    person = Column(Integer, nullable=False)  # 1..5: eu, tu, ele, nos, eles
    value = Column(String(255), nullable=False)
    differs_from_regular = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    infinitive = relationship("VerbInfinitive", back_populates="forms")
    tense = relationship("VerbTense", back_populates="forms")

    __table_args__ = (
        db.UniqueConstraint("infinitive_id", "tense_id", "person", name="unique_verb_form"),
    )

    def __repr__(self):
        return (
            f"<VerbForm infinitive={self.infinitive_id} tense={self.tense_id} person={self.person}>"
        )


class UserVerbInteraction(db.Model):
    """Per-user practice tracking for one infinitive+tense pair."""

    __tablename__ = "user_verb_interactions"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    infinitive_id = Column(Integer, ForeignKey("verb_infinitives.id"), nullable=False, index=True)
    tense_id = Column(Integer, ForeignKey("verb_tenses.id"), nullable=False, index=True)
    last_shown = Column(DateTime, nullable=False, default=utc_now)
    shown_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    user = relationship("User", back_populates="verb_interactions")
    infinitive = relationship("VerbInfinitive")
    tense = relationship("VerbTense")

    __table_args__ = (
        db.UniqueConstraint(
            "user_id",
            "infinitive_id",
            "tense_id",
            name="unique_user_verb_interaction",
        ),
    )

    def __repr__(self):
        return (
            "<UserVerbInteraction "
            f"user={self.user_id} infinitive={self.infinitive_id} tense={self.tense_id}>"
        )


# Simple flag to track if tables have been created
_tables_created = False


def init_database(app):
    """Initialize database with Flask app"""
    from app.config import config

    # Get database path from config
    database_path = Path(config.database_path).resolve()

    # Ensure directory exists (for local development)
    database_path.parent.mkdir(parents=True, exist_ok=True)

    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{database_path}"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    db.init_app(app)


def ensure_tables():
    """Create tables if they don't exist (Railway-safe)"""
    global _tables_created
    if _tables_created:
        return

    try:
        # Idempotent call: creates only missing tables and keeps existing ones.
        # This also ensures newly added models are materialized in older databases.
        db.create_all()
        _tables_created = True
    except Exception:
        _tables_created = True


def check_auth_schema() -> None:
    """Require an explicit migration for databases with the legacy users table."""
    schema = inspect(db.engine)
    if not schema.has_table("users"):
        return
    user_columns = {column["name"] for column in schema.get_columns("users")}
    if "session_version" not in user_columns or not schema.has_table("google_sheets_connections"):
        raise RuntimeError(
            "Migrate the LangTut database with scripts.migrate_auth before starting this version."
        )
