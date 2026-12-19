// Client for the local Indexa server that serves this page (or, in `npm run dev`,
// the one /api/* is proxied to).

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

const UNREACHABLE = "Couldn't reach Indexa. Is `indexa` still running in your terminal?";

type Method = "GET" | "POST" | "DELETE";

/**
 * Calls /api{path}. With a body (or a non-GET method) it sends the X-Indexa
 * header, which the server requires for anything that changes state: other
 * websites open in the browser can't add it.
 */
export async function api<T>(path: string, body?: unknown, method?: Method): Promise<T> {
  const verb: Method = method ?? (body === undefined ? "GET" : "POST");
  const headers: Record<string, string> = {};
  if (verb !== "GET") headers["x-indexa"] = "1";
  if (body !== undefined) headers["content-type"] = "application/json";

  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method: verb,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(UNREACHABLE, 0);
  }

  const type = response.headers.get("content-type") ?? "";
  if (!response.ok) {
    if (!type.includes("application/json")) {
      // The dev proxy answers 500 with an HTML page when Indexa isn't running.
      throw new ApiError(response.status >= 500 ? UNREACHABLE : `Request failed (${response.status}).`, response.status);
    }
    const data = await response.json().catch(() => null);
    const detail = data?.detail;
    const message =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((d: { msg?: string }) => d.msg).filter(Boolean).join("; ")
          : `Request failed (${response.status}).`;
    throw new ApiError(message, response.status);
  }
  return (type.includes("application/json") ? response.json() : response.text()) as Promise<T>;
}

export type Status = {
  version: string;
  allow_private: boolean;
  default_max_pages: number;
  max_pages_limit: number;
  pagespeed_connected: boolean;
};
