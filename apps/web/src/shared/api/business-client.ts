import type {
  AuthSession,
  ApiError,
  AIChatRequest,
  AIChatResponse,
} from "../../../../../packages/contracts/api/contracts";
export class BusinessError extends Error {
  constructor(
    public readonly detail: ApiError | null,
    message: string,
    public readonly transport?:
      "network" | "timeout" | "cancelled" | "invalid_output",
  ) {
    super(message);
  }
}
/** Cookies stay HttpOnly; only CSRF tokens and pending request keys are held in memory. */
export class BusinessClient {
  private csrf = "";
  private pending = new Map<string, { key: string; body: unknown }>();
  private operation = "";
  beginOperation(id: string) {
    if (id !== this.operation) this.pending.clear();
    this.operation = id;
  }
  completeOperation() {
    this.pending.clear();
  }
  async session() {
    const result = await this.read<AuthSession>("/auth/session");
    this.csrf = result.csrf_token;
    return result;
  }
  async auth(
    action: "register" | "login" | "logout",
    credentials?: { username: string; password: string },
  ) {
    const result = await this.request<AuthSession>(
      "/auth/" + action,
      "POST",
      credentials ?? {},
    );
    this.pending.clear();
    if (action === "logout") return this.session();
    this.csrf = result.csrf_token;
    return result;
  }
  read<T>(path: string, signal?: AbortSignal) {
    return this.request<T>(path, "GET", undefined, undefined, signal);
  }
  agentMessage<T>(
    conversationId: string,
    payload: unknown,
    key: string,
    signal: AbortSignal,
  ) {
    return this.request<T>(
      `/agent-conversations/${conversationId}/messages`,
      "POST",
      payload,
      key,
      AbortSignal.any([signal, AbortSignal.timeout(150000)]),
    );
  }
  async assist(payload: AIChatRequest, signal?: AbortSignal) {
    // Refresh CSRF after an account switch; no model key ever reaches this client.
    if (signal?.aborted)
      throw new BusinessError(null, "已停止请求", "cancelled");
    const session = await this.request<AuthSession>(
      "/auth/session",
      "GET",
      undefined,
      undefined,
      signal
        ? AbortSignal.any([signal, AbortSignal.timeout(15000)])
        : undefined,
    );
    this.csrf = session.csrf_token;
    if (signal?.aborted)
      throw new BusinessError(null, "已停止请求", "cancelled");
    return this.request<AIChatResponse>(
      "/ai/chat",
      "POST",
      payload,
      undefined,
      signal
        ? AbortSignal.any([signal, AbortSignal.timeout(150000)])
        : AbortSignal.timeout(150000),
    );
  }
  async write<T>(path: string, body: unknown, method = "POST") {
    const fingerprint = method + path;
    const pending = this.pending.get(fingerprint) ?? {
      key: crypto.randomUUID(),
      body: structuredClone(body),
    };
    this.pending.set(fingerprint, pending);
    const result = await this.request<T>(
      path,
      method,
      pending.body,
      pending.key,
    );
    return result;
  }
  private async request<T>(
    path: string,
    method: string,
    body?: unknown,
    key?: string,
    signal?: AbortSignal,
  ): Promise<T> {
    let response: Response;
    const inferencePath = path.startsWith("/goal-conversations") || path.startsWith("/agent-conversations");
    const effectiveSignal = signal ?? AbortSignal.timeout(inferencePath ? 30000 : 15000);
    try {
      response = await fetch("/api/v1" + path, {
        method,
        credentials: "same-origin",
        signal: effectiveSignal,
        headers: {
          ...(body !== undefined
            ? { "Content-Type": "application/json", "X-CSRF-Token": this.csrf }
            : {}),
          ...(key ? { "Idempotency-Key": key } : {}),
        },
        body: body !== undefined ? JSON.stringify(body) : undefined,
      });
    } catch {
      if (effectiveSignal.aborted) {
        const timedOut = effectiveSignal.reason?.name === "TimeoutError";
        throw new BusinessError(
          null,
          timedOut ? "请求超时，输入已保留" : "已停止请求",
          timedOut ? "timeout" : "cancelled",
        );
      }
      throw new BusinessError(null, "服务器暂时无法连接，请重试", "network");
    }
    const data = await response.json().catch(() => null);
    if (effectiveSignal.aborted) {
      const timedOut = effectiveSignal.reason?.name === "TimeoutError";
      throw new BusinessError(
        null,
        timedOut ? "请求超时，输入已保留" : "已停止请求",
        timedOut ? "timeout" : "cancelled",
      );
    }
    if (response.ok && data === null)
      throw new BusinessError(
        null,
        "服务器返回了无效响应，请重试",
        "invalid_output",
      );
    if (!response.ok)
      throw new BusinessError(
        data?.code ? data : null,
        data?.message ?? "服务暂时不可用",
      );
    return data as T;
  }
}
