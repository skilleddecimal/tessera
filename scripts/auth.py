"""
Authentication Module for InfographAI

Handles user registration, login, sessions, and tier management.
User Tiers: Free, Pro, Premium, Enterprise, Admin
"""

import hashlib
import secrets
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Dict, Any
from dataclasses import dataclass
from enum import Enum


class UserTier(str, Enum):
    FREE = "free"
    PRO = "pro"
    PREMIUM = "premium"
    ENTERPRISE = "enterprise"
    ADMIN = "admin"


# Tier limits
TIER_LIMITS = {
    UserTier.FREE: {
        "slides_per_month": 10,
        "max_slides_per_request": 1,
        "templates": ["funnel", "pyramid", "process_flow_horizontal", "bullet_list"],
        "download_formats": ["pptx"],
        "custom_branding": False,
        "priority_support": False,
        "api_access": False,
    },
    UserTier.PRO: {
        "slides_per_month": 100,
        "max_slides_per_request": 5,
        "templates": "all_basic",  # All except advanced frameworks
        "download_formats": ["pptx", "pdf"],
        "custom_branding": False,
        "priority_support": False,
        "api_access": False,
    },
    UserTier.PREMIUM: {
        "slides_per_month": 500,
        "max_slides_per_request": 20,
        "templates": "all",
        "download_formats": ["pptx", "pdf", "png"],
        "custom_branding": True,
        "priority_support": True,
        "api_access": False,
    },
    UserTier.ENTERPRISE: {
        "slides_per_month": -1,  # Unlimited
        "max_slides_per_request": 100,
        "templates": "all",
        "download_formats": ["pptx", "pdf", "png", "svg"],
        "custom_branding": True,
        "priority_support": True,
        "api_access": True,
    },
    UserTier.ADMIN: {
        "slides_per_month": -1,
        "max_slides_per_request": -1,
        "templates": "all",
        "download_formats": ["pptx", "pdf", "png", "svg"],
        "custom_branding": True,
        "priority_support": True,
        "api_access": True,
        "admin_access": True,
    },
}


@dataclass
class User:
    id: int
    email: str
    name: str
    tier: UserTier
    created_at: str
    last_login: Optional[str]
    slides_used_this_month: int
    is_active: bool


@dataclass
class Session:
    token: str
    user_id: int
    created_at: str
    expires_at: str


class AuthDB:
    """Database interface for authentication."""

    def __init__(self, db_path: str = None):
        if db_path is None:
            db_path = str(Path(__file__).parent.parent / "data" / "auth.db")
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        """Initialize the authentication database schema."""
        conn = self._get_conn()
        cursor = conn.cursor()

        # Users table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                name TEXT NOT NULL,
                tier TEXT DEFAULT 'free',
                created_at TEXT DEFAULT (datetime('now')),
                last_login TEXT,
                slides_used_this_month INTEGER DEFAULT 0,
                usage_reset_date TEXT DEFAULT (date('now', 'start of month')),
                is_active INTEGER DEFAULT 1,
                profile_image TEXT,
                company TEXT,
                settings_json TEXT
            )
        """)

        # Sessions table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                created_at TEXT DEFAULT (datetime('now')),
                expires_at TEXT NOT NULL,
                ip_address TEXT,
                user_agent TEXT,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)

        # Usage tracking
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS usage_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                details_json TEXT,
                created_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)

        # Generated slides tracking
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS generated_slides (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                prompt TEXT NOT NULL,
                template_type TEXT,
                slide_count INTEGER DEFAULT 1,
                file_path TEXT,
                file_hash TEXT,
                created_at TEXT DEFAULT (datetime('now')),
                is_deleted INTEGER DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)

        # User template preferences (for learning)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS user_template_preferences (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                template_type TEXT NOT NULL,
                template_id TEXT,
                visual_style TEXT,
                use_count INTEGER DEFAULT 1,
                accept_count INTEGER DEFAULT 1,
                reject_count INTEGER DEFAULT 0,
                preference_score REAL DEFAULT 0.5,
                last_used TEXT DEFAULT (datetime('now')),
                created_at TEXT DEFAULT (datetime('now')),
                updated_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                UNIQUE(user_id, template_type, template_id)
            )
        """)

        # User style preferences
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS user_style_preferences (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                color_scheme TEXT,
                color_palette TEXT,
                density_preference TEXT,
                font_preference TEXT,
                use_count INTEGER DEFAULT 1,
                preference_score REAL DEFAULT 0.5,
                updated_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
        """)

        # Generation interactions (for preference learning)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS generation_interactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                generation_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                action_data TEXT,
                template_type TEXT,
                template_id TEXT,
                visual_style TEXT,
                content_profile TEXT,
                created_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (generation_id) REFERENCES generated_slides(id) ON DELETE CASCADE
            )
        """)

        # Create indices
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_email ON users(email)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_sessions_expires ON sessions(expires_at)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_generated_user ON generated_slides(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_user_prefs_user ON user_template_preferences(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_user_prefs_type ON user_template_preferences(template_type)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_user_style_user ON user_style_preferences(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_gen_interact_user ON generation_interactions(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_gen_interact_gen ON generation_interactions(generation_id)")

        conn.commit()
        conn.close()

        # Create default admin account if not exists
        self._create_default_admin()

    def _create_default_admin(self):
        """Create default admin account."""
        admin_email = "admin@infographai.local"
        admin_password = "admin123"  # Should be changed on first login

        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("SELECT id FROM users WHERE email = ?", (admin_email,))
        if not cursor.fetchone():
            password_hash = self._hash_password(admin_password)
            cursor.execute("""
                INSERT INTO users (email, password_hash, name, tier, is_active)
                VALUES (?, ?, ?, ?, 1)
            """, (admin_email, password_hash, "Administrator", UserTier.ADMIN.value))
            conn.commit()
            print(f"[Auth] Created default admin account: {admin_email}")

        conn.close()

    def _hash_password(self, password: str) -> str:
        """Hash password with salt."""
        salt = "infographai_salt_2024"  # In production, use per-user random salt
        return hashlib.sha256(f"{password}{salt}".encode()).hexdigest()

    def _generate_token(self) -> str:
        """Generate a secure session token."""
        return secrets.token_urlsafe(32)

    # ═══════════════════════════════════════════════════════════════════════════
    # User Management
    # ═══════════════════════════════════════════════════════════════════════════

    def register_user(self, email: str, password: str, name: str, tier: UserTier = UserTier.FREE) -> Optional[User]:
        """Register a new user."""
        conn = self._get_conn()
        cursor = conn.cursor()

        try:
            password_hash = self._hash_password(password)
            cursor.execute("""
                INSERT INTO users (email, password_hash, name, tier)
                VALUES (?, ?, ?, ?)
            """, (email.lower(), password_hash, name, tier.value))
            conn.commit()

            user_id = cursor.lastrowid
            return self.get_user_by_id(user_id)
        except sqlite3.IntegrityError:
            return None  # Email already exists
        finally:
            conn.close()

    def authenticate(self, email: str, password: str) -> Optional[User]:
        """Authenticate user and return User if valid."""
        conn = self._get_conn()
        cursor = conn.cursor()

        password_hash = self._hash_password(password)
        cursor.execute("""
            SELECT * FROM users
            WHERE email = ? AND password_hash = ? AND is_active = 1
        """, (email.lower(), password_hash))

        row = cursor.fetchone()
        conn.close()

        if row:
            return self._row_to_user(row)
        return None

    def get_user_by_id(self, user_id: int) -> Optional[User]:
        """Get user by ID."""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM users WHERE id = ?", (user_id,))
        row = cursor.fetchone()
        conn.close()

        if row:
            return self._row_to_user(row)
        return None

    def get_user_by_email(self, email: str) -> Optional[User]:
        """Get user by email."""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM users WHERE email = ?", (email.lower(),))
        row = cursor.fetchone()
        conn.close()

        if row:
            return self._row_to_user(row)
        return None

    def update_user_tier(self, user_id: int, tier: UserTier) -> bool:
        """Update user tier."""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute(
            "UPDATE users SET tier = ? WHERE id = ?",
            (tier.value, user_id)
        )
        conn.commit()
        success = cursor.rowcount > 0
        conn.close()
        return success

    def update_last_login(self, user_id: int):
        """Update user's last login timestamp."""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute(
            "UPDATE users SET last_login = datetime('now') WHERE id = ?",
            (user_id,)
        )
        conn.commit()
        conn.close()

    def get_all_users(self, limit: int = 100, offset: int = 0) -> list:
        """Get all users (admin only)."""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM users
            ORDER BY created_at DESC
            LIMIT ? OFFSET ?
        """, (limit, offset))

        users = [self._row_to_user(row) for row in cursor.fetchall()]
        conn.close()
        return users

    def _row_to_user(self, row: sqlite3.Row) -> User:
        """Convert database row to User object."""
        return User(
            id=row['id'],
            email=row['email'],
            name=row['name'],
            tier=UserTier(row['tier']),
            created_at=row['created_at'],
            last_login=row['last_login'],
            slides_used_this_month=row['slides_used_this_month'],
            is_active=bool(row['is_active'])
        )

    # ═══════════════════════════════════════════════════════════════════════════
    # Session Management
    # ═══════════════════════════════════════════════════════════════════════════

    def create_session(self, user_id: int, ip_address: str = None, user_agent: str = None) -> str:
        """Create a new session for user."""
        conn = self._get_conn()
        cursor = conn.cursor()

        token = self._generate_token()
        expires_at = (datetime.now() + timedelta(days=7)).isoformat()

        cursor.execute("""
            INSERT INTO sessions (token, user_id, expires_at, ip_address, user_agent)
            VALUES (?, ?, ?, ?, ?)
        """, (token, user_id, expires_at, ip_address, user_agent))

        # Update last login
        cursor.execute(
            "UPDATE users SET last_login = datetime('now') WHERE id = ?",
            (user_id,)
        )

        conn.commit()
        conn.close()

        return token

    def validate_session(self, token: str) -> Optional[User]:
        """Validate session token and return user."""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT s.*, u.*
            FROM sessions s
            JOIN users u ON s.user_id = u.id
            WHERE s.token = ? AND s.expires_at > datetime('now') AND u.is_active = 1
        """, (token,))

        row = cursor.fetchone()
        conn.close()

        if row:
            return User(
                id=row['user_id'],
                email=row['email'],
                name=row['name'],
                tier=UserTier(row['tier']),
                created_at=row['created_at'],
                last_login=row['last_login'],
                slides_used_this_month=row['slides_used_this_month'],
                is_active=bool(row['is_active'])
            )
        return None

    def invalidate_session(self, token: str) -> bool:
        """Invalidate (logout) a session."""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("DELETE FROM sessions WHERE token = ?", (token,))
        conn.commit()
        success = cursor.rowcount > 0
        conn.close()
        return success

    def cleanup_expired_sessions(self):
        """Remove expired sessions."""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("DELETE FROM sessions WHERE expires_at < datetime('now')")
        conn.commit()
        conn.close()

    # ═══════════════════════════════════════════════════════════════════════════
    # Usage Tracking
    # ═══════════════════════════════════════════════════════════════════════════

    def increment_slide_usage(self, user_id: int, count: int = 1) -> int:
        """Increment slide usage for user. Returns new count."""
        conn = self._get_conn()
        cursor = conn.cursor()

        # Check if we need to reset (new month)
        cursor.execute("""
            SELECT slides_used_this_month, usage_reset_date
            FROM users WHERE id = ?
        """, (user_id,))
        row = cursor.fetchone()

        current_month = datetime.now().strftime("%Y-%m-01")

        if row['usage_reset_date'] != current_month:
            # Reset for new month
            cursor.execute("""
                UPDATE users
                SET slides_used_this_month = ?, usage_reset_date = ?
                WHERE id = ?
            """, (count, current_month, user_id))
            new_count = count
        else:
            # Increment
            cursor.execute("""
                UPDATE users
                SET slides_used_this_month = slides_used_this_month + ?
                WHERE id = ?
            """, (count, user_id))
            new_count = row['slides_used_this_month'] + count

        conn.commit()
        conn.close()
        return new_count

    def check_usage_limit(self, user_id: int) -> Dict[str, Any]:
        """Check if user is within usage limits."""
        user = self.get_user_by_id(user_id)
        if not user:
            return {"allowed": False, "reason": "User not found"}

        limits = TIER_LIMITS.get(user.tier, TIER_LIMITS[UserTier.FREE])
        monthly_limit = limits["slides_per_month"]

        if monthly_limit == -1:
            return {"allowed": True, "remaining": -1, "used": user.slides_used_this_month}

        remaining = monthly_limit - user.slides_used_this_month

        return {
            "allowed": remaining > 0,
            "remaining": max(0, remaining),
            "used": user.slides_used_this_month,
            "limit": monthly_limit,
            "tier": user.tier.value
        }

    def log_usage(self, user_id: int, action: str, details: dict = None):
        """Log user action for analytics."""
        import json
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO usage_history (user_id, action, details_json)
            VALUES (?, ?, ?)
        """, (user_id, action, json.dumps(details) if details else None))

        conn.commit()
        conn.close()

    # ═══════════════════════════════════════════════════════════════════════════
    # Generated Slides
    # ═══════════════════════════════════════════════════════════════════════════

    def save_generated_slide(self, user_id: int, prompt: str, template_type: str,
                             file_path: str, slide_count: int = 1) -> int:
        """Save record of generated slide."""
        import hashlib

        conn = self._get_conn()
        cursor = conn.cursor()

        # Generate file hash
        file_hash = hashlib.md5(f"{user_id}{prompt}{datetime.now().isoformat()}".encode()).hexdigest()[:16]

        cursor.execute("""
            INSERT INTO generated_slides (user_id, prompt, template_type, slide_count, file_path, file_hash)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (user_id, prompt, template_type, slide_count, file_path, file_hash))

        conn.commit()
        slide_id = cursor.lastrowid
        conn.close()

        return slide_id

    def get_user_slides(self, user_id: int, limit: int = 50) -> list:
        """Get user's generated slides."""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM generated_slides
            WHERE user_id = ? AND is_deleted = 0
            ORDER BY created_at DESC
            LIMIT ?
        """, (user_id, limit))

        slides = []
        for row in cursor.fetchall():
            slides.append({
                "id": row['id'],
                "prompt": row['prompt'],
                "template_type": row['template_type'],
                "slide_count": row['slide_count'],
                "file_path": row['file_path'],
                "file_hash": row['file_hash'],
                "created_at": row['created_at']
            })

        conn.close()
        return slides

    def get_slide_by_hash(self, file_hash: str, user_id: int = None) -> Optional[dict]:
        """Get slide by file hash."""
        conn = self._get_conn()
        cursor = conn.cursor()

        if user_id:
            cursor.execute("""
                SELECT * FROM generated_slides
                WHERE file_hash = ? AND user_id = ? AND is_deleted = 0
            """, (file_hash, user_id))
        else:
            cursor.execute("""
                SELECT * FROM generated_slides
                WHERE file_hash = ? AND is_deleted = 0
            """, (file_hash,))

        row = cursor.fetchone()
        conn.close()

        if row:
            return {
                "id": row['id'],
                "user_id": row['user_id'],
                "prompt": row['prompt'],
                "template_type": row['template_type'],
                "slide_count": row['slide_count'],
                "file_path": row['file_path'],
                "file_hash": row['file_hash'],
                "created_at": row['created_at']
            }
        return None

    # ═══════════════════════════════════════════════════════════════════════════
    # User Preferences
    # ═══════════════════════════════════════════════════════════════════════════

    def record_generation_interaction(
        self,
        user_id: int,
        generation_id: int,
        action: str,
        template_type: str = None,
        template_id: str = None,
        visual_style: str = None,
        content_profile: str = None,
        action_data: str = None
    ):
        """Record a user interaction with generated content."""
        import json
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO generation_interactions
            (user_id, generation_id, action, action_data, template_type, template_id, visual_style, content_profile)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (user_id, generation_id, action, action_data, template_type, template_id, visual_style, content_profile))

        conn.commit()
        conn.close()

        # Update preference scores based on action
        if template_type:
            self._update_template_preference(user_id, template_type, template_id, action)

    def _update_template_preference(
        self,
        user_id: int,
        template_type: str,
        template_id: str,
        action: str
    ):
        """Update template preference based on user action."""
        conn = self._get_conn()
        cursor = conn.cursor()

        # Check if preference exists
        cursor.execute("""
            SELECT id, use_count, accept_count, reject_count
            FROM user_template_preferences
            WHERE user_id = ? AND template_type = ? AND (template_id = ? OR (template_id IS NULL AND ? IS NULL))
        """, (user_id, template_type, template_id, template_id))

        row = cursor.fetchone()

        if row:
            # Update existing preference
            use_count = row['use_count'] + 1
            accept_count = row['accept_count'] + (1 if action in ('accept', 'download') else 0)
            reject_count = row['reject_count'] + (1 if action == 'regenerate' else 0)
            preference_score = accept_count / (accept_count + reject_count) if (accept_count + reject_count) > 0 else 0.5

            cursor.execute("""
                UPDATE user_template_preferences
                SET use_count = ?, accept_count = ?, reject_count = ?,
                    preference_score = ?, last_used = datetime('now'), updated_at = datetime('now')
                WHERE id = ?
            """, (use_count, accept_count, reject_count, preference_score, row['id']))
        else:
            # Create new preference
            accept_count = 1 if action in ('accept', 'download') else 0
            reject_count = 1 if action == 'regenerate' else 0
            preference_score = accept_count / (accept_count + reject_count) if (accept_count + reject_count) > 0 else 0.5

            cursor.execute("""
                INSERT INTO user_template_preferences
                (user_id, template_type, template_id, use_count, accept_count, reject_count, preference_score)
                VALUES (?, ?, ?, 1, ?, ?, ?)
            """, (user_id, template_type, template_id, accept_count, reject_count, preference_score))

        conn.commit()
        conn.close()

    def get_user_template_preferences(self, user_id: int) -> list:
        """Get user's template preferences sorted by score."""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT template_type, template_id, use_count, accept_count, reject_count, preference_score
            FROM user_template_preferences
            WHERE user_id = ?
            ORDER BY preference_score DESC, use_count DESC
        """, (user_id,))

        prefs = []
        for row in cursor.fetchall():
            prefs.append({
                "template_type": row['template_type'],
                "template_id": row['template_id'],
                "use_count": row['use_count'],
                "accept_count": row['accept_count'],
                "reject_count": row['reject_count'],
                "preference_score": row['preference_score']
            })

        conn.close()
        return prefs

    def get_template_preference_score(self, user_id: int, template_type: str, template_id: str = None) -> float:
        """Get preference score for a specific template."""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT preference_score
            FROM user_template_preferences
            WHERE user_id = ? AND template_type = ? AND (template_id = ? OR (template_id IS NULL AND ? IS NULL))
        """, (user_id, template_type, template_id, template_id))

        row = cursor.fetchone()
        conn.close()

        return row['preference_score'] if row else 0.5  # Default neutral score

    def get_user_interaction_count(self, user_id: int) -> int:
        """Get total number of interactions for a user."""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT COUNT(*) as count FROM generation_interactions
            WHERE user_id = ?
        """, (user_id,))

        row = cursor.fetchone()
        conn.close()

        return row['count'] if row else 0

    def get_preferred_templates(self, user_id: int, min_score: float = 0.6, limit: int = 5) -> list:
        """Get templates the user prefers (high acceptance rate)."""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT template_type, template_id, preference_score, use_count
            FROM user_template_preferences
            WHERE user_id = ? AND preference_score >= ? AND use_count >= 2
            ORDER BY preference_score DESC, use_count DESC
            LIMIT ?
        """, (user_id, min_score, limit))

        prefs = []
        for row in cursor.fetchall():
            prefs.append({
                "template_type": row['template_type'],
                "template_id": row['template_id'],
                "preference_score": row['preference_score'],
                "use_count": row['use_count']
            })

        conn.close()
        return prefs

    def get_avoided_templates(self, user_id: int, max_score: float = 0.4, limit: int = 5) -> list:
        """Get templates the user tends to reject."""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT template_type, template_id, preference_score, reject_count
            FROM user_template_preferences
            WHERE user_id = ? AND preference_score <= ? AND reject_count >= 2
            ORDER BY preference_score ASC
            LIMIT ?
        """, (user_id, max_score, limit))

        avoided = []
        for row in cursor.fetchall():
            avoided.append({
                "template_type": row['template_type'],
                "template_id": row['template_id'],
                "preference_score": row['preference_score'],
                "reject_count": row['reject_count']
            })

        conn.close()
        return avoided


# Global auth instance
_auth_db: Optional[AuthDB] = None


def get_auth_db() -> AuthDB:
    """Get global auth database instance."""
    global _auth_db
    if _auth_db is None:
        _auth_db = AuthDB()
    return _auth_db
