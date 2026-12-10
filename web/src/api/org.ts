import { request } from "./http";
import type { ConsentStatus } from "./public";

export type StaffKind = "admin" | "analyst" | "service";

export type Me = {
  name: string;
  kind: StaffKind;
  org: { id: string; slug: string; name: string };
  permissions: string[];
};

export type AgentSummary = { id: string; slug: string; name: string; live_version: number | null };

export type KnowledgeSourceSummary = {
  id: string;
  slug: string;
  name: string;
  document_count: number;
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
