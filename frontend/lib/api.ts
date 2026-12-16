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

export function authorization(credentials: Credentials): string {
  return `Basic ${btoa(`${credentials.username}:${credentials.password}`)}`;
}

export async function request<T>(
  apiUrl: string,
  path: string,
  credentials: Credentials,
  init: RequestInit = {},
): Promise<T> {
  const response = await fetch(`${apiUrl}${path}`, {
    ...init,
    headers: {
      Authorization: authorization(credentials),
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

export function listApplications(apiUrl: string, credentials: Credentials) {
  return request<Application[]>(apiUrl, "/panel/postulaciones", credentials);
}
