// Client for the indexa Python API, reached through the /api rewrite in next.config.ts.

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

const UNREACHABLE =
  "Couldn't reach the indexa API. If you're running this locally, start it with `indexa serve`.";

export async function api<T>(path: string, body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method: body === undefined ? "GET" : "POST",
      headers: body === undefined ? undefined : { "content-type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(UNREACHABLE, 0);
  }

  const type = response.headers.get("content-type") ?? "";
  if (!response.ok) {
    if (!type.includes("application/json")) {
      // The Next.js proxy answers 500 with an HTML/text page when the API is down.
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
