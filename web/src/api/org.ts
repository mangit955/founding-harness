import { request } from "./http";
import type { Consent, ConsentChoice, ConsentStatus, Turn } from "./public";

export type StaffKind = "admin" | "analyst" | "service";
export type PrincipalKind = StaffKind | "visitor";
export type Permission =
  | "view"
  | "edit_agents"
  | "release_agents"
  | "ingest_knowledge"
  | "run_evals"
  | "handle_escalations";

export type Org = { id: string; slug: string; name: string };

export type Me = {
  name: string;
  kind: StaffKind;
  org: Org;
  permissions: Permission[];
};

export type AgentSummary = { id: string; slug: string; name: string; live_version: number | null };

export type KnowledgeSourceSummary = {
  id: string;
  slug: string;
  name: string;
  document_count: number;
};

export type KnowledgeSource = KnowledgeSourceSummary & {
  documents: { path: string; title: string }[];
};

export type IngestStats = { added: number; updated: number; unchanged: number; removed: number };

export type DocumentUpload = { path: string; content: string };

export type OrgSettings = {
  org: Org;
  integrations: { name: string; configured: boolean; detail: string }[];
  models: { id: string; label: string }[];
  tools: { id: string; side_effect: boolean; allowed_principals: PrincipalKind[] }[];
  skills: { id: string; required_tools: string[] }[];
  roles: Partial<Record<StaffKind, Permission[]>>;
};

export type ConversationSummary = {
  id: string;
  agent_id: string;
  channel: string;
  consent_status: ConsentStatus;
  created_at: string;
};

export type NextAction = "book_demo" | "send_pricing" | "route_to_support" | "nurture";
export type CommercialIntent = "low" | "medium" | "high";

export type LeadSummary = {
  id: string;
  email: string;
  name: string | null;
  company: string | null;
  commercial_intent: CommercialIntent | null;
  next_action: NextAction | null;
  conversation_id: string | null;
  updated_at: string;
};

export type Lead = LeadSummary & {
  designation: string | null;
  industry: string | null;
  product_interest: string | null;
  business_problem: string | null;
  existing_systems: string | null;
  timeline: string | null;
  consent_at: string;
  consent_text: string;
  summary: string | null;
  next_action_note: string | null;
  revision: number;
  summarized_revision: number | null;
  created_at: string;
};

export type Escalation = {
  id: string;
  conversation_id: string;
  reason: string;
  status: "open" | "resolved";
  created_at: string;
  resolved_at: string | null;
  resolved_by: string | null;
};

export type ConversationMessage = {
  role: "user" | "assistant";
  content: string;
  citations: string[];
  intent: string | null;
  grounding: string | null;
  requests_consent: boolean;
};

export type TurnSummary = {
  id: string;
  status: string;
  model: string;
  latency_ms: number | null;
  tool_call_count: number;
  error_code: string | null;
};

export type ConversationDetail = ConversationSummary & {
  consent_at: string | null;
  state: Record<string, unknown>;
  messages: ConversationMessage[];
  turns: TurnSummary[];
  leads: LeadSummary[];
  escalations: Escalation[];
};

const enc = encodeURIComponent;

export const orgApi = {
  me: (token: string) => request<Me>("GET", "/org/me", token),
  agents: (token: string) => request<AgentSummary[]>("GET", "/org/agents", token),
  knowledgeSources: (token: string) =>
    request<KnowledgeSourceSummary[]>("GET", "/org/knowledge-sources", token),
  knowledgeSource: (token: string, id: string) =>
    request<KnowledgeSource>("GET", `/org/knowledge-sources/${enc(id)}`, token),
  replaceDocuments: (token: string, id: string, documents: DocumentUpload[]) =>
    request<IngestStats>("PUT", `/org/knowledge-sources/${enc(id)}/documents`, token, { documents }),
  settings: (token: string) => request<OrgSettings>("GET", "/org/settings", token),
  conversations: (token: string) =>
    request<ConversationSummary[]>("GET", "/org/conversations", token),
  conversation: (token: string, id: string) =>
    request<ConversationDetail>("GET", `/org/conversations/${enc(id)}`, token),
  leads: (token: string) => request<LeadSummary[]>("GET", "/org/leads", token),
  lead: (token: string, id: string) => request<Lead>("GET", `/org/leads/${enc(id)}`, token),
  escalations: (token: string) => request<Escalation[]>("GET", "/org/escalations", token),
  resolveEscalation: (token: string, id: string) =>
    request<Escalation>("POST", `/org/escalations/${enc(id)}/resolve`, token),
};

export type VersionStatus = "candidate" | "passed" | "failed" | "approved";
export type EvalRunStatus = "queued" | "running" | "passed" | "failed";

export type EvalRun = {
  id: string;
  status: EvalRunStatus;
  dataset: string;
  started_by: string;
  created_at: string;
  finished_at: string | null;
  case_count: number;
  passed_count: number;
  mandatory_failed: string[];
};

export type EvalCheck = { check: Record<string, unknown>; passed: boolean; detail: string };

export type EvalResult = {
  case_id: string;
  number: number;
  title: string;
  category: string;
  mandatory: boolean;
  passed: boolean;
  checks: EvalCheck[];
  transcript: Record<string, unknown>[];
  error: string | null;
  latency_ms: number;
  input_tokens: number;
  output_tokens: number;
};

export type EvalRunDetail = EvalRun & { version: number; results: EvalResult[] };

export type VersionRow = {
  number: number;
  config_hash: string;
  created_at: string;
  status: VersionStatus;
  submitted_by: string | null;
  approved_by: string | null;
  approved_at: string | null;
  live: boolean;
  published_before: boolean;
  latest_run: EvalRun | null;
};

export type AgentConfig = Record<string, unknown> & { instructions: string; policy: Record<string, number> };

export type AgentDetail = AgentSummary & {
  draft_revision: number;
  draft_config: AgentConfig;
  versions: VersionRow[];
};

export type ReleaseAction = "publish" | "rollback";

export type ReleaseEntry = {
  id: string;
  version: number;
  action: ReleaseAction;
  actor: string;
  reason: string | null;
  created_at: string;
};

export type WindowMetrics = {
  conversations: number;
  turns: number;
  failed_turns: number;
  error_rate: number | null;
  p50_latency_ms: number | null;
  p95_latency_ms: number | null;
  avg_tokens: number | null;
  leads: number;
  escalations: number;
};

export type Monitoring = {
  tracing_enabled: boolean;
  langfuse_host: string | null;
  windows: { release: ReleaseEntry; ends_at: string | null; metrics: WindowMetrics }[];
};

const agentPath = (id: string) => `/org/agents/${enc(id)}`;
const versionPath = (id: string, number: number) => `${agentPath(id)}/versions/${number}`;

export const releaseApi = {
  agent: (token: string, id: string) => request<AgentDetail>("GET", agentPath(id), token),
  saveDraft: (token: string, id: string, draftRevision: number, config: AgentConfig) =>
    request<{ draft_revision: number }>("PUT", `${agentPath(id)}/draft`, token, {
      draft_revision: draftRevision,
      config,
    }),
  submit: (token: string, id: string) => request<VersionRow>("POST", `${agentPath(id)}/versions`, token),
  evaluate: (token: string, id: string, number: number) =>
    request<EvalRun>("POST", `${versionPath(id, number)}/eval-runs`, token),
  run: (token: string, runId: string) => request<EvalRunDetail>("GET", `/org/eval-runs/${enc(runId)}`, token),
  approve: (token: string, id: string, number: number) =>
    request<VersionRow>("POST", `${versionPath(id, number)}/approve`, token),
  publish: (token: string, id: string, number: number, reason: string) =>
    request<ReleaseEntry>("POST", `${versionPath(id, number)}/publish`, token, { reason }),
  rollback: (token: string, id: string, number: number, reason: string) =>
    request<ReleaseEntry>("POST", `${versionPath(id, number)}/rollback`, token, { reason }),
  monitoring: (token: string, id: string) => request<Monitoring>("GET", `${agentPath(id)}/monitoring`, token),
};

export type Operation = { op: string } & Record<string, unknown>;

export type FieldChange = { field: string; before: unknown; after: unknown };

export type Proposal = {
  reply: string;
  operations: Operation[];
  changes: FieldChange[];
  base_revision: number | null;
  model_calls: number;
  latency_ms: number;
};

export type BuilderMessage = { role: "admin" | "builder"; content: string };

export const studioApi = {
  proposeAgent: (token: string, message: string, history: BuilderMessage[], baseOperations: Operation[]) =>
    request<Proposal>("POST", "/org/builder", token, { message, history, base_operations: baseOperations }),
  createAgent: (token: string, operations: Operation[]) =>
    request<{ id: string; slug: string }>("POST", "/org/agents", token, { operations }),
  propose: (token: string, id: string, message: string, history: BuilderMessage[]) =>
    request<Proposal>("POST", `${agentPath(id)}/builder`, token, { message, history }),
  apply: (token: string, id: string, draftRevision: number, operations: Operation[]) =>
    request<{ draft_revision: number }>("POST", `${agentPath(id)}/draft/operations`, token, {
      draft_revision: draftRevision,
      operations,
    }),
  startPlayground: (token: string, id: string) =>
    request<{ id: string }>("POST", `${agentPath(id)}/playground`, token),
  sendPlayground: (token: string, id: string, conversationId: string, clientMessageId: string, text: string) =>
    request<Turn>("POST", `${agentPath(id)}/playground/${enc(conversationId)}/messages`, token, {
      client_message_id: clientMessageId,
      text,
    }),
  decidePlaygroundConsent: (token: string, id: string, conversationId: string, choice: ConsentChoice) =>
    request<Consent>("POST", `${agentPath(id)}/playground/${enc(conversationId)}/consent`, token, choice),
};
