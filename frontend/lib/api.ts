import type { Application, Credentials } from "./types";

export class ApiFailure extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly requestId: string,
  ) {
    super(message);
  }
}

export function authorization(token: string): string {
  return `Bearer ${token}`;
}

export async function login(apiUrl: string, credentials: Credentials): Promise<string> {
  const response = await fetch(`${apiUrl}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(credentials),
  });
  if (!response.ok) throw new ApiFailure("No fue posible iniciar sesión.", response.status, response.headers.get("x-request-id") ?? "sin request ID");
  return ((await response.json()) as { access_token: string }).access_token;
}

export async function request<T>(
  apiUrl: string,
  path: string,
  token: string,
  init: RequestInit = {},
): Promise<T> {
  const response = await fetch(`${apiUrl}${path}`, {
    ...init,
    headers: {
      Authorization: authorization(token),
      ...init.headers,
    },
  });
  const requestId = response.headers.get("x-request-id") ?? "sin request ID";
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as null | { message?: string };
    throw new ApiFailure(body?.message ?? "No fue posible completar la solicitud.", response.status, requestId);
  }
  return (await response.json()) as T;
}

export function listApplications(apiUrl: string, token: string) {
  return request<Application[]>(apiUrl, "/panel/postulaciones", token);
}
