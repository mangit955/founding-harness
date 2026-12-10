import { request } from "./http";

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
  created_at: string;
};

export const orgApi = {
  me: (token: string) => request<Me>("GET", "/org/me", token),
  agents: (token: string) => request<AgentSummary[]>("GET", "/org/agents", token),
  knowledgeSources: (token: string) =>
    request<KnowledgeSourceSummary[]>("GET", "/org/knowledge-sources", token),
  conversations: (token: string) =>
    request<ConversationSummary[]>("GET", "/org/conversations", token),
};
