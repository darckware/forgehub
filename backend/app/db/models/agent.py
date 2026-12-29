"""SQLAlchemy models for the Agent domain.

Tables owned by this module (see docs/SPEC.md section 4.6 / 6.5):
    agents, sub_agents, skills, agent_skills, sub_agent_skills,
    agent_cost_rates, agent_capacities

Conventions (binding, see backend foundation notes):
    - UUID PK, Python-side default (uuid.uuid4), never server-side.
    - Both Base and TimestampMixin are inherited; created_at/updated_at
      come for free and must not be redeclared.
    - No `__table_args__ = {"schema": ...}` per-model: Base.metadata
      already fixes the schema globally.
    - Foreign keys to tables owned by OTHER domains are declared as
      string targets (e.g. "company.project_tasks.id") and that table's
      model is intentionally NOT imported here, to avoid import-order
      coupling across domains. SQLAlchemy resolves these lazily once all
      domain model modules have been imported (see app/db/models/__init__.py,
      populated centrally by the wiring step).
"""
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    false,
    true,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
# Shared function/role vocabulary (not duplicated) -- see
# docs/architecture/CHANNEL_AGENT_ROLES_AND_ORCHESTRATION.md. A plain tuple
# import across domains, not a model import, so it doesn't create the
# cross-domain ORM coupling the foundation convention warns against.
from app.db.models.orchestration import PROJECT_AGENT_ROLES

# ---------------------------------------------------------------------------
# Allowed value sets (enforced at the application layer via CHECK
# constraints + route-level validation, not via DB-native ENUM types --
# keeps migrations simple and avoids ALTER TYPE churn as the domain
# evolves during the MVP).
# ---------------------------------------------------------------------------

AGENT_STATUSES = ("active", "inactive", "retired")
AGENT_TYPES = ("coordinator", "executor", "hybrid")
# Host-bridge /v1/agent-runs' AgentRunRequest.runtime_type -- only agents with
# their own dispatchable CLI mode can be an Inbox dispatch target (see
# api/routes/demand.py's /dispatch). "hermes" dispatches a one-shot
# `hermes chat -q <prompt> -Q --yolo` scoped to the agent's own
# HERMES_HOME=/root/.hermes/profiles/<profile_slug> -- it runs alongside
# that profile's already-persistent `gateway run` daemon (both share the
# same HERMES_HOME/state.db in SQLite WAL mode; verified concurrent-safe
# 2026-07-25), it does not replace it. Every classic Hermes-profile agent
# (Athos, Aegis, Atlas, Mnemosyne, Scriba, Themis, Daedalus, Hephaestus)
# uses this. "claude"/"codex"/"agy" remain the three external runtime
# programmers (Porthus/Aramis/Dartan) with their own non-Hermes CLI.
# "openclaw" (Vector) was removed on 2026-10-14: OpenClaw was uninstalled and
# Vector retired (migration a7c2e9f41b85).
AGENT_RUNTIME_TYPES = ("claude", "codex", "agy", "hermes")

SKILL_RISK_LEVELS = ("low", "medium", "high", "critical")
SKILL_ORIGINS = ("internal", "third_party", "foundation")

COST_RATE_UNITS = ("per_task", "per_hour", "per_token", "per_execution")


class Agent(Base, TimestampMixin):
    """An executor or coordinator agent (PRD 5.11).

    Hermes Foundation metadata (profile_slug, layer, runtime_tier,
    telegram_required, has_profile, mission, source_path) is populated and
    refreshed only by the Hermes sync (POST /api/v1/agents/sync/hermes-foundation,
    see app/core/hermes_sync.py). It is nullable so manually-created agents
    that have nothing to do with Hermes are unaffected. Once an agent has
    been synced once, re-syncing only refreshes these mirrored fields and
    never touches name/status/is_active/agent_type/description again --
    those become user/governance-owned in ForgeHub after first creation.
    """

    __tablename__ = "agents"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    agent_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="executor"
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="active"
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sex: Mapped[str | None] = mapped_column(String(6), nullable=True)
    # Small profile portrait stored like User.avatar_data_url. The API limits
    # decoded bytes and validates the actual JPEG/PNG/WebP signature.
    avatar_data_url: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Hermes Foundation metadata -- see class docstring.
    profile_slug: Mapped[str | None] = mapped_column(String(50), nullable=True)
    layer: Mapped[str | None] = mapped_column(String(50), nullable=True)
    runtime_tier: Mapped[str | None] = mapped_column(String(1), nullable=True)
    telegram_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    # The agent's own Telegram bot account, as its @username (e.g.
    # "HermesAthosbot") -- 2026-08-13, Marcelo: "no caso do athos a conta do
    # telegram é HermesAthosbot".
    #
    # Every agent has a *different* bot, each with its own TELEGRAM_BOT_TOKEN
    # in its profile .env, so "reply on Telegram" is not one destination but
    # thirteen: an answer to a request that arrived through Athos' bot has to
    # go back out through Athos' bot, or it reaches the wrong conversation
    # from the wrong sender. The chat id alone can't express that -- it is the
    # same value (Marcelo's own) across every profile.
    #
    # Stored here rather than read from the profile .env because the .env
    # holds the token, not the account name: the username is the human-
    # readable identity of that bot, and the only way to tell in ForgeHub
    # which account a given agent speaks through. The token itself is never
    # copied here (see core/agent_telegram.py, which reduces it to a boolean
    # before it leaves the module).
    telegram_account: Mapped[str | None] = mapped_column(String(100), nullable=True)
    has_profile: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    # Run this agent's dispatched work without permission prompts
    # (2026-10-28, Marcelo: "adicionar parâmetro de autonomia ao agente. Sem
    # confirmação"). A dispatched run is headless: nobody is there to approve
    # a tool, so the CLI auto-denies it and the run ends with nothing done --
    # Dartan's review #41628 died on its first `git show`. Only the external
    # runtimes read it (claude --dangerously-skip-permissions, codex
    # --dangerously-bypass-approvals-and-sandbox, agy
    # --dangerously-skip-permissions; see host-bridge/app.py's
    # _agent_run_command); Hermes dispatch already runs with --yolo. "plan"
    # mode stays read-only regardless. On by default since 2026-12-28 (Marcelo: "deixar todos
    # os agentes novos com execução autônoma"): an agent created without it had every
    # dispatched run end with its tools auto-denied. Turning it off is still an admin switch.
    # Admin switch: may this agent open the screens with its credential?
    # Off by default; see core/agent_session.py.
    screen_access_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    autonomous_runs: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    # The list on Remote Access: only these agents can get a direct access.
    # A human admin changes it (api/routes/direct_access.py), never an agent.
    direct_access_allowed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    mission: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    department: Mapped[str | None] = mapped_column(String(100), nullable=True)
    sector: Mapped[str | None] = mapped_column(String(120), nullable=True)
    reports_to_profile_slug: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # Encrypted at rest (core/secrets.py). The raw ciphertext column itself
    # must never appear in a response schema or audit data -- but the
    # *decrypted* value is deliberately returned once, by GET
    # /api/v1/agents/{id} only, admin-gated (AgentDetailOut.forgerouter_api_key,
    # 2026-07-29, reversing this column's original hard "never displayed
    # again" design per Marcelo's explicit request: ForgeRouter's own
    # dashboard already shows agents their own key, so re-hiding a value
    # ForgeHub itself just imported from there added confusion, not
    # security). List endpoints and every other response keep the boolean
    # `forgerouter_api_key_configured` property below only.
    forgerouter_api_key_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    # See AGENT_RUNTIME_TYPES above -- only Aramis/Porthus/Dartan have one today.
    runtime_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Host path of the directory holding this agent's profile Markdown files
    # (SOUL.md, IDENTITY.md, TOOLS.md, ...). Nullable because it is an
    # *override*: when unset, core/agent_profile_files.py derives it from the
    # runtime convention (/root/.hermes/profiles/<slug> for Hermes profiles,
    # /root/.claude, /root/.codex, /root/.gemini/config for the external
    # runtimes). Stored as the host canonical path,
    # like source_path -- the container mount translation happens at read time.
    home_path: Mapped[str | None] = mapped_column(Text, nullable=True)

    # The agent's declared specialty at registration (2026-08-05, see
    # docs/architecture/CHANNEL_AGENT_ROLES_AND_ORCHESTRATION.md) --
    # nullable, never invented for existing agents. Only ever a
    # *suggestion* (it used to pre-fill ChatChannelMember.role until the
    # ChatChannel feature was removed on 2026-12-11), never imposed.
    default_role: Mapped[str | None] = mapped_column(String(30), nullable=True)

    sub_agents: Mapped[list["SubAgent"]] = relationship(
        back_populates="agent", cascade="all, delete-orphan"
    )
    agent_skills: Mapped[list["AgentSkill"]] = relationship(
        back_populates="agent", cascade="all, delete-orphan"
    )
    cost_rates: Mapped[list["AgentCostRate"]] = relationship(
        back_populates="agent", cascade="all, delete-orphan"
    )
    capacities: Mapped[list["AgentCapacity"]] = relationship(
        back_populates="agent", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("sex IN ('male', 'female')", name="ck_agents_sex"),
        CheckConstraint(
            f"agent_type IN {AGENT_TYPES}", name="ck_agents_agent_type"
        ),
        CheckConstraint(f"status IN {AGENT_STATUSES}", name="ck_agents_status"),
        CheckConstraint(
            "runtime_tier IS NULL OR runtime_tier IN ('A', 'B', 'C')",
            name="ck_agents_runtime_tier",
        ),
        CheckConstraint(
            f"runtime_type IS NULL OR runtime_type IN {AGENT_RUNTIME_TYPES}",
            name="ck_agents_runtime_type",
        ),
        CheckConstraint(
            f"default_role IS NULL OR default_role IN {PROJECT_AGENT_ROLES}",
            name="ck_agents_default_role",
        ),
        UniqueConstraint("profile_slug", name="uq_agents_profile_slug"),
    )

    @property
    def forgerouter_api_key_configured(self) -> bool:
        return bool(self.forgerouter_api_key_encrypted)

    @property
    def effective_home_path(self) -> str | None:
        """Where this agent's profile files are actually read from: the
        registered `home_path` override, or the runtime convention. Imported
        lazily so the model module stays free of core-layer imports."""
        from app.core.agent_profile_files import effective_home_path

        return effective_home_path(self.home_path, self.runtime_type, self.profile_slug)


class AgentServiceCredential(Base, TimestampMixin):
    """Hashed, revocable bearer credential used to authenticate an agent principal."""

    __tablename__ = "agent_service_credentials"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    agent_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("company.agents.id", ondelete="CASCADE"), nullable=False
    )
    label: Mapped[str] = mapped_column(String(150), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SubAgent(Base, TimestampMixin):
    """A subordinate agent with scoped permissions and skills (PRD 5.12).

    Skills available to a sub-agent are either explicitly granted via
    sub_agent_skills, or inherited from the parent agent's agent_skills
    when that association's `inheritable` flag is set (SPEC 6.5 rule 7:
    "Sub-agents may only use skills that are explicit or inherited by
    permission"). This boundary is enforced at the route layer, not the
    DB layer, since it is a cross-row business rule.
    """

    __tablename__ = "sub_agents"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("company.agents.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="active"
    )
    permission_scope: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    agent: Mapped["Agent"] = relationship(back_populates="sub_agents")
    sub_agent_skills: Mapped[list["SubAgentSkill"]] = relationship(
        back_populates="sub_agent", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("agent_id", "name", name="uq_sub_agents_agent_id_name"),
        CheckConstraint(f"status IN {AGENT_STATUSES}", name="ck_sub_agents_status"),
    )


class Skill(Base, TimestampMixin):
    """A versioned, governed capability (PRD 5.13, SPEC 6.5).

    Business rules encoded here / at the route layer:
      - every skill must have a version, origin, and risk_level (NOT NULL).
      - permissions must be declared (NOT NULL, defaults to empty list-as-text
        only if explicitly provided -- route layer requires non-empty).
      - critical risk_level skills require approval (is_approved must be
        explicitly set True by a separate approval action; route layer
        blocks risk_level == "critical" at creation unless approved=False
        is acknowledged -- enforced as "cannot self-approve on create").
      - third-party origin skills require security review before approval
        (route layer: cannot set is_approved=True while origin ==
        "third_party" unless security_reviewed=True).
      - approved skills must not change without a new version: route layer
        blocks PATCH on a skill where is_approved=True for any field other
        than is_approved/security_reviewed itself; callers must create a
        new Skill row with an incremented `version` instead.
    """

    __tablename__ = "skills"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    version: Mapped[str] = mapped_column(String(50), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    origin: Mapped[str] = mapped_column(String(20), nullable=False)
    risk_level: Mapped[str] = mapped_column(String(20), nullable=False)
    permissions: Mapped[str] = mapped_column(Text, nullable=False)
    is_approved: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    security_reviewed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )

    agent_skills: Mapped[list["AgentSkill"]] = relationship(
        back_populates="skill", cascade="all, delete-orphan"
    )
    sub_agent_skills: Mapped[list["SubAgentSkill"]] = relationship(
        back_populates="skill", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("name", "version", name="uq_skills_name_version"),
        CheckConstraint(f"origin IN {SKILL_ORIGINS}", name="ck_skills_origin"),
        CheckConstraint(
            f"risk_level IN {SKILL_RISK_LEVELS}", name="ck_skills_risk_level"
        ),
    )


class AgentSkill(Base, TimestampMixin):
    """Association: skills granted to an agent."""

    __tablename__ = "agent_skills"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("company.agents.id", ondelete="CASCADE"),
        nullable=False,
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("company.skills.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Whether sub-agents of this agent may inherit this skill grant
    # without an explicit sub_agent_skills row (SPEC 6.5 rule 7).
    inheritable: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )

    agent: Mapped["Agent"] = relationship(back_populates="agent_skills")
    skill: Mapped["Skill"] = relationship(back_populates="agent_skills")

    __table_args__ = (
        UniqueConstraint("agent_id", "skill_id", name="uq_agent_skills_agent_skill"),
    )


class SubAgentSkill(Base, TimestampMixin):
    """Association: skills explicitly granted to a sub-agent."""

    __tablename__ = "sub_agent_skills"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    sub_agent_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("company.sub_agents.id", ondelete="CASCADE"),
        nullable=False,
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("company.skills.id", ondelete="CASCADE"),
        nullable=False,
    )

    sub_agent: Mapped["SubAgent"] = relationship(back_populates="sub_agent_skills")
    skill: Mapped["Skill"] = relationship(back_populates="sub_agent_skills")

    __table_args__ = (
        UniqueConstraint(
            "sub_agent_id", "skill_id", name="uq_sub_agent_skills_sub_agent_skill"
        ),
    )


class AgentCostRate(Base, TimestampMixin):
    """Cost rate for an agent (basic cost control, PRD section 3)."""

    __tablename__ = "agent_cost_rates"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("company.agents.id", ondelete="CASCADE"),
        nullable=False,
    )
    rate_unit: Mapped[str] = mapped_column(String(20), nullable=False)
    rate_amount: Mapped[float] = mapped_column(Numeric(12, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(10), nullable=False, default="USD")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    agent: Mapped["Agent"] = relationship(back_populates="cost_rates")

    __table_args__ = (
        CheckConstraint(
            f"rate_unit IN {COST_RATE_UNITS}", name="ck_agent_cost_rates_rate_unit"
        ),
        CheckConstraint("rate_amount >= 0", name="ck_agent_cost_rates_amount_nonneg"),
    )


class AgentCapacity(Base, TimestampMixin):
    """Capacity / concurrent workload ceiling for an agent."""

    __tablename__ = "agent_capacities"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("company.agents.id", ondelete="CASCADE"),
        nullable=False,
    )
    max_concurrent_tasks: Mapped[int] = mapped_column(nullable=False, default=1)
    max_daily_tasks: Mapped[int | None] = mapped_column(nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    agent: Mapped["Agent"] = relationship(back_populates="capacities")

    __table_args__ = (
        UniqueConstraint("agent_id", name="uq_agent_capacities_agent_id"),
        CheckConstraint(
            "max_concurrent_tasks >= 1",
            name="ck_agent_capacities_max_concurrent_tasks_positive",
        ),
    )
