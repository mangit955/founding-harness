import { request } from "./http";

export type Citation = { ref: string; title: string; heading: string };

export type Message = {
  role: "user" | "assistant";
  content: string;
  citations: Citation[];
  intent: string | null;
  grounding: string | null;
  requests_consent: boolean;
};

export type Turn = { turn_id: string; status: string; reply: Message };

const enc = encodeURIComponent;

export const publicApi = {
  visitorToken: (org: string, agent: string) =>
    request<{ token: string; agent_name: string }>(
      "POST",
      `/public/orgs/${enc(org)}/agents/${enc(agent)}/visitor-token`,
    ),
  startConversation: (token: string) =>
    request<{ id: string }>("POST", "/public/conversations", token),
  messages: (token: string, conversationId: string) =>
    request<Message[]>("GET", `/public/conversations/${enc(conversationId)}/messages`, token),
  send: (token: string, conversationId: string, clientMessageId: string, text: string) =>
    request<Turn>("POST", `/public/conversations/${enc(conversationId)}/messages`, token, {
      client_message_id: clientMessageId,
      text,
    }),
};
