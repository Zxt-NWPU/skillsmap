import type {
  AuthSession,
  ApiError,
  AIChatRequest,
  AIChatResponse,
  ExecutionTrace,
} from "../../../../../packages/contracts/api/contracts";
export class BusinessError extends Error {
  constructor(
    public readonly detail: ApiError | null,
    message: string,
    public readonly transport?:
      "network" | "timeout" | "cancelled" | "invalid_output",
    public readonly httpStatus?: number,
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
  async assist(payload: AIChatRequest, signal?: AbortSignal, onExecution?: (value: ExecutionTrace) => void) {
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
      onExecution,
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
    onExecution?: (value: ExecutionTrace) => void,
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
          ...(onExecution ? { Accept: "text/event-stream" } : {}),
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
    if (onExecution && response.ok && response.headers.get("Content-Type")?.includes("text/event-stream"))
      return this.readAssistStream(response, effectiveSignal, onExecution) as Promise<T>;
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
        undefined,
        response.status,
      );
    return data as T;
  }

  private async readAssistStream(response: Response, signal: AbortSignal,
    onExecution: (value: ExecutionTrace) => void): Promise<AIChatResponse> {
    const reader = response.body?.getReader();
    if (!reader) throw new BusinessError(null, "服务器返回了无效响应，请重试", "invalid_output");
    const decoder = new TextDecoder();
    let buffer = "", event = "message", data: string[] = [];
    const invalid = () => new BusinessError(null, "回复连接已中断，请重新提问", "invalid_output");
    const dispatch = (): AIChatResponse | undefined => {
      if (!data.length) { event = "message"; return; }
      let value;
      try { value = JSON.parse(data.join("\n")); } catch { throw invalid(); }
      const kind = event; event = "message"; data = [];
      if (kind === "execution") {
        if (!value || !Array.isArray(value.steps)) throw invalid();
        if (!signal.aborted) onExecution(value as ExecutionTrace);
      } else if (kind === "error") {
        throw new BusinessError(value?.code ? value : null, value?.message || "服务暂时不可用");
      } else if (kind === "result") {
        if (typeof value?.answer !== "string" || !Array.isArray(value.sources) || !Array.isArray(value.warnings)) throw invalid();
        return value as AIChatResponse;
      }
    };
    try {
      while (true) {
        const { done, value } = await reader.read();
        if (signal.aborted) throw signal.reason;
        buffer += decoder.decode(value, { stream: !done });
        let end;
        while ((end = buffer.indexOf("\n")) >= 0) {
          const line = buffer.slice(0, end).replace(/\r$/, ""); buffer = buffer.slice(end + 1);
          if (!line) { const result = dispatch(); if (result) return result; }
          else if (line.startsWith("event:")) event = line.slice(6).trim();
          else if (line.startsWith("data:")) data.push(line.slice(5).replace(/^ /, ""));
        }
        if (done) throw invalid();
      }
    } catch (error) {
      if (signal.aborted) {
        const timeout = signal.reason?.name === "TimeoutError";
        throw new BusinessError(null, timeout ? "请求超时，输入已保留" : "已停止请求", timeout ? "timeout" : "cancelled");
      }
      if (error instanceof BusinessError) throw error;
      throw new BusinessError(null, "回复连接已中断，请重新提问", "network");
    } finally {
      await reader.cancel().catch(() => {});
      reader.releaseLock();
    }
  }
}
