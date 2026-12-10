// Typed client for the public chat API (backend: founding/api/routers/public_chat.py).
// The types mirror the API's response models; keep them in step when those change.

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

/** An HTTP error from the API, or `status: 0` when the request never got an answer. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string | null,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(method: string, path: string, token?: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";

  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, null, "Can't reach the server. Check your connection.");
  }
  if (response.ok) return (await response.json()) as T;

  // FastAPI errors look like {"detail": "text"} or {"detail": {"code", "message"}}.
  const detail = (await response.json().catch(() => null))?.detail;
  if (detail && typeof detail === "object" && "message" in detail) {
    throw new ApiError(response.status, detail.code ?? null, String(detail.message));
  }
  throw new ApiError(response.status, null, typeof detail === "string" ? detail : response.statusText);
}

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
