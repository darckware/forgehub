"""FastAPI application entrypoint.

Domain agents: add your router with `app.include_router(<domain>.router)`
in the marked block below. Each app/api/routes/<domain>.py module must
export a module-level `router = APIRouter(prefix="/api/v1/<resource>",
tags=[...])` — main.py never adds prefixes itself, the router owns its
full path.
"""
import asyncio
import contextlib
import logging
import hashlib
from datetime import datetime, timezone
import uuid

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.core.config import is_test_environment, settings
from app.core.worker_observation import initialize_worker_observations, observe_worker_pass
from app.core.agent_session import (
    EVENT_AREA_READ,
    EVENT_REQUEST_DENIED,
    agent_session_is_live,
    agent_profile_refusal,
    agent_session_refusal,
    area_of,
    audit_access,
    audit_path,
    first_time,
    is_agent_session,
    request_origin,
)
from app.core.security import decode_access_token

from app.api.routes import (
    agent,
    agent_activity,
    ai_draft,
    artifact,
    audit,
    audit_maintenance,
    auth,
    backlog,
    chat,
    client_ops,
    cron_scripts,
    database,
    deploy,
    demand,
    execution,
    docs,
    factory,
    file_explorer,
    personal,
    moodle_approval,
    personal_contacts,
    personal_groups,
    personal_occurrences,
    forgerouter,
    foundation,
    foundation_docs,
    foundation_script,
    governance,
    governed_approval,
    hindsight,
    mcp_catalog,
    mission,
    mission_plan,
    mission_task,
    mission_authorization,
    mission_phase,
    mission_cycle,
    agent_availability,
    mission_records,
    mission_acceptance,
    mission_board,
    muse_mcp,
    controlled_browser,
    environment,
    notifications,
    operations,
    orchestration,
    pipeline,
    progress,
    prompt_commands,
    prompt_techniques,
    product,
    agent_access,
    service_line,
    profiles,
    project,
    remote_access,
    host_execution,
    host_group,
    host_script,
    security_cves,
    agent_security,
    server,
    system_control,
    offsite_backup,
    system_info,
    system_scope,
    systemstats,
    task,
    terminal,
    tool,
    totp,
    toolversions,
    users,
    vault,
    vpn,
    workspace_browser,
)


async def _recover_host_executions() -> None:
    """Commands that were running when the process stopped can't report back;
    close them as interrupted instead of leaving them "running" forever."""
    from app.core.host_exec_runner import recover_interrupted_executions

    try:
        closed = await recover_interrupted_executions()
        if closed:
            logger.warning("Closed %d host execution result(s) interrupted by a restart", closed)
    except Exception:
        logger.exception("Could not recover interrupted host executions")


async def _seed_system_scripts() -> None:
    """Remote Access system scripts (core/system_scripts.py) in the library."""
    from app.core.system_scripts import seed_system_scripts

    try:
        changed = await seed_system_scripts()
        if changed:
            logger.info("Seeded/updated %d system script(s)", changed)
    except Exception:
        logger.exception("Could not seed system scripts")


@contextlib.asynccontextmanager
async def _lifespan(_app: FastAPI):
    """Initialize application state and own every background worker.

    FastAPI deprecated ``on_event`` in favor of lifespan handlers. Keeping
    startup and shutdown in one context also guarantees that every worker
    started here is cancelled when the application exits.
    """
    # The test database's users come from the fictitious seed
    # (app/scripts/seed_test_database.py), never from the DEV_USER default.
    if not is_test_environment(settings.ENVIRONMENT):
        await _bootstrap_admin()
    await _recover_host_executions()
    await _seed_system_scripts()
    await initialize_worker_observations(
        background_enabled=settings.background_workers_enabled,
        mission_enabled=settings.MISSION_CYCLE_ENABLED,
    )
    if settings.background_workers_enabled:
        await _start_background_tasks()
    else:
        logger.warning("Background workers disabled (ENVIRONMENT=%s): no loop started", settings.ENVIRONMENT)
    try:
        yield
    finally:
        await _stop_background_tasks()


# docs_url/redoc_url/openapi_url are off in every environment except an
# explicit dev/homolog opt-in (settings.ENVIRONMENT) -- this API is
# reachable from the public internet (forgehub.darckware.net), and the
# schema they'd publish includes every /api/v1/* route's shape. Fail-closed
# by design: unset/"production"/anything unrecognized all disable them.
_DOCS_ENABLED_ENVIRONMENTS = {"development", "dev", "homolog", "homologacao", "staging"}
_docs_enabled = settings.ENVIRONMENT.strip().lower() in _DOCS_ENABLED_ENVIRONMENTS

app = FastAPI(
    title="ForgeHub (ForgeHub) API",
    version="0.1.0",
    lifespan=_lifespan,
    docs_url="/docs" if _docs_enabled else None,
    redoc_url="/redoc" if _docs_enabled else None,
    openapi_url="/openapi.json" if _docs_enabled else None,
)

# Routes not covered by their own Depends(get_current_user)/get_current_admin
# -- just the login endpoint itself, which is how a client gets a token in
# the first place.
# /audit/run-internal self-guards with the shared bridge token (see audit.py).
_PUBLIC_API_PATHS = {
    "/api/v1/auth/token",
    "/api/v1/auth/forgeauth/config",
    "/api/v1/auth/forgeauth/start",
    "/api/v1/auth/forgeauth/exchange",
    # Checks its own secret in the route: the plugin behind it has no user session.
    "/api/v1/personal/moodle-approvals/telegram-decision",
    # Authorization buttons (MSG-078): same secret and owner check, in the route.
    "/api/v1/demands/telegram-decision",
    "/api/v1/auth/totp/verify",
    # Checks the agent's own agt_ credential in the route.
    "/api/v1/auth/agent-session",
    "/api/v1/audit/run-internal",
    # Monthly client report trigger (Athos cron); self-guards with the bridge token.
    "/api/v1/client-ops/reports/run-internal",
    # Off-site backup worker (Athos cron); each checks the bridge token itself.
    "/api/v1/offsite-backup/internal/enqueue",
    "/api/v1/offsite-backup/internal/runs:claim",
    "/api/v1/offsite-backup/internal/runs",
    "/api/v1/offsite-backup/internal/runs:finish",
    "/api/v1/demands/submit",
    # Agent runtime activity webhooks -- authenticated by the HMAC signature
    # over the body (AGENT_ACTIVITY_WEBHOOK_SECRET), checked in the route.
    "/api/v1/agent-activity/events",
    # An agent's own cron/loop pulling its pending mail -- see
    # demand.py's list_pending_for_agent docstring.
    "/api/v1/demands/pending",
    # The read-only counterpart: an agent listing its own messages by status
    # without consuming them (/pending is a queue) -- see list_for_agent.
    "/api/v1/demands/for-agent",
    # Any Hermes agent logging a task directly (project_id + planning item
    # auto-created) -- see task.py's submit_task docstring.
    "/api/v1/tasks/submit",
}


def is_agent_command_path(method: str, path: str) -> bool:
    """Paths an `agt_` AgentServiceCredential may reach (RequireAuthMiddleware).
    Each admitted route still authorizes the agent itself; see
    tests_unit/test_mission_auth_paths.py (M0.2a)."""
    command_path = path.startswith((
        "/api/v1/governed/", "/api/v1/executions/", "/api/v1/execution-waves/",
        "/api/v1/work-packages/", "/api/v1/execution-runners", "/api/v1/pipeline-stages/",
        "/api/v1/workspace-browser/", "/api/v1/products",
        "/api/v1/tools",
        # 2026-08-05: /governance/ lets a delegated agent-orchestrator (e.g.
        # Athos, once granted an AuthorityDelegation for
        # "governance.approval.decide") decide an Approval with its own
        # agt_ credential, same as a human would via JWT. (/channels/ left
        # with the ChatChannel feature, removed 2026-12-11.)
        "/api/v1/governance/",
        # 2026-10-07: Marcelo's personal tasks/agenda/notes; the route itself only admits the
        # agents in settings.PERSONAL_AGENT_SLUGS (Maia).
        "/api/v1/personal/",
        # 2026-10-19: machine maintenance by agents; the routes check the
        # delegation for "remote_access.execute"/".direct" themselves.
        "/api/v1/host-executions/agent",
        # 2026-10-29 (M0.0): the mission's orchestrator acts with its own
        # agt_; every /missions route calls authorize_action itself.
        "/api/v1/missions/",
        # 2026-11-13: an agent programs Operação 24x7; every route checks the
        # operations.routines.manage delegation itself.
        "/api/v1/operations/agent/",
    )) or path == "/api/v1/missions" or (
        # M0.7: the single writer of environment_releases; the route checks
        # environment.release.record itself.
        path == "/api/v1/environments/releases"
    ) or (
        path.startswith("/api/v1/projects/") and ("/progress" in path or "/execution-waves" in path)
    )
    factory_read_path = method == "GET" and path.startswith((
        "/api/v1/projects",
        "/api/v1/tasks",
        "/api/v1/planning-items",
        "/api/v1/project-scopes/",
        "/api/v1/blueprint-revisions/",
    ))
    parts = path.split("/")
    task_path = path.startswith("/api/v1/tasks/") and len(parts) >= 5 and parts[4] != ""
    # Exactly PATCH /tasks/{id} (update_task_status). M0.2c: not
    # PATCH /tasks/{id}/executions/{eid}, which can set verified (§5.7).
    factory_task_command = method == "PATCH" and task_path and len(parts) == 5
    # M0.2b (§5.4): add_task_dependency, exactly POST /tasks/{id}/dependencies;
    # the route authorizes planning.execution.manage itself. DELETE stays human.
    task_dependency_command = method == "POST" and task_path and len(parts) == 6 and parts[5] == "dependencies"
    # M0.2c (§5.6, §5.7, §5.11): dispatch_task, report_task_execution and the
    # reviewer's own decision; each route authorizes the agent itself.
    task_dispatch_command = method == "POST" and task_path and len(parts) == 6 and parts[5] == "dispatch"
    # M0.8 (cycle spec §7): set_agent_unavailable; the route authorizes
    # mission.orchestrate itself.
    agent_availability_command = (
        method in ("GET", "PUT") and path.startswith("/api/v1/agents/") and len(parts) == 6
        and parts[4] != "" and parts[5] == "availability"
    )
    task_report_command = (
        method == "POST" and task_path and len(parts) == 7 and parts[5] == "executions"
        and parts[6].endswith(":report") and len(parts[6]) > len(":report")
    )
    review_decision = (
        method == "PATCH" and path.startswith("/api/v1/orchestration/reviews/") and len(parts) == 6
        and parts[5] != ""
    )
    remote_file_transfer = method == "POST" and path in {
        "/api/v1/remote-files/agent/upload", "/api/v1/remote-files/agent/download",
    }
    return (command_path or factory_read_path or factory_task_command or task_dependency_command
            or task_dispatch_command or task_report_command or review_decision or agent_availability_command
            or remote_file_transfer)


from app.core.bridge_caller import log_bridge_only_call  # noqa: E402
from app.core.agent_mcp_actions import required_action  # noqa: E402
from app.core.bridge_caller import agent_action_gate  # noqa: E402


class RequireAuthMiddleware(BaseHTTPMiddleware):
    """Almost none of the domain routers were wired up with their own auth
    dependency (only users.py/auth.py were) -- this was fine while the app
    was only ever reached from localhost, but terminal.py's /ws is a real
    shell and /upload-to-dir writes arbitrary files, so it can't stay open
    once the Dashboard's remote-access card can tunnel this app to a public
    URL. Requiring a valid bearer token here for every /api/v1/* route
    (except login) closes that gap in one place instead of touching every
    router. WebSocket upgrades bypass HTTP middleware in Starlette entirely,
    so /api/v1/terminal/ws validates its own `token` query param instead."""

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if request.method == "OPTIONS" or not path.startswith("/api/v1/") or path in _PUBLIC_API_PATHS:
            return await call_next(request)
        auth_header = request.headers.get("authorization", "")
        token = auth_header[7:] if auth_header.lower().startswith("bearer ") else None
        agent_command_path = is_agent_command_path(request.method, path)
        gated = required_action(request.method, path)
        if gated and token and token.startswith("agt_"):
            redirected = await agent_action_gate(request, *gated)
            if redirected is not None:
                return redirected
        if token and token.startswith("agt_") and agent_command_path:
            from sqlalchemy import select
            from app.db.base import AsyncSessionLocal
            from sqlalchemy import or_
            from app.db.models.agent import Agent, AgentServiceCredential
            async with AsyncSessionLocal() as db:
                token_hash = hashlib.sha256(token.encode()).hexdigest()
                # Most GETs behind this path read no principal, so it is checked here.
                credential = (await db.execute(
                    select(AgentServiceCredential.id)
                    .join(Agent, Agent.id == AgentServiceCredential.agent_id)
                    .where(
                        AgentServiceCredential.token_hash == token_hash,
                        AgentServiceCredential.revoked_at.is_(None),
                        or_(AgentServiceCredential.expires_at.is_(None),
                            AgentServiceCredential.expires_at > datetime.now(timezone.utc)),
                        Agent.is_active.is_(True), Agent.status == "active",
                    )
                )).scalar_one_or_none()
            if credential is not None:
                return await call_next(request)
        # Shared bridge-token trust boundary (same as /api/v1/demands/submit) -- read-only,
        # non-secret roster/skills data (2026-08-06, backs the
        # forgehub MCP's list_agent_skills tool: an
        # orchestrator-agent checking a colleague's skills before proposing
        # a task). Scoped narrowly to GET /agents (roster, for slug
        # resolution) and any GET path ending in /skills under /agents/
        # (covers both /agents/{id}/skills and the /agents/skills catalog)
        # -- never the whole /agents/ prefix, so routes like GET
        # /agents/{id} (decrypts the ForgeRouter key for admins) stay
        # behind their own JWT-based dependency untouched by this bypass.
        is_agents_path = path == "/api/v1/agents" or path.startswith("/api/v1/agents/")
        agents_bridge_path = is_agents_path and (
            (request.method == "GET" and (path == "/api/v1/agents" or path.endswith("/skills") or "/credentials" in path))
            or (request.method in ("POST", "DELETE") and "/credentials" in path)
            or (request.method == "POST" and path.endswith("/skills"))
            or (request.method == "DELETE" and "/skills/" in path)
        )
        if agents_bridge_path:
            bridge_token = request.headers.get("x-bridge-token")
            if bridge_token and settings.CHAT_BRIDGE_TOKEN and bridge_token == settings.CHAT_BRIDGE_TOKEN:
                log_bridge_only_call(request)
                return await call_next(request)
        # Same trust boundary again (2026-08-15) -- dynamic demand actions
        demands_bridge_action = path.startswith("/api/v1/demands/") and (
            path.endswith("/incubation:receive")
            or path.endswith("/incubation:drop")
            or path.endswith("/reprocess")
            or path.endswith("/agent")
            or path.endswith("/agent-archive")
        )
        if demands_bridge_action:
            bridge_token = request.headers.get("x-bridge-token")
            if bridge_token and settings.CHAT_BRIDGE_TOKEN and bridge_token == settings.CHAT_BRIDGE_TOKEN:
                log_bridge_only_call(request)
                return await call_next(request)

        # Agents asking Marcelo (MCP ask_marcelo / list_my_questions /
        # record_marcelo_answer, 2026-10-03). Only the agent-side prefix:
        # /api/v1/operations/questions (Marcelo's answers) stays JWT-only.
        # Each route re-checks the token itself.
        is_agent_questions_path = path == "/api/v1/operations/agent-questions" or path.startswith(
            "/api/v1/operations/agent-questions/"
        )
        if is_agent_questions_path:
            bridge_token = request.headers.get("x-bridge-token")
            if bridge_token and settings.CHAT_BRIDGE_TOKEN and bridge_token == settings.CHAT_BRIDGE_TOKEN:
                log_bridge_only_call(request)
                return await call_next(request)

        # System operations via bridge token (system-control, backups, audit, deploy, database query)
        is_system_bridge_path = (
            path == "/api/v1/system-stats"
            or path.startswith("/api/v1/system-control/")
            or path.startswith("/api/v1/deploy/")
            or path.startswith("/api/v1/backups")
            or path.startswith("/api/v1/audit/")
            or (request.method == "GET" and path == "/api/v1/servers")
            or path == "/api/v1/database/query"
        )
        if is_system_bridge_path:
            bridge_token = request.headers.get("x-bridge-token")
            if bridge_token and settings.CHAT_BRIDGE_TOKEN and bridge_token == settings.CHAT_BRIDGE_TOKEN:
                log_bridge_only_call(request)
                return await call_next(request)

        # Agent tool catalog via ForgeHub Messages MCP. The MCP bridge already
        # exposes list/register/update/scan_agent_tools using X-Bridge-Token,
        # so the HTTP auth boundary must explicitly allow this narrow catalog
        # surface; without it those installed MCP tools return 401 even though
        # the bridge token is valid.
        is_tools_bridge_path = path == "/api/v1/tools" or path.startswith("/api/v1/tools/")
        if is_tools_bridge_path:
            bridge_token = request.headers.get("x-bridge-token")
            if bridge_token and settings.CHAT_BRIDGE_TOKEN and bridge_token == settings.CHAT_BRIDGE_TOKEN:
                log_bridge_only_call(request)
                return await call_next(request)
        payload = decode_access_token(token) if token else None
        if payload is None or payload.get("purpose") == "totp_pending":
            return JSONResponse({"detail": "Not authenticated"}, status_code=401)
        if "sid" in payload or not is_agent_session(payload):
            from sqlalchemy import select
            from app.db.base import AsyncSessionLocal
            from app.core.connection_policy import client_public_ip, is_ip_allowed_for_policy
            from app.core.user_session import session_is_live
            from app.db.models.user import User
            async with AsyncSessionLocal() as db:
                if not await session_is_live(db, payload):
                    return JSONResponse({"detail": "Not authenticated"}, status_code=401)
                if not is_agent_session(payload):
                    sub = payload.get("sub")
                    if sub:
                        row = (
                            await db.execute(
                                select(User.must_change_password, User.connection_policy).where(User.username == sub)
                            )
                        ).one_or_none()
                        if row is not None:
                            must_change, conn_policy = row
                            if path != "/api/v1/auth/logout" and not is_ip_allowed_for_policy(
                                client_public_ip(request), conn_policy
                            ):
                                return JSONResponse(
                                    {
                                        "detail": "Access denied: public IP address is not authorized for this account",
                                        "code": "IP_NOT_ALLOWED",
                                    },
                                    status_code=403,
                                )
                            if must_change and (request.method, path) not in {
                                ("GET", "/api/v1/auth/me"),
                                ("POST", "/api/v1/auth/logout"),
                                ("GET", "/api/v1/users/me"),
                                ("POST", "/api/v1/users/me/change-password"),
                            }:
                                return JSONResponse(
                                    {"detail": "Password change required", "code": "PASSWORD_CHANGE_REQUIRED"},
                                    status_code=403,
                                )
        if is_agent_session(payload):
            from app.db.base import AsyncSessionLocal
            agent_id = uuid.UUID(payload["agent_id"])
            actor = payload.get("agent") or "agent"
            origin = request_origin(request)
            async with AsyncSessionLocal() as db:
                if not await agent_session_is_live(db, payload):
                    return JSONResponse({"detail": "Not authenticated"}, status_code=401)
                refusal = agent_session_refusal(request.method, path) or await agent_profile_refusal(db, path)
                session_id = payload.get("session_id") or ""
                if refusal:
                    if first_time(session_id, f"denied:{request.method}:{path}"):
                        audit_access(db, EVENT_REQUEST_DENIED, agent_id, actor, method=request.method,
                                     path=audit_path(path), reason=refusal, **origin)
                        await db.commit()
                    return JSONResponse({"detail": refusal}, status_code=403)
                area = area_of(path)
                if first_time(session_id, f"area:{area}"):
                    audit_access(db, EVENT_AREA_READ, agent_id, actor, area=area, path=audit_path(path), **origin)
                    await db.commit()
        return await call_next(request)


# Added before CORSMiddleware so CORS ends up outermost (Starlette wraps
# middleware in reverse registration order) -- otherwise a 401 from this
# middleware would reach the browser without CORS headers and fail as an
# opaque network error instead of a readable 401.
app.add_middleware(RequireAuthMiddleware)

# CORS: allow all origins/methods/headers for local dev. Tighten before
# any non-local deployment.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(auth.router)
app.include_router(totp.router)

# ---------------------------------------------------------------------------
# DOMAIN ROUTERS -- added by wiring step
# ---------------------------------------------------------------------------
app.include_router(product.router)
app.include_router(service_line.router)
app.include_router(agent_access.router)
app.include_router(project.router)
app.include_router(pipeline.router)
app.include_router(progress.router)
app.include_router(execution.router)
app.include_router(factory.router)
app.include_router(backlog.router)
app.include_router(client_ops.router)
app.include_router(task.router)
app.include_router(task.responsibility_router)
app.include_router(agent.router)
from app.api.routes import agent_mcp_access as agent_mcp_access_routes  # noqa: E402
app.include_router(agent_mcp_access_routes.router)
app.include_router(agent_activity.router)
app.include_router(ai_draft.router)
app.include_router(mcp_catalog.router)
app.include_router(tool.router)
app.include_router(artifact.router)
app.include_router(audit.router)
app.include_router(audit_maintenance.router)
app.include_router(governance.router)
app.include_router(governed_approval.router)
app.include_router(hindsight.router)
app.include_router(foundation.router)
app.include_router(foundation_docs.router)
app.include_router(foundation_script.router)
app.include_router(chat.router)
app.include_router(terminal.router)
app.include_router(toolversions.router)
app.include_router(system_info.router)
app.include_router(systemstats.router)
app.include_router(workspace_browser.router)
app.include_router(file_explorer.router)
# Before personal.router: its own fixed prefix /api/v1/personal/service-rules and /whatsapp-channels.
from app.api.routes import service_rules as service_rules_routes
from app.api.routes import whatsapp_channels as whatsapp_channels_routes
app.include_router(service_rules_routes.router)
app.include_router(whatsapp_channels_routes.router)
app.include_router(personal.router)
app.include_router(moodle_approval.router)
app.include_router(personal_contacts.router)
app.include_router(personal_groups.router)
app.include_router(personal_occurrences.router)
app.include_router(vault.router)
app.include_router(docs.router)
app.include_router(demand.router)
app.include_router(cron_scripts.router)
app.include_router(notifications.router)
app.include_router(prompt_commands.router)
app.include_router(prompt_techniques.router)
app.include_router(deploy.router)
app.include_router(database.router)
app.include_router(users.router)
app.include_router(profiles.router)
app.include_router(server.router)
app.include_router(host_group.router)
app.include_router(host_execution.router)
from app.api.routes import maintenance_proposal
app.include_router(maintenance_proposal.router)
from app.api.routes import remote_file_transfer
app.include_router(remote_file_transfer.router)

from app.api.routes import direct_access
app.include_router(direct_access.router)
# Collaborative execution with Marcelo; off unless REMOTE_COLLABORATION_ENABLED.
from app.api.routes import remote_collaboration
app.include_router(remote_collaboration.router)
app.include_router(host_script.router)
app.include_router(host_script.schedules_router)
app.include_router(remote_access.router)
from app.api.routes import remote_support  # noqa: E402
app.include_router(remote_support.router)
app.include_router(system_control.router)
app.include_router(offsite_backup.router)
app.include_router(vpn.router)
app.include_router(forgerouter.router)
app.include_router(operations.router)
app.include_router(orchestration.router)
# Before mission.router: /missions/pending-decisions is not a {project_id}.
app.include_router(mission_authorization.router)
app.include_router(mission.router)
app.include_router(mission_records.router)
app.include_router(mission_acceptance.router)
app.include_router(mission_plan.router)
app.include_router(mission_task.router)
app.include_router(mission_phase.router)
app.include_router(mission_board.router)
app.include_router(environment.router)
app.include_router(mission_cycle.router)
app.include_router(agent_availability.router)
from app.api.routes import message_triage  # noqa: E402
app.include_router(message_triage.router)
app.include_router(system_scope.router)
app.include_router(muse_mcp.router)
app.include_router(controlled_browser.router)
app.include_router(security_cves.router)
app.include_router(agent_security.router)
# ---------------------------------------------------------------------------

logger = logging.getLogger(__name__)

# How often the background poll re-checks tool versions when sync is
# enabled. Matches Antigravity's own auto-updater cadence (it already
# re-checks itself roughly every 15 min regardless of this loop).
TOOL_VERSION_POLL_INTERVAL_SECONDS = 900

# Recovery interval for due demands. New due Messages wake the worker as soon
# as their transaction commits; this timeout catches direct database writes,
# a signal lost to restart, and future scheduled_at timestamps.
SCHEDULED_DISPATCH_POLL_INTERVAL_SECONDS = 30

# How often matured incubations are handed to their owners. The deadline
# being enforced is measured in days (INCUBATION_DEFAULT_MATURATION_DAYS),
# so a 5-minute pass is already far finer than the thing it watches.
INCUBATION_MATURATION_POLL_INTERVAL_SECONDS = 300

# How often agent routines are materialized into Messages tasks and their
# outcomes synced back. Routines run at most every 15 minutes
# (routine_schedule.MIN_INTERVAL_SECONDS), so a 60s pass starts each one
# within a minute of its occurrence.
ROUTINE_POLL_INTERVAL_SECONDS = 60
MISSION_CYCLE_POLL_INTERVAL_SECONDS = 60

# How often stalled dispatches are checked against their deadline. Minutes,
# not seconds: the deadline itself is DISPATCH_TIMEOUT_MINUTES (45), so a
# 60s pass is already far finer than what it watches.
DISPATCH_TIMEOUT_POLL_INTERVAL_SECONDS = 60

# How often outcomes that still owe their channel a delivery are retried.
# The happy path delivers inline when the dispatch finishes; this only
# catches what that missed -- an app restart mid-delivery, Telegram down.
FEEDBACK_POLL_INTERVAL_SECONDS = 120

# Com que frequência turnos que passaram do prazo são fechados. O caso real é
# um restart do host-bridge: ele guarda os subprocessos em memória, então
# reiniciar perde o processo enquanto a linha ainda diz "rodando" -- e cada
# reconecte ficaria esperando um stream sem produtor.
ACTIVE_TURN_SWEEP_INTERVAL_SECONDS = 120

# How often in-flight dispatches are polled to completion. Same interval as
# the scheduled-send loop above and for the same reason: this is what turns
# a finished agent run into a reply item in the Inbox, so latency here is
# latency in an agent-to-agent conversation.
DISPATCH_COMPLETION_POLL_INTERVAL_SECONDS = 30

# How often the task-health pass scans for overdue/stalled tasks (see
# core/task_health.py). Much longer than the dispatch poll -- a missed
# deadline or a stalled execution isn't as time-sensitive as a queued
# message, and this pass walks every non-terminal task in the system.
TASK_FAILURE_POLL_INTERVAL_SECONDS = 900

# How often reported-but-unverified TaskExecutions get their evidence_ref
# checked against reality (see core/task_evidence.py). Short-ish: this is
# the gate that stops a narrated-but-not-executed claim from sitting as
# "reported" indefinitely, and it's a cheap query (filesystem/git checks
# only run for the handful of rows actually in that state).
EVIDENCE_VERIFICATION_POLL_INTERVAL_SECONDS = 120

# How often in-flight background app-test runs (mode="background") are
# polled to completion -- same role as DISPATCH_COMPLETION_POLL_INTERVAL_
# SECONDS above, for the "Background tests" tab / /testar's results.
BACKGROUND_TEST_COMPLETION_POLL_INTERVAL_SECONDS = 15

# How often terminal mail is checked against its 60-day retention window
# (DEMAND_RETENTION_DAYS). A day-granularity policy doesn't need a fast
# pass -- 6h matches the ecosystem's existing cadence for this kind of
# periodic, non-urgent maintenance sweep (e.g. the Auditor's own checks).
DEMAND_RETENTION_POLL_INTERVAL_SECONDS = 21600

#: The Maia's per-message context pass over WhatsApp contacts (2026-10-14).
PERSONAL_CONTEXT_POLL_INTERVAL_SECONDS = 30
#: ForgeRouter registry -> Agent.forgerouter_api_key_encrypted (2026-10-14).
FORGEROUTER_KEY_SYNC_INTERVAL_SECONDS = 900
CLIENT_OPS_POLL_INTERVAL_SECONDS = 120

_background_tasks: list[asyncio.Task[None]] = []


async def _tool_version_poll_loop() -> None:
    from app.db.base import AsyncSessionLocal

    while True:
        try:
            async with AsyncSessionLocal() as db:
                setting = await toolversions.get_or_create_sync_setting(db)
                if setting.enabled:
                    # POLL_NO_MUTATE checks antigravity via `agy --version`
                    # without running a mutating `agy update` (it already
                    # self-updates on its own cadence independent of this loop).
                    await toolversions.refresh_all_tool_versions(
                        db, tools=toolversions.POLL_TOOLS, no_mutate=toolversions.POLL_NO_MUTATE
                    )
        except Exception:
            logger.exception("Tool version poll failed")
        await asyncio.sleep(TOOL_VERSION_POLL_INTERVAL_SECONDS)


async def _scheduled_dispatch_poll_loop() -> None:
    from app.api.routes.demand import run_scheduled_dispatch_pass
    from app.core.dispatch_signal import wait_for_scheduled_dispatch
    from app.db.base import AsyncSessionLocal

    while True:
        try:
            async with observe_worker_pass('scheduled-dispatch-poll'):
                async with AsyncSessionLocal() as db:
                    await run_scheduled_dispatch_pass(db)
        except Exception:
            logger.exception("Scheduled dispatch poll failed")
        # Normal path: a committed message wakes this immediately. Timeout is
        # deliberately retained as a database-backed recovery sweep.
        await wait_for_scheduled_dispatch(SCHEDULED_DISPATCH_POLL_INTERVAL_SECONDS)


MOODLE_APPROVAL_FOLLOWUP_POLL_INTERVAL_SECONDS = 60


async def _moodle_approval_followup_poll_loop() -> None:
    """No Moodle approval waits on Marcelo remembering it (2026-12-11): evaluator
    chain, Telegram buttons and reminder, redo before expiry
    (core/moodle_approval_followup.py). Off unless MOODLE_APPROVAL_FOLLOWUP_ENABLED."""
    from app.core.moodle_approval_followup import run_moodle_approval_followup
    from app.db.base import AsyncSessionLocal

    while True:
        try:
            async with AsyncSessionLocal() as db:
                await run_moodle_approval_followup(db)
        except Exception:
            logger.exception("Moodle approval followup poll failed")
        await asyncio.sleep(MOODLE_APPROVAL_FOLLOWUP_POLL_INTERVAL_SECONDS)


async def _authorization_review_poll_loop() -> None:
    """An authorization an agent asks for is verified by another agent; Marcelo gets only what
    is his, on Telegram (2026-12-28, core/authorization_review.py, MSG-077/078). Off unless
    MESSAGE_AUTH_REVIEW_ENABLED."""
    from app.core.authorization_review import run_authorization_review
    from app.db.base import AsyncSessionLocal

    from app.core.worker_observation import worker_enabled

    while True:
        try:
            async with observe_worker_pass('authorization-review-poll', enabled=worker_enabled('authorization-review-poll')):
                async with AsyncSessionLocal() as db:
                    await run_authorization_review(db)
        except Exception:
            logger.exception("Authorization review poll failed")
        await asyncio.sleep(MOODLE_APPROVAL_FOLLOWUP_POLL_INTERVAL_SECONDS)


async def _batch_resolution_poll_loop() -> None:
    """MSG-080 bot: settles finished batch resolutions and starts one when new pending work
    exists (2026-12-28, core/batch_resolution.py). Off unless MESSAGE_BATCH_RESOLUTION_ENABLED."""
    from app.core.batch_resolution import run_batch_resolution
    from app.db.base import AsyncSessionLocal

    from app.core.worker_observation import worker_enabled

    while True:
        try:
            async with observe_worker_pass('batch-resolution-poll', enabled=worker_enabled('batch-resolution-poll')):
                async with AsyncSessionLocal() as db:
                    await run_batch_resolution(db)
        except Exception:
            logger.exception("Batch resolution poll failed")
        await asyncio.sleep(MOODLE_APPROVAL_FOLLOWUP_POLL_INTERVAL_SECONDS)


async def _incubation_maturation_poll_loop() -> None:
    """Hands matured incubations to their owners (2026-08-13).

    Its own task rather than a branch inside the dispatch loop above, for
    the same reason _dispatch_completion_poll_loop is separate: the two fail
    independently. This one only touches ForgeHub's own database, so a
    host-bridge outage that stalls dispatching must not also stop decisions
    from being handed over.

    Minutes, not seconds: the deadline it enforces is measured in days, so
    polling faster would only add load without making anything more timely.
    """
    from app.api.routes.demand import run_incubation_maturation_pass
    from app.db.base import AsyncSessionLocal

    while True:
        try:
            async with AsyncSessionLocal() as db:
                await run_incubation_maturation_pass(db)
        except Exception:
            logger.exception("Incubation maturation poll failed")
        await asyncio.sleep(INCUBATION_MATURATION_POLL_INTERVAL_SECONDS)


async def _routine_poll_loop() -> None:
    """24x7 agent operation: turn due routine occurrences into Messages tasks
    (or, for audit routines, Auditor batches) and copy finished tasks'
    outcomes back onto their runs. Its own task:
    it only touches ForgeHub's database, so a host-bridge outage that stalls
    dispatch must not also stop occurrences from being recorded (a missed
    occurrence is evidence the screen has to show)."""
    from app.api.routes.operations import run_evolution_pass, run_routine_generation_pass, run_routine_sync_pass
    from app.core.agent_questions import run_question_delivery_pass
    from app.core.audit_routines import run_audit_routine_pass
    from app.db.base import AsyncSessionLocal

    while True:
        try:
            async with observe_worker_pass('routine-poll'):
                async with AsyncSessionLocal() as db:
                    await run_routine_generation_pass(db)
                async with AsyncSessionLocal() as db:
                    await run_routine_sync_pass(db)
        except Exception:
            logger.exception("Routine poll failed")
        # Audit routines (2026-11-13): claim each scheduled occurrence and run
        # its tier's Auditor batch in the background, one batch at a time.
        try:
            async with AsyncSessionLocal() as db:
                await run_audit_routine_pass(db)
        except Exception:
            logger.exception("Audit routine pass failed")
        try:
            async with AsyncSessionLocal() as db:
                await run_evolution_pass(db)
        except Exception:
            logger.exception("Operations evolution pass failed")
        # Separate try: a Telegram/bridge failure must not stop routines,
        # and a routine failure must not hold an agent's question back.
        try:
            async with AsyncSessionLocal() as db:
                await run_question_delivery_pass(db)
        except Exception:
            logger.exception("Agent question delivery failed")
        await asyncio.sleep(ROUTINE_POLL_INTERVAL_SECONDS)


async def _mission_cycle_poll_loop() -> None:
    """M0.8 (cycle spec §2.2, §3.4 item 4): each mission's event-triggered
    cycle, its pending rerun and the watchdog. Its own task, beside the
    routine loop that materializes the scheduled cycles. Does nothing while
    MISSION_CYCLE_ENABLED is off (read every pass, so turning it off stops
    the loop's work without a restart)."""
    from app.core.mission_cycle import run_mission_cycle_pass
    from app.db.base import AsyncSessionLocal

    while True:
        try:
            async with observe_worker_pass('mission-cycle-poll', enabled=settings.MISSION_CYCLE_ENABLED):
                if settings.MISSION_CYCLE_ENABLED:
                    async with AsyncSessionLocal() as db:
                        await run_mission_cycle_pass(db)
        except Exception:
            logger.exception("Mission cycle pass failed")
        await asyncio.sleep(MISSION_CYCLE_POLL_INTERVAL_SECONDS)


async def _dispatch_completion_poll_loop() -> None:
    """Finishes dispatches whose agent run has ended -- creating the reply
    item -- without needing the message open in a reading pane. Kept as its
    own task rather than a second call inside the loop above: the two passes
    fail independently (one talks to agent CLIs through the bridge, the
    other only reads run status), and a slow dispatch shouldn't delay
    delivering a reply that's already sitting there finished."""
    from app.api.routes.demand import run_dispatch_completion_pass
    from app.db.base import AsyncSessionLocal

    while True:
        try:
            async with AsyncSessionLocal() as db:
                await run_dispatch_completion_pass(db)
        except Exception:
            logger.exception("Dispatch completion poll failed")
        await asyncio.sleep(DISPATCH_COMPLETION_POLL_INTERVAL_SECONDS)


async def _background_test_completion_poll_loop() -> None:
    """Finishes background app-test runs whose isolated CDP browser has
    ended, mirroring _dispatch_completion_poll_loop above for the same
    reason: the result must be ready in the history list whether or not
    anyone has the tab open."""
    from app.api.routes.workspace_browser import run_background_test_completion_pass
    from app.db.base import AsyncSessionLocal

    while True:
        try:
            async with AsyncSessionLocal() as db:
                await run_background_test_completion_pass(db)
        except Exception:
            logger.exception("Background test completion poll failed")
        await asyncio.sleep(BACKGROUND_TEST_COMPLETION_POLL_INTERVAL_SECONDS)


async def _task_failure_poll_loop() -> None:
    from app.core.task_health import run_task_failure_pass
    from app.db.base import AsyncSessionLocal

    while True:
        try:
            async with AsyncSessionLocal() as db:
                await run_task_failure_pass(db)
        except Exception:
            logger.exception("Task failure poll failed")
        await asyncio.sleep(TASK_FAILURE_POLL_INTERVAL_SECONDS)


async def _evidence_verification_poll_loop() -> None:
    from app.core.task_evidence import run_evidence_verification_pass
    from app.db.base import AsyncSessionLocal

    while True:
        try:
            async with AsyncSessionLocal() as db:
                await run_evidence_verification_pass(db)
        except Exception:
            logger.exception("Evidence verification poll failed")
        await asyncio.sleep(EVIDENCE_VERIFICATION_POLL_INTERVAL_SECONDS)


async def _bootstrap_admin() -> None:
    """Ensure default profiles exist and admin user is seeded."""
    from sqlalchemy import select
    from app.core.security import hash_password
    from app.db.base import AsyncSessionLocal
    from app.db.models.profile import MODULES, Profile, ProfilePermission
    from app.db.models.user import User

    async with AsyncSessionLocal() as db:
        try:
            # -- Default profiles ------------------------------------------
            default_profiles = [
                {
                    "name": "Administrador",
                    "description": "Acesso total a todos os módulos",
                    "perms": {"can_view": True, "can_query": True, "can_write": True, "can_delete": True},
                },
                {
                    "name": "Padrão",
                    "description": "Visualização e consulta sem alterações",
                    "perms": {"can_view": True, "can_query": True, "can_write": False, "can_delete": False},
                },
            ]
            admin_profile_id = None
            for pd in default_profiles:
                res = await db.execute(select(Profile).where(Profile.name == pd["name"]))
                profile = res.scalar_one_or_none()
                if profile is None:
                    profile = Profile(name=pd["name"], description=pd["description"])
                    db.add(profile)
                    await db.flush()
                    for m in MODULES:
                        db.add(ProfilePermission(profile_id=profile.id, module=m, **pd["perms"]))
                    logger.info("Bootstrap profile created: %s", pd["name"])
                if pd["name"] == "Administrador":
                    admin_profile_id = profile.id

            # -- Admin user ------------------------------------------------
            res = await db.execute(select(User).where(User.username == settings.DEV_USER_USERNAME))
            if res.scalar_one_or_none() is None:
                db.add(User(
                    username=settings.DEV_USER_USERNAME,
                    hashed_password=hash_password(settings.DEV_USER_PASSWORD),
                    full_name="Admin",
                    is_admin=True,
                    is_active=True,
                    profile_id=admin_profile_id,
                ))
                logger.info("Bootstrap admin created: %s", settings.DEV_USER_USERNAME)

            await db.commit()
        except Exception:
            logger.exception("Bootstrap failed (tables may not exist yet)")


async def _dispatch_timeout_poll_loop() -> None:
    """Fails dispatches that never came back (2026-08-13).

    Own task, like the other passes: this one only touches our database, so
    it must keep running when the host-bridge (which the dispatch loops
    depend on) is the very thing that is down -- that outage is precisely
    when runs get stranded.
    """
    from app.api.routes.demand import run_dispatch_timeout_pass
    from app.db.base import AsyncSessionLocal

    while True:
        try:
            async with AsyncSessionLocal() as db:
                await run_dispatch_timeout_pass(db)
        except Exception:
            logger.exception("Dispatch timeout poll failed")
        await asyncio.sleep(DISPATCH_TIMEOUT_POLL_INTERVAL_SECONDS)


async def _feedback_poll_loop() -> None:
    """Delivers outcomes whose feedback never went out (2026-08-13).

    The delivery itself happens inline when a dispatch reaches a terminal
    state; this is the net under it. Driven by state (`feedback_sent_at IS
    NULL`) rather than by retrying a failed call in memory, so a delivery
    lost to a restart is still found afterwards.
    """
    from app.core.feedback import run_feedback_pass
    from app.db.base import AsyncSessionLocal

    while True:
        try:
            async with observe_worker_pass('feedback-poll'):
                async with AsyncSessionLocal() as db:
                    await run_feedback_pass(db)
        except Exception:
            logger.exception("Feedback poll failed")
        await asyncio.sleep(FEEDBACK_POLL_INTERVAL_SECONDS)


async def _demand_retention_poll_loop() -> None:
    """Auto-archives terminal mail past its 60-day retention window
    (2026-08-15). Own task, same reasoning as the other passes: it must
    keep running independent of whatever else is happening to the
    dispatch/host-bridge machinery, since it only ever touches our own
    database.
    """
    from app.api.routes.demand import run_demand_retention_sweep, run_failed_idle_sweep
    from app.core.instructor_group import purge_conversations
    from app.core.user_session import purge_old_sessions
    from app.db.base import AsyncSessionLocal

    while True:
        try:
            # One session and one try per step: a failing sweep must not skip the
            # purges of personal data that follow it.
            for step in (run_demand_retention_sweep, run_failed_idle_sweep,
                         purge_old_sessions, purge_conversations):
                try:
                    async with AsyncSessionLocal() as db:
                        await step(db)
                except Exception:
                    logger.exception("Retention step %s failed", step.__name__)
        except Exception:
            logger.exception("Demand retention sweep failed")
        await asyncio.sleep(DEMAND_RETENTION_POLL_INTERVAL_SECONDS)


async def _agent_activity_retention_loop() -> None:
    """Drops agent runtime events past their 14-day retention (2026-09-28)."""
    from app.api.routes.agent_activity import run_agent_activity_retention
    from app.db.base import AsyncSessionLocal

    while True:
        try:
            async with AsyncSessionLocal() as db:
                await run_agent_activity_retention(db)
        except Exception:
            logger.exception("Agent activity retention sweep failed")
        await asyncio.sleep(DEMAND_RETENTION_POLL_INTERVAL_SECONDS)


async def _command_receipt_retention_loop() -> None:
    """Deletes agent command receipts past their 30-day retention (M0.2a,
    MCP_MISSION_TOOLS_SPEC.md §0.4). Own task, like the other sweeps."""
    from app.core.command_receipts import run_command_receipt_retention
    from app.db.base import AsyncSessionLocal

    while True:
        try:
            async with AsyncSessionLocal() as db:
                await run_command_receipt_retention(db)
        except Exception:
            logger.exception("Command receipt retention sweep failed")
        await asyncio.sleep(DEMAND_RETENTION_POLL_INTERVAL_SECONDS)


async def _active_turn_sweep_loop() -> None:
    """Fecha turnos que passaram do prazo sem reportar (2026-08-13)."""
    from app.core.active_turns import sweep_stale
    from app.db.base import AsyncSessionLocal

    while True:
        try:
            async with AsyncSessionLocal() as db:
                await sweep_stale(db)
        except Exception:
            logger.exception("Active turn sweep failed")
        await asyncio.sleep(ACTIVE_TURN_SWEEP_INTERVAL_SECONDS)


async def _personal_context_poll_loop() -> None:
    """Context + capture suggestions for each WhatsApp message a contact sent (2026-10-14) -- see
    core/personal_context.py. Own task: a ForgeRouter outage must not stall any other pass."""
    from app.core.personal_context import BATCH as BATCH_FULL, run_personal_context_pass
    from app.db.base import AsyncSessionLocal

    while True:
        try:
            async with AsyncSessionLocal() as db:
                handled = await run_personal_context_pass(db)
        except Exception:
            logger.exception("Personal context pass failed")
            handled = 0
        # A full batch means more is waiting: go again right away instead of sleeping.
        if handled < BATCH_FULL:
            await asyncio.sleep(PERSONAL_CONTEXT_POLL_INTERVAL_SECONDS)


async def _personal_group_occurrences_poll_loop() -> None:
    from app.core.personal_occurrences import run_group_pass
    from app.db.base import AsyncSessionLocal

    while True:
        try:
            async with AsyncSessionLocal() as db:
                await run_group_pass(db)
        except Exception:
            logger.exception("Personal group occurrences pass failed")
        await asyncio.sleep(PERSONAL_CONTEXT_POLL_INTERVAL_SECONDS)


async def _forgerouter_key_sync_poll_loop() -> None:
    """Keeps each Agent's ForgeRouter key copy equal to ForgeRouter's own
    registry (2026-10-14) -- see run_forgerouter_key_sync_pass. Own task:
    forgerouter_postgres being down must not stall any other pass."""
    from app.api.routes.agent import run_forgerouter_key_sync_pass
    from app.db.base import AsyncSessionLocal

    while True:
        try:
            async with AsyncSessionLocal() as db:
                result = await run_forgerouter_key_sync_pass(db)
            if result.updated:
                logger.info("ForgeRouter key sync updated %d agent key(s)", result.updated)
        except Exception:
            logger.exception("ForgeRouter key sync poll failed")
        await asyncio.sleep(FORGEROUTER_KEY_SYNC_INTERVAL_SECONDS)


async def _client_ops_poll_loop() -> None:
    """Darckware arrivals (new client tickets/demands, e-mails awaiting
    approval) -> Notification bell (2026-10-04). Own task: Darckware being
    down must not stall any other pass, and vice versa."""
    from app.api.routes.client_ops import run_client_ops_notification_pass
    from app.db.base import AsyncSessionLocal

    while True:
        try:
            async with AsyncSessionLocal() as db:
                await run_client_ops_notification_pass(db)
        except Exception:
            logger.exception("Client ops notification poll failed")
        await asyncio.sleep(CLIENT_OPS_POLL_INTERVAL_SECONDS)


HOST_SCHEDULE_POLL_SECONDS = 60


async def _host_schedule_poll_loop() -> None:
    """Remote Access schedules (api/routes/host_script.py). Its own loop: a
    stuck host-bridge must not hold other workers back, and vice versa."""
    from app.api.routes.host_execution import run_delegation_expiry_pass
    from app.api.routes.host_script import run_due_schedules

    while True:
        try:
            await run_due_schedules()
        except Exception:
            logger.exception("Host schedule poll failed")
        try:
            await run_delegation_expiry_pass()
        except Exception:
            logger.exception("Delegation expiry pass failed")
        await asyncio.sleep(HOST_SCHEDULE_POLL_SECONDS)


async def _machine_status_poll_loop() -> None:
    """Remote Access machine alerts (core/machine_status_monitor.py): every
    15 min, a Notification when a machine leaves `complete` and when it comes
    back. Own loop: a slow tailnet/bridge read must not hold other workers."""
    from app.core.machine_status_monitor import MACHINE_STATUS_POLL_SECONDS, run_machine_status_pass
    from app.db.base import AsyncSessionLocal

    while True:
        try:
            async with observe_worker_pass('machine-status-poll') as observation:
                async with AsyncSessionLocal() as db:
                    result = await run_machine_status_pass(db)
                    observation.unavailable = result.source_unavailable
        except Exception:
            logger.exception("Machine status poll failed")
        await asyncio.sleep(MACHINE_STATUS_POLL_SECONDS)


async def _audit_retention_loop() -> None:
    from app.core.audit_maintenance import run_due_audit_retentions
    from app.db.base import AsyncSessionLocal
    await asyncio.sleep(90)
    while True:
        try:
            async with AsyncSessionLocal() as db:
                await run_due_audit_retentions(db)
        except Exception as exc:
            logger.warning("Audit retention loop error: %s", exc)
        await asyncio.sleep(6 * 3600)


async def _blocklist_auto_update_loop() -> None:
    """Periodically refresh enabled public controlled-browser threat blocklists."""
    from app.core.controlled_browser_blocklists import run_due_blocklist_updates
    from app.db.base import AsyncSessionLocal

    await asyncio.sleep(45)
    while True:
        try:
            async with AsyncSessionLocal() as db:
                updated = await run_due_blocklist_updates(db)
                if updated:
                    logger.info("Auto-updated %d controlled-browser blocklist feed(s)", updated)
        except Exception:
            logger.exception("Controlled-browser blocklist auto-update failed")
        await asyncio.sleep(900)


async def _security_cve_sync_poll_loop() -> None:
    """Periodically check whether the scheduled GitHub Dependabot CVE sync is due
    (default weekly / 168h, configurable in ForgeHub Settings)."""
    from app.core.security_cves import run_due_security_cve_sync
    from app.db.base import AsyncSessionLocal

    await asyncio.sleep(75)
    while True:
        try:
            async with AsyncSessionLocal() as db:
                run = await run_due_security_cve_sync(db)
                if run is not None:
                    logger.info(
                        "Scheduled security CVE sync finished: status=%s synced=%d failed=%d open=%d new=%d",
                        run.status,
                        run.repos_synced,
                        run.repos_failed,
                        run.alerts_total_open,
                        run.new_alerts_count,
                    )
        except Exception:
            logger.exception("Scheduled security CVE sync loop error")
        await asyncio.sleep(1800)


async def _start_background_tasks() -> None:
    """Start each independent maintenance loop exactly once."""
    global _background_tasks
    if _background_tasks:
        return
    from app.core.dispatch_signal import reset_scheduled_dispatch_signal

    reset_scheduled_dispatch_signal()
    from app.core.host_output_retention import host_output_retention_loop
    from app.core.message_triage import message_triage_loop

    workers = (
        ("message-triage", message_triage_loop),
        ("blocklist-auto-update", _blocklist_auto_update_loop),
        ("security-cve-sync", _security_cve_sync_poll_loop),
        ("audit-retention", _audit_retention_loop),
        ("tool-version-poll", _tool_version_poll_loop),
        ("scheduled-dispatch-poll", _scheduled_dispatch_poll_loop),
        ("dispatch-timeout-poll", _dispatch_timeout_poll_loop),
        ("active-turn-sweep", _active_turn_sweep_loop),
        ("client-ops-poll", _client_ops_poll_loop),
        ("forgerouter-key-sync-poll", _forgerouter_key_sync_poll_loop),
        ("personal-context-poll", _personal_context_poll_loop),
        ("personal-group-occurrences-poll", _personal_group_occurrences_poll_loop),
        ("feedback-poll", _feedback_poll_loop),
        ("incubation-maturation-poll", _incubation_maturation_poll_loop),
        ("moodle-approval-followup-poll", _moodle_approval_followup_poll_loop),
        ("authorization-review-poll", _authorization_review_poll_loop),
        ("batch-resolution-poll", _batch_resolution_poll_loop),
        ("routine-poll", _routine_poll_loop),
        ("mission-cycle-poll", _mission_cycle_poll_loop),
        ("dispatch-completion-poll", _dispatch_completion_poll_loop),
        ("background-test-completion-poll", _background_test_completion_poll_loop),
        ("task-failure-poll", _task_failure_poll_loop),
        ("evidence-verification-poll", _evidence_verification_poll_loop),
        ("demand-retention-poll", _demand_retention_poll_loop),
        ("agent-activity-retention", _agent_activity_retention_loop),
        ("command-receipt-retention", _command_receipt_retention_loop),
        ("host-schedule-poll", _host_schedule_poll_loop),
        ("machine-status-poll", _machine_status_poll_loop),
        ("host-output-retention", host_output_retention_loop),
    )
    _background_tasks = [asyncio.create_task(worker(), name=name) for name, worker in workers]


async def _stop_background_tasks() -> None:
    """Cancel all workers and wait until their cleanup has completed."""
    global _background_tasks
    tasks, _background_tasks = _background_tasks, []
    for background_task in tasks:
        background_task.cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)
    from app.core.dispatch_signal import reset_scheduled_dispatch_signal

    reset_scheduled_dispatch_signal()
