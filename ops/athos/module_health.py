"""Independent, count-only operational checks. No I/O or remediation here.

SQL selects aggregate metadata in company only. The caller owns its read-only
psql transport; arbitrary row values and exception text never become evidence.
"""
from dataclasses import dataclass
from typing import Mapping


@dataclass(frozen=True)
class ModuleCheck:
    query: str
    fields: tuple[str, ...]
    violations: tuple[str, ...]
    minimum_registered: int = 0

    def evaluate(self, counts: Mapping[str, int]) -> tuple[bool, str]:
        if any(type(counts.get(key)) is not int or not 0 <= counts[key] <= 2**63 - 1 for key in self.fields):
            raise ValueError('Invalid aggregate metadata')
        healthy = not any(counts[key] for key in self.violations)
        if self.minimum_registered:
            healthy = healthy and counts['registered'] == self.minimum_registered
        return healthy, '; '.join(f'{key}={counts[key]}' for key in self.fields)


WORKER_QUERY = """
WITH expected(name, seconds) AS (VALUES ('scheduled-dispatch-poll',30),
 ('feedback-poll',120),('routine-poll',60),('mission-cycle-poll',60),('machine-status-poll',900)),
 observed AS (SELECT w.*, e.seconds FROM expected e
 JOIN company.operational_worker_observations w ON w.worker_name=e.name)
SELECT json_build_object('registered', count(*), 'disabled', count(*) FILTER (WHERE NOT enabled),
 'unhealthy', count(*) FILTER (WHERE
 interval_seconds <> seconds OR
 (NOT enabled AND last_status <> 'disabled') OR
 (enabled AND (last_status NOT IN ('ok','running') OR last_success_at IS NULL OR
 last_success_at > now() OR last_started_at > now() OR
 last_success_at < now()-make_interval(secs => greatest(seconds*2+120,180)) OR
 (last_status='running' AND last_started_at < now()-make_interval(secs => greatest(seconds*2+120,180)))))))
FROM observed
"""

MISSION_QUERY = """
WITH missions AS (SELECT m.*, p.status projection, p.project_type FROM company.project_missions m
 JOIN company.projects p ON p.id=m.project_id),
 issues AS (SELECT m.*,
 (m.project_type <> 'mission' OR m.projection <> CASE m.state
 WHEN 'draft' THEN 'planned' WHEN 'planning' THEN 'planned' WHEN 'ready' THEN 'planned'
 WHEN 'paused' THEN 'on_hold' WHEN 'completed' THEN 'completed' WHEN 'cancelled' THEN 'cancelled' ELSE 'active' END
 OR (m.state IN ('ready','active','verifying','awaiting_acceptance') AND NOT EXISTS (
 SELECT 1 FROM company.plan_baselines b JOIN company.project_plans p ON p.id=b.project_plan_id
 WHERE b.id=m.current_baseline_id AND p.project_id=m.project_id AND b.superseded_at IS NULL))
 OR (m.state NOT IN ('completed','cancelled') AND NOT EXISTS (
 SELECT 1 FROM company.project_agent_memberships pm JOIN company.agents a ON a.id=pm.agent_id
 WHERE pm.project_id=m.project_id AND pm.agent_id=m.orchestrator_agent_id
 AND pm.role='coordinator' AND pm.status='active' AND a.is_active
 AND (pm.valid_from IS NULL OR pm.valid_from<=current_date)
 AND (pm.valid_to IS NULL OR pm.valid_to>=current_date)))) invalid FROM missions m)
SELECT json_build_object('total',(SELECT count(*) FROM missions),
 'invalid',(SELECT count(*) FROM issues WHERE invalid),
 'missing_routine',(SELECT count(*) FROM missions m WHERE m.state IN ('planning','active','verifying')
 AND EXISTS (SELECT 1 FROM company.operational_worker_observations WHERE worker_name='mission-cycle-poll' AND enabled)
 AND NOT EXISTS (SELECT 1 FROM company.agent_routines r WHERE r.mission_project_id=m.project_id
 AND r.enabled AND r.kind='coordination' AND r.agent_id=m.orchestrator_agent_id)),
 'cycle_unverified',(SELECT count(*) FROM missions WHERE state IN ('planning','active','verifying')
 AND NOT EXISTS (SELECT 1 FROM company.operational_worker_observations WHERE worker_name='mission-cycle-poll')))
"""

# Check linkage where a reference exists; historical accepted/imported tasks do
# not acquire new completion requirements retrospectively.
FACTORY_QUERY = """
WITH origins AS (SELECT t.*, i.project_id planning_project, c.project_id change_project,
 coalesce(i.project_id,c.project_id) project FROM company.project_tasks t
 LEFT JOIN company.planning_items i ON i.id=t.planning_item_id
 LEFT JOIN company.change_requests c ON c.id=t.change_request_id)
SELECT json_build_object('total',count(*), 'invalid',count(*) FILTER (WHERE
 (t.planning_item_id IS NOT NULL AND t.planning_project IS NULL) OR
 (t.change_request_id IS NOT NULL AND t.change_project IS NULL) OR
 (t.planning_project IS NOT NULL AND t.change_project IS NOT NULL AND t.planning_project<>t.change_project) OR
 (t.parent_task_id IS NOT NULL AND EXISTS (SELECT 1 FROM origins p WHERE p.id=t.parent_task_id AND p.project<>t.project)) OR
 (t.status IN ('in_progress','in_review') AND t.planning_item_id IS NULL AND t.change_request_id IS NULL)))
FROM origins t
"""

REMOTE_QUERY = """
SELECT json_build_object('enabled_machines',(SELECT count(*) FROM company.servers WHERE access_enabled),
 'unobserved',(SELECT count(*) FROM company.servers s WHERE s.access_enabled AND NOT EXISTS (
 SELECT 1 FROM company.machine_status_observations o WHERE o.server_id=s.id
 AND o.last_checked_at BETWEEN now()-interval '35 minutes' AND now())),
 'source_unavailable',(SELECT count(*) FROM company.operational_worker_observations
 WHERE worker_name='machine-status-poll' AND enabled AND last_status='error'),
 'stale_executions',(SELECT count(*) FROM company.host_executions e WHERE e.status='running'
 AND (coalesce(e.heartbeat_at,e.started_at)<now()-interval '90 seconds' OR
 EXISTS (SELECT 1 FROM company.host_execution_results r WHERE r.execution_id=e.id
 AND r.status='running' AND r.started_at+make_interval(secs=>e.timeout_seconds)+interval '5 minutes'<now()
 AND (e.retry_until IS NULL OR e.retry_until<now())))),
 'missing_task',(SELECT count(*) FROM company.host_executions e WHERE e.trigger='agent'
 AND (e.agent_id IS NULL OR NOT EXISTS (SELECT 1 FROM company.agent_demands d WHERE d.id=e.agent_demand_id AND d.origin_type='task'))))
"""

SESSION_QUERY = """
SELECT json_build_object('total',count(*),'invalid',count(*) FILTER (WHERE
 ((user_id IS NULL)=(agent_id IS NULL)) OR expires_at<=created_at OR
 last_activity_at<created_at OR last_activity_at>now()+interval '1 minute'),
 'post_expiry_activity',count(*) FILTER (WHERE last_activity_at>expires_at))
FROM company.user_sessions
"""

# Probe without referencing optional relations at parse time. Partial installs,
# historical use and an enabled feature all require the complete schema.
COLLABORATION_SCHEMA_QUERY = """
SELECT json_build_object('tables',
 (CASE WHEN to_regclass('company.remote_collaboration_sessions') IS NOT NULL THEN 1 ELSE 0 END)+
 (CASE WHEN to_regclass('company.remote_collaboration_commands') IS NOT NULL THEN 1 ELSE 0 END),
 'historical_events',(SELECT count(*) FROM company.audit_events
 WHERE event_type LIKE 'remote_collaboration_%'))
"""

# Historical snapshots only: a Task may have completed or acquired another run.
# Never compare its current run, assignee or status with the authorization.
# Commands stay inside PostgreSQL; only aggregate integers cross the transport.
COLLABORATION_QUERY = """
WITH used AS (
 SELECT c.*, s.id sid, s.agent_id session_agent, s.agent_demand_id task_id,
 s.agent_run_id, s.server_id, s.owner_user_id, s.allow_elevation session_elevation,
 s.created_at session_created, s.expires_at, s.ended_at,
 e.id eid, e.agent_id execution_agent, e.agent_demand_id execution_task,
 e.trigger, e.shell execution_shell, e.command execution_command,
 e.started_at, e.finished_at, e.status execution_status, d.number message_number
 FROM company.remote_collaboration_commands c
 LEFT JOIN company.remote_collaboration_sessions s ON s.id=c.session_id
 LEFT JOIN company.host_executions e ON e.id=c.execution_id
 LEFT JOIN company.agent_demands d ON d.id=s.agent_demand_id
 WHERE c.status='used' OR c.used_at IS NOT NULL OR c.execution_id IS NOT NULL
), issues AS (
 SELECT c.*,
 (c.status='used' AND c.sid IS NOT NULL AND c.eid IS NOT NULL
 AND c.message_number IS NOT NULL AND c.agent_run_id<>''
 AND c.execution_agent=c.session_agent AND c.execution_task=c.task_id AND c.trigger='agent'
 AND c.shell=c.execution_shell
 AND c.command_sha256=encode(sha256(convert_to(c.command,'UTF8')),'hex')
 AND (NOT c.allow_elevation OR c.session_elevation)
 AND c.session_created<=c.created_at AND c.created_at<=c.started_at
 AND c.started_at<=c.used_at AND c.used_at<=now() AND c.used_at<c.expires_at
 AND (c.ended_at IS NULL OR c.used_at<=c.ended_at)
 AND (c.finished_at IS NULL OR c.finished_at BETWEEN c.started_at AND now())) IS NOT TRUE bad_binding,
 ((SELECT count(*) FROM company.host_execution_results r WHERE r.execution_id=c.eid)=1
 AND EXISTS (SELECT 1 FROM company.host_execution_results r WHERE r.execution_id=c.eid
 AND r.server_id=c.server_id
 AND (r.started_at IS NULL OR r.started_at BETWEEN c.started_at AND now())
 AND (r.finished_at IS NULL OR r.finished_at BETWEEN coalesce(r.started_at,c.started_at) AND now())
 AND ((c.execution_status='running' AND r.status IN ('pending','running','succeeded','failed','skipped'))
 OR (c.execution_status IN ('completed','cancelled') AND r.status IN ('succeeded','failed','skipped')
 AND r.finished_at IS NOT NULL AND c.finished_at IS NOT NULL)))) IS NOT TRUE bad_result,
 EXISTS (SELECT 1 FROM (VALUES ('remote_collaboration_session'),('server')) AS targets(kind)
 CROSS JOIN (VALUES ('remote_collaboration_opened'),('remote_collaboration_command_authorized'),
 ('remote_collaboration_command_run')) AS required(event)
 WHERE NOT EXISTS (SELECT 1 FROM company.audit_events a
 WHERE a.entity_type=targets.kind
 AND a.entity_id=CASE WHEN targets.kind='server' THEN c.server_id ELSE c.sid END
 AND a.event_type=required.event AND a.payload->>'session_id'=c.sid::text
 -- now() defaults on audit rows are the transaction start, slightly before
 -- Python's used_at. Bound the transaction witness without demanding equality.
 AND a.created_at BETWEEN c.session_created-interval '1 minute' AND c.used_at+interval '1 minute'
 AND a.created_at<=now()
 AND ((required.event='remote_collaboration_opened'
   AND a.payload->>'agent_id'=c.session_agent::text
   AND a.payload->>'message_number'=c.message_number::text
   AND a.payload->>'agent_run_id'=c.agent_run_id
   AND a.payload->>'allow_elevation'=c.session_elevation::text)
 OR (required.event='remote_collaboration_command_authorized'
   AND a.payload->>'command_id'=c.id::text AND a.payload->>'command_sha256'=c.command_sha256
   AND a.payload->>'shell'=c.shell AND a.payload->>'allow_elevation'=c.allow_elevation::text)
 OR (required.event='remote_collaboration_command_run'
   AND a.payload->>'command_id'=c.id::text AND a.payload->>'command_sha256'=c.command_sha256
   AND a.payload->>'execution_command_sha256'=encode(sha256(convert_to(c.execution_command,'UTF8')),'hex')
   AND a.payload->>'execution_id'=c.eid::text AND a.payload->>'server_id'=c.server_id::text
   AND a.payload->>'message_number'=c.message_number::text
   AND a.payload->>'agent_run_id'=c.agent_run_id AND a.payload->>'owner_user_id'=c.owner_user_id::text))
 )) OR NOT EXISTS (SELECT 1 FROM company.audit_events a
 WHERE a.entity_type='host_execution' AND a.entity_id=c.eid AND a.event_type='started'
 AND a.payload->>'command'=c.execution_command AND a.payload->>'shell'=c.shell
 AND a.payload->>'agent_id'=c.session_agent::text
 AND a.payload->>'agent_demand_id'=c.task_id::text
 AND a.created_at BETWEEN c.created_at-interval '1 minute' AND c.used_at+interval '1 minute'
 AND a.created_at<=now()) missing_audit
 FROM used c
)
SELECT json_build_object('collaboration_used',(SELECT count(*) FROM used),
 'collaboration_binding',count(*) FILTER (WHERE bad_binding),
 'collaboration_results',count(*) FILTER (WHERE bad_result),
 'collaboration_audit',count(*) FILTER (WHERE missing_audit),
 'collaboration_orphan_events',(SELECT count(*) FROM company.audit_events a
 WHERE a.event_type='remote_collaboration_command_run' AND NOT EXISTS (
 SELECT 1 FROM used c WHERE c.id::text=a.payload->>'command_id'
 AND c.sid::text=a.payload->>'session_id' AND c.eid::text=a.payload->>'execution_id')))
FROM issues
"""


# launch_execution masks with Python before consume records both digests.
# Recheck that immutable witness and the started event, never emulate masking
# or infer elevation from command text in a different regex engine.
COLLABORATION_CHECK = ModuleCheck(COLLABORATION_QUERY,
    ('collaboration_used','collaboration_binding','collaboration_results','collaboration_audit','collaboration_orphan_events'),
    ('collaboration_binding','collaboration_results','collaboration_audit','collaboration_orphan_events'))

ROUTINE_QUERY = """
SELECT json_build_object('enabled',(SELECT count(*) FROM company.agent_routines WHERE enabled),
 'overdue',count(*) FILTER (WHERE r.enabled AND x.status IN ('scheduled','running')
 AND x.occurrence_at+make_interval(mins=>r.deadline_minutes)+interval '15 minutes'<now()),
 'missing_demand',count(*) FILTER (WHERE r.enabled AND x.status='running' AND x.demand_id IS NULL
 AND r.mission_project_id IS NULL AND r.kind<>'audit'),
 'missing_evidence',count(*) FILTER (WHERE r.enabled AND x.status='completed'
 AND x.occurrence_at>=now()-interval '7 days' AND r.expected_evidence IS NOT NULL
 AND btrim(r.expected_evidence)<>'' AND x.no_action IS NOT TRUE AND x.evidence_received IS NOT TRUE
 AND r.mission_project_id IS NULL),
 'failed_audit',count(*) FILTER (WHERE r.enabled AND r.kind='audit' AND x.status IN ('failed','missed')
 AND x.occurrence_at>=now()-interval '7 days' AND NOT EXISTS (SELECT 1 FROM company.agent_routine_runs y
 WHERE y.routine_id=x.routine_id AND y.status='completed'
 AND (y.retry_of_run_id=x.id OR y.occurrence_at>x.occurrence_at))))
FROM company.agent_routine_runs x JOIN company.agent_routines r ON r.id=x.routine_id
"""

# ECO-076 (29/12/2026): the Messages controls Marcelo relies on -- an agent's authorization is
# verified by another agent (MSG-077/078) and pending work is batch-resolved (MSG-080). Production
# runs both (deploy/production-flags.env), so disabled is a failure, not a policy.
MESSAGE_CONTROLS_QUERY = """
WITH expected(name, seconds) AS (VALUES ('authorization-review-poll',60),('batch-resolution-poll',60)),
 observed AS (SELECT w.*, e.seconds FROM expected e
 JOIN company.operational_worker_observations w ON w.worker_name=e.name)
SELECT json_build_object('registered', count(*), 'disabled', count(*) FILTER (WHERE NOT enabled),
 'unhealthy', count(*) FILTER (WHERE enabled AND (interval_seconds <> seconds OR
 last_status NOT IN ('ok','running') OR last_success_at IS NULL OR
 last_success_at < now()-make_interval(secs => greatest(seconds*2+120,180)) OR
 (last_status='running' AND last_started_at < now()-make_interval(secs => greatest(seconds*2+120,180))))))
FROM observed
"""

# ECO-077 (29/12/2026): no routine occurrence waits on a Messages task that was archived before
# it ran (10 min for the sync pass) -- it would never run and read as overdue forever (the sync pass now cancels them).
ROUTINE_ARCHIVED_QUERY = """
SELECT json_build_object('open_runs', count(*),
 'archived_task', count(*) FILTER (WHERE d.status='archived'
 AND coalesce(d.dispatch_status,'') NOT IN ('dispatched','running','completed','failed')
 AND d.updated_at < now()-interval '10 minutes'))
FROM company.agent_routine_runs x LEFT JOIN company.agent_demands d ON d.id=x.demand_id
WHERE x.status IN ('scheduled','running') AND x.audit_batch_id IS NULL
"""

CHECKS = {
 'workers': ModuleCheck(WORKER_QUERY, ('registered','disabled','unhealthy'), ('unhealthy',), 5),
 'mission': ModuleCheck(MISSION_QUERY, ('total','invalid','missing_routine','cycle_unverified'), ('invalid','missing_routine','cycle_unverified')),
 'factory': ModuleCheck(FACTORY_QUERY, ('total','invalid'), ('invalid',)),
 'remote': ModuleCheck(REMOTE_QUERY, ('enabled_machines','unobserved','source_unavailable','stale_executions','missing_task'), ('unobserved','source_unavailable','stale_executions','missing_task')),
 'sessions': ModuleCheck(SESSION_QUERY, ('total','invalid','post_expiry_activity'), ('invalid','post_expiry_activity')),
 'routines': ModuleCheck(ROUTINE_QUERY, ('enabled','overdue','missing_demand','missing_evidence','failed_audit'), ('overdue','missing_demand','missing_evidence','failed_audit')),
 'message_controls': ModuleCheck(MESSAGE_CONTROLS_QUERY, ('registered','disabled','unhealthy'), ('disabled','unhealthy'), 2),
 'routine_archived': ModuleCheck(ROUTINE_ARCHIVED_QUERY, ('open_runs','archived_task'), ('archived_task',)),
}
