"""drop the ChatChannel feature (Workspace "Canais")

Revision ID: f2c4a6e8b0d1
Revises: e3b6c2a8410f
Create Date: 2026-12-11 00:00:00.000000

Marcelo, 2026-12-11: "eu só quero remover Canais que era a função de
conversação com os agentes no mesmo grupo. Ele será removido." Agent-to-agent
communication goes only through Messages from now on. The five tables were
confirmed empty in production before this migration was written.

Also drops the "channel" scope of active_turns: it only ever pointed at a
chat_channels row. Rows with that scope are re-attach state of a surface that
no longer exists, so they are deleted before the CHECK is tightened. And the
three "channel.*" sensitive actions left SENSITIVE_ACTIONS, so any
profile_action_permissions row granting one is deleted (otherwise saving that
profile would be refused as an unknown action).

The downgrade recreates the tables exactly as they stood at e3b6c2a8410f
(baae38db829b + 3cad0134cf1b + e7a1f2c9b4d6 + f4b8d1a6c3e9 + c7d9e1f3a5b8),
empty; the deleted active_turns and profile_action_permissions rows are not restored.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f2c4a6e8b0d1"
down_revision: Union[str, Sequence[str], None] = "e3b6c2a8410f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMA = "company"

# PROJECT_AGENT_ROLES as of e3b6c2a8410f, frozen here on purpose.
ROLES = (
    "coordinator", "planner", "architect", "designer", "developer",
    "data_engineer", "qa", "security_reviewer", "reviewer",
    "release_manager", "documentation", "compliance", "knowledge_management",
    "homologation",
)


def upgrade() -> None:
    # FK order: tasks -> messages (created_message_id), artifacts, members, channels.
    op.drop_table("chat_channel_tasks", schema=SCHEMA)
    op.drop_table("chat_channel_artifacts", schema=SCHEMA)
    op.drop_index("ix_chat_channel_messages_channel_id", table_name="chat_channel_messages", schema=SCHEMA)
    op.drop_table("chat_channel_messages", schema=SCHEMA)
    op.drop_index("uq_chat_channel_members_one_human_per_channel", table_name="chat_channel_members", schema=SCHEMA)
    op.drop_table("chat_channel_members", schema=SCHEMA)
    op.drop_table("chat_channels", schema=SCHEMA)

    op.execute(
        f"DELETE FROM {SCHEMA}.profile_action_permissions WHERE action_key IN "
        "('channel.member.role.assign', 'channel.member.manage', 'channel.manage')"
    )
    op.execute(f"DELETE FROM {SCHEMA}.active_turns WHERE scope = 'channel'")
    op.drop_constraint("ck_active_turns_scope", "active_turns", schema=SCHEMA, type_="check")
    op.create_check_constraint("ck_active_turns_scope", "active_turns", "scope IN ('chat')", schema=SCHEMA)


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def downgrade() -> None:
    op.drop_constraint("ck_active_turns_scope", "active_turns", schema=SCHEMA, type_="check")
    op.create_check_constraint(
        "ck_active_turns_scope", "active_turns", "scope IN ('chat', 'channel')", schema=SCHEMA,
    )

    op.create_table(
        "chat_channels",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("working_directory_path", sa.String(length=1024), nullable=True),
        sa.Column("archived", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("turn_policy", sa.String(length=20), nullable=False, server_default="mention_only"),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        *_timestamps(),
        sa.Column("orchestrator_agent_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.ForeignKeyConstraint(["project_id"], [f"{SCHEMA}.projects.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["orchestrator_agent_id"], [f"{SCHEMA}.agents.id"], ondelete="SET NULL",
            name="fk_chat_channels_orchestrator_agent_id",
        ),
        sa.CheckConstraint("turn_policy IN ('mention_only')", name="ck_chat_channels_turn_policy"),
        schema=SCHEMA,
    )

    op.create_table(
        "chat_channel_members",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("channel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("agent_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("is_human", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("hermes_session_id", sa.String(length=100), nullable=True),
        sa.Column("muted", sa.Boolean(), nullable=False, server_default=sa.false()),
        *_timestamps(),
        sa.Column("role", sa.String(length=30), nullable=True),
        sa.ForeignKeyConstraint(["channel_id"], [f"{SCHEMA}.chat_channels.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["agent_id"], [f"{SCHEMA}.agents.id"], ondelete="CASCADE"),
        sa.CheckConstraint(
            "(is_human AND agent_id IS NULL) OR (NOT is_human AND agent_id IS NOT NULL)",
            name="ck_chat_channel_members_human_xor_agent",
        ),
        sa.CheckConstraint(f"role IS NULL OR role IN {ROLES!r}", name="ck_chat_channel_members_role"),
        sa.UniqueConstraint("channel_id", "agent_id", name="uq_chat_channel_members_channel_agent"),
        schema=SCHEMA,
    )
    op.create_index(
        "uq_chat_channel_members_one_human_per_channel", "chat_channel_members", ["channel_id"],
        unique=True, schema=SCHEMA, postgresql_where=sa.text("is_human"),
    )

    op.create_table(
        "chat_channel_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("channel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("author_type", sa.String(length=10), nullable=False),
        sa.Column("author_agent_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("author_label", sa.String(length=150), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("mentioned_agent_ids", postgresql.JSONB(), nullable=True),
        sa.Column("triggered_demand_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("thinking_seconds", sa.Integer(), nullable=True),
        sa.Column("attachment_names", sa.String(length=500), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(["channel_id"], [f"{SCHEMA}.chat_channels.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["author_agent_id"], [f"{SCHEMA}.agents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["triggered_demand_id"], [f"{SCHEMA}.agent_demands.id"], ondelete="SET NULL"),
        sa.CheckConstraint("author_type IN ('human', 'agent', 'system')", name="ck_chat_channel_messages_author_type"),
        sa.CheckConstraint(
            "(author_type = 'agent') = (author_agent_id IS NOT NULL)",
            name="ck_chat_channel_messages_agent_author_id",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_chat_channel_messages_channel_id", "chat_channel_messages", ["channel_id"], schema=SCHEMA,
    )

    op.create_table(
        "chat_channel_artifacts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("channel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("author_agent_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("path", sa.String(length=1000), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(["channel_id"], [f"{SCHEMA}.chat_channels.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["author_agent_id"], [f"{SCHEMA}.agents.id"], ondelete="SET NULL"),
        schema=SCHEMA,
    )

    op.create_table(
        "chat_channel_tasks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("channel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="todo"),
        sa.Column("assignee_agent_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_message_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("project_task_id", postgresql.UUID(as_uuid=True), nullable=True),
        *_timestamps(),
        sa.Column("role_required", sa.String(length=30), nullable=True),
        sa.Column("created_by_agent_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("approval_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.ForeignKeyConstraint(["channel_id"], [f"{SCHEMA}.chat_channels.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["assignee_agent_id"], [f"{SCHEMA}.agents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["created_message_id"], [f"{SCHEMA}.chat_channel_messages.id"], ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(["project_task_id"], [f"{SCHEMA}.project_tasks.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["created_by_agent_id"], [f"{SCHEMA}.agents.id"], ondelete="SET NULL",
            name="fk_chat_channel_tasks_created_by_agent_id",
        ),
        sa.ForeignKeyConstraint(
            ["approval_id"], [f"{SCHEMA}.approvals.id"], ondelete="SET NULL",
            name="fk_chat_channel_tasks_approval_id",
        ),
        sa.CheckConstraint("status IN ('todo', 'doing', 'done')", name="ck_chat_channel_tasks_status"),
        sa.CheckConstraint(
            f"role_required IS NULL OR role_required IN {ROLES!r}", name="ck_chat_channel_tasks_role_required",
        ),
        schema=SCHEMA,
    )
