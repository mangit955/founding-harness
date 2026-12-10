export const NO_RESPONSE = 0;

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string | null,
    message: string,
  ) {
    super(message);
  }
}

export async function request<T>(method: string, path: string, token?: string, body?: unknown): Promise<T> {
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
    throw new ApiError(NO_RESPONSE, null, "Can't reach the server. Check your connection.");
  }
  if (response.ok) return (await response.json()) as T;

  const detail = (await response.json().catch(() => null))?.detail;
  if (detail && typeof detail === "object" && "message" in detail) {
    throw new ApiError(response.status, detail.code ?? null, String(detail.message));
  }
  throw new ApiError(response.status, null, typeof detail === "string" ? detail : response.statusText);
}
