from app.db.models.service_line import ServiceLine  # noqa: F401
# domain model modules are imported here by the wiring step
from app.db.models.product import Product, ProductModule, ProductVersion, Release  # noqa: F401
from app.db.models.project import (  # noqa: F401
    Project,
    ProjectPlan,
    PlanBaseline,
    PlanBaselineItem,
    ChangeRequest,
    ProjectStructureNode,
    ProjectForgeRouterConfig,
)
from app.db.models.pipeline import (  # noqa: F401
    PipelineTemplate,
    PipelineTemplateStage,
    PipelineTemplateRequiredArtifact,
    ProjectPipeline,
    PipelineStage,
    PipelineStageDependency,
    PipelineStageRequiredArtifact,
    PipelineStageGate,
)
from app.db.models.backlog import (  # noqa: F401
    PlanningItem,
    FeatureRequest,
    BugReport,
    VersionScopeItem,
    TriageDecision,
)
from app.db.models.task import (  # noqa: F401
    ProjectTask,
    TaskDependency,
    TaskExecutionTarget,
    TaskRequiredSkill,
    TaskAssignment,
    TaskExecution,
)
from app.db.models.agent import (  # noqa: F401
    Agent,
    AgentServiceCredential,
    SubAgent,
    Skill,
    AgentSkill,
    SubAgentSkill,
    AgentCostRate,
    AgentCapacity,
)
from app.db.models.artifact import Artifact, ArtifactVersion  # noqa: F401
from app.db.models.governance import (  # noqa: F401
    Policy, Approval, AuditEvent, PolicyVersion, PolicyBinding, PolicyEvaluation,
    AgentRemoteAccessControl, ApprovalRequest, ApprovalDecisionRecord, AuthorityDelegation,
)
from app.db.models.active_turn import ActiveTurn  # noqa: F401
from app.db.models.chat import ChatSession, ChatMessage, ChatArtifact, ChatSessionParticipant, ChatGroup  # noqa: F401
from app.db.models.toolversions import ToolVersionStatus, ToolSyncSetting  # noqa: F401
from app.db.models.cron_script import CronScript  # noqa: F401
from app.db.models.deploy import DeployInstallation, DeployGroup, DeploySyncIgnore  # noqa: F401
from app.db.models.profile import Profile, ProfilePermission, ProfileActionPermission  # noqa: F401
from app.db.models.user import User  # noqa: F401
from app.db.models.server import HostGroup, HostGroupMember, Server  # noqa: F401
from app.db.models.machine_status import MachineStatusObservation  # noqa: F401
from app.db.models.host_execution import HostExecution, HostExecutionResult  # noqa: F401
from app.db.models.host_script import (  # noqa: F401
    HostSchedule,
    HostScript,
    HostScriptCategory,
    HostScriptVersion,
)
from app.db.models.vpn import RemoteAccessSecret, TailnetPolicyVersion, VpnOperationEvent  # noqa: F401
from app.db.models.notification import Notification, NotificationIngestState  # noqa: F401
from app.db.models.tool import AgentTool  # noqa: F401
from app.db.models.audit import AuditCheck, AuditCheckRun  # noqa: F401
from app.db.models.doc_link import DocLink  # noqa: F401
from app.db.models.demand import AgentDemand, DemandAttachment, DemandGroup  # noqa: F401
from app.db.models.moodle_approval import MoodleApproval, MoodleChallenge  # noqa: F401
from app.db.models.docs_area import DocsArea  # noqa: F401
from app.db.models.prompt_command import PromptCommand  # noqa: F401
from app.db.models.prompt_technique import PromptTechnique  # noqa: F401
from app.db.models.foundation_script import FoundationScript  # noqa: F401
from app.db.models.orchestration import (  # noqa: F401
    AgentRuntimeProfile,
    ProjectAgentMembership,
    ProjectLoopPolicy,
    TaskExecutionReview,
)
from app.db.models.system_scope import (  # noqa: F401
    DevelopmentRequest,
    ProductConcept,
    ProductConceptRevision,
    SystemBlueprint,
    SystemBlueprintRevision,
    SystemElement,
    SystemElementRevision,
    SystemElementRelation,
    ProjectScope,
    ProjectScopeItem,
    ScopeItemAcceptanceCriterion,
    TechStackOption,
)
from app.db.models.progress import ProgressCheckpoint, StageCompletionAssessment  # noqa: F401
from app.db.models.execution import (  # noqa: F401
    ExecutionWave, ExecutionWaveTask, ExecutionWorkPackage, ExecutionRunner,
    ExecutionLease, ExecutionEvent, ExecutionResult,
)
from app.db.models.web_automation import StandaloneApp, WebAutomationRoutine, MacroInstructionSet  # noqa: F401
from app.db.models.mcp_catalog import McpCatalogServer, McpCatalogAssignment  # noqa: F401
from app.db.models.project_mcp import ProjectMcpServer  # noqa: F401
from app.db.models.file_explorer import ExplorerQuickAccessEntry  # noqa: F401
from app.db.models.offsite_backup import OffsiteBackupRun, OffsiteBackupTarget  # noqa: F401
from app.db.models.agent_activity_event import AgentActivityEvent  # noqa: F401
from app.db.models.operations import (  # noqa: F401
    AgentCharter,
    AgentQuestion,
    AgentRoutine,
    AgentRoutineRun,
    OperationsPolicy,
)
from app.db.models.personal import (  # noqa: F401
    AgentRuleRevision,
    AgentServiceRule,
    PersonalAssistantSettings,
    PersonalCaptureSuggestion,
    PersonalContact,
    PersonalContactCategory,
    PersonalContactMessage,
    PersonalDemand,
    PersonalDemandType,
    PersonalEvent,
    PersonalNote,
    PersonalTask,
)
from app.db.models.mission import (  # noqa: F401
    MissionAcceptanceCriterion,
    MissionCriterionTask,
    MissionDecision,
    MissionDossier,
    MissionPlanReview,
    MissionPlanSubmission,
    MissionPlanVerification,
    MissionPlanVersion,
    MissionProjectLink,
    MissionReviewItem,
    MissionReviewWaiver,
    ProjectMission,
)
from app.db.models.mission_cycle import (  # noqa: F401
    AgentAvailability,
    MissionContextVersion,
    MissionCycleLock,
    MissionDependency,
    MissionSkillProposal,
)
from app.db.models.command_receipt import AgentCommandReceipt  # noqa: F401
from app.db.models.terminal_metadata import TerminalMetadata  # noqa: F401
from app.db.models.environment import EnvironmentRelease  # noqa: F401

from app.db.models.user_session import UserSession  # noqa: F401

from app.db.models.maintenance_proposal import MaintenanceProposal  # noqa: F401
from app.db.models.message_triage import MessageAnalysisRun, MessageTriageResult, MessageAnalysisItem, MessageElsewhereCheck  # noqa: F401

from app.db.models.worker_observation import WorkerObservation  # noqa: F401

from app.db.models.remote_collaboration import RemoteCollaborationCommand, RemoteCollaborationSession  # noqa: F401
from app.db.models.agent_mcp_access import AgentMcpAccess  # noqa: F401,E402
from app.db.models.controlled_browser import ControlledBrowserBlocklist, ControlledBrowserPolicy  # noqa: F401,E402
from app.db.models.security_cve import (  # noqa: F401,E402
    SecurityCveAlert,
    SecurityCveConfig,
    SecurityMonitoredRepo,
    SecuritySyncRun,
)
