import { useEffect, useRef, useState } from "react";
import type {
  AIChatImage,
  AIChatResponse,
  AIStatus,
} from "../../../../../packages/contracts/api/contracts";
import {
  BusinessClient,
  BusinessError,
} from "../../shared/api/business-client";
import type { RequestDiagnostic } from "../../shared/components/RequestDiagnostics";
import { explain } from "../../shared/api/mock-service";
import type { Skill } from "../skill-map/skill-graph";

export type AssistantMessage = {
  role: "user" | "assistant";
  text: string;
  imageName?: string;
  result?: AIChatResponse;
  mock?: boolean;
  contextTitle?: string;
};

const unavailable: AIStatus = {
  enabled: false,
  text_ready: false,
  vision_ready: false,
  search_ready: false,
  text_model: "glm-4.5-air",
  vision_model: "glm-4.6v",
  search_depth: "basic",
};

export default function useAIChat(p: {
  open: boolean;
  cloud: boolean;
  owner: string;
  goalId: string;
  selected: Skill;
  style: string;
}) {
  const [api] = useState(() => new BusinessClient());
  const [status, setStatus] = useState<AIStatus>(unavailable);
  const [checking, setChecking] = useState(false);
  const [statusFailed, setStatusFailed] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [diagnostic, setDiagnostic] = useState<RequestDiagnostic | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [cooldown, setCooldown] = useState(0);
  const started = useRef(0),
    retryUntil = useRef(0);
  const [message, setMessage] = useState("");
  const [messages, setMessages] = useState<AssistantMessage[]>([]);
  const [image, setImage] = useState<AIChatImage | null>(null);
  const [useSearch, setUseSearch] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const epoch = useRef(0),
    locked = useRef(false),
    request = useRef<AbortController | null>(null);
  const key = `${p.cloud}:${p.owner}:${p.goalId}`;
  const contextKey = `${key}:${p.selected.id}`;
  const currentKey = useRef(contextKey);
  currentKey.current = contextKey;
  const mode: "live" | "unavailable" | "mock" = statusFailed
    ? "unavailable"
    : status.text_ready
      ? "live"
      : p.cloud
        ? "unavailable"
        : "mock";

  useEffect(() => {
    epoch.current++;
    request.current?.abort();
    request.current = null;
    locked.current = false;
    setBusy(false);
    setMessage("");
    setMessages([]);
    setImage(null);
    setUseSearch(false);
    setError("");
    setDiagnostic(null);
    setCooldown(0);
    retryUntil.current = 0;
    setElapsed(0);
  }, [key]);
  useEffect(() => {
    // A node selection changes the current request context, not the conversation.
    // Cancel late work but keep the user's draft, attachment and prior messages.
    epoch.current++;
    request.current?.abort();
    request.current = null;
    locked.current = false;
    setBusy(false);
    setUseSearch(false);
    setError("");
    setDiagnostic(null);
    setElapsed(0);
  }, [contextKey]);
  useEffect(
    () => () => {
      epoch.current++;
      request.current?.abort();
    },
    [],
  );
  useEffect(() => {
    let active = true;
    setChecking(true);
    api
      .read<AIStatus>("/ai/status")
      .then((result) => {
        if (active) {
          setStatus(result);
          setStatusFailed(false);
        }
      })
      .catch(() => {
        if (active) {
          setStatus(unavailable);
          setStatusFailed(true);
        }
      })
      .finally(() => {
        if (active) setChecking(false);
      });
    return () => {
      active = false;
    };
  }, [api, p.open, refresh]);
  useEffect(() => {
    if (!busy && !cooldown) return;
    const timer = setInterval(() => {
      if (busy) setElapsed(Math.floor((Date.now() - started.current) / 1000));
      setCooldown(
        Math.max(0, Math.ceil((retryUntil.current - Date.now()) / 1000)),
      );
    }, 500);
    return () => clearInterval(timer);
  }, [busy, cooldown > 0]);
  useEffect(() => {
    if (!status.search_ready) setUseSearch(false);
  }, [status.search_ready]);

  const attach = async (file: File) => {
    const ticket = epoch.current;
    try {
      if (!status.vision_ready || busy)
        throw new Error("图片识别服务尚未配置或正在处理请求");
      if (
        !["image/png", "image/jpeg", "image/webp"].includes(file.type) ||
        file.size > 8_000_000
      )
        throw new Error("请上传不超过 8 MB 的 PNG、JPEG 或 WebP 图片");
      const bitmap = await createImageBitmap(file);
      try {
        const scale = Math.min(1, 1600 / Math.max(bitmap.width, bitmap.height));
        const canvas = document.createElement("canvas");
        canvas.width = Math.max(1, Math.round(bitmap.width * scale));
        canvas.height = Math.max(1, Math.round(bitmap.height * scale));
        const ctx = canvas.getContext("2d");
        if (!ctx) throw new Error("无法读取图片，请重试");
        ctx.fillStyle = "#fff";
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
        const data_url = canvas.toDataURL("image/jpeg", 0.88);
        if (data_url.length > 2_666_700)
          throw new Error("压缩后的图片仍超过 2 MB，请裁剪后重试");
        if (ticket === epoch.current) {
          setImage({ name: file.name.slice(0, 200), data_url });
          setError("");
        }
      } finally {
        bitmap.close();
      }
    } catch (e) {
      if (ticket === epoch.current)
        setError(e instanceof Error ? e.message : "图片读取失败");
    }
  };
  const send = async () => {
    const text = message.trim();
    if (
      (!text && !image) ||
      locked.current ||
      checking ||
      Date.now() < retryUntil.current
    )
      return;
    if (mode === "unavailable") {
      setError("AI 尚未配置，请填写本地后端密钥并重启服务");
      return;
    }
    const ticket = epoch.current,
      sentContextKey = contextKey,
      attached = image,
      searchThisTurn = mode === "live" && status.search_ready && useSearch;
    locked.current = true;
    setBusy(true);
    setError("");
    setDiagnostic(null);
    started.current = Date.now();
    setElapsed(0);
    // Search consent is consumed by this attempt, including failure/cancellation.
    // A manual retry or the next question needs a fresh explicit opt-in.
    setUseSearch(false);
    const controller = new AbortController();
    request.current = controller;
    try {
      let assistant: AssistantMessage;
      if (mode === "live") {
        const result = await api.assist(
          {
            message: text,
            history: messages.slice(-10).map((m) => ({
              role: m.role,
              content: (
                (m.contextTitle ? `[讨论节点：${m.contextTitle}]\n` : "") +
                (m.text || "用户上传了一张图片")
              ).slice(0, 3000),
            })),
            images: attached ? [attached] : [],
            use_search: searchThisTurn,
            search_query: null,
            explanation_preference: p.style.slice(0, 500),
            goal_id: p.cloud && p.goalId ? p.goalId : null,
            node_id:
              p.cloud && p.goalId && p.selected.id ? p.selected.id : null,
            context: p.cloud
              ? null
              : {
                  topic: p.selected.title.slice(0, 300),
                  description: p.selected.description.slice(0, 2000),
                },
          },
          controller.signal,
        );
        assistant = {
          role: "assistant",
          text: result.answer,
          result,
          contextTitle: p.selected.title,
        };
      } else {
        assistant = {
          role: "assistant",
          text: await explain(p.selected, text, p.style),
          mock: true,
          contextTitle: p.selected.title,
        };
      }
      if (ticket !== epoch.current || currentKey.current !== sentContextKey)
        return;
      setMessages((old) => [
        ...old,
        {
          role: "user",
          text,
          imageName: attached?.name,
          contextTitle: p.selected.title,
        },
        assistant,
      ]);
      setMessage((old) => (old.trim() === text ? "" : old));
      setImage((old) => (old === attached ? null : old));
    } catch (e) {
      if (ticket === epoch.current && currentKey.current === sentContextKey) {
        setError(e instanceof Error ? e.message : "AI 请求失败，请重试");
        setDiagnostic(
          e instanceof BusinessError
            ? { detail: e.detail, transport: e.transport }
            : { detail: null },
        );
        const delay =
          e instanceof BusinessError
            ? e.detail?.retry_after_seconds
            : undefined;
        if (typeof delay === "number" && Number.isFinite(delay) && delay > 0) {
          const seconds = Math.min(300, Math.ceil(delay));
          retryUntil.current = Date.now() + seconds * 1000;
          setCooldown(seconds);
        }
      }
      // Draft and attachment remain available for an explicit retry.
    } finally {
      if (ticket === epoch.current) {
        setBusy(false);
        locked.current = false;
        request.current = null;
      }
    }
  };
  const cancel = () => {
    if (!locked.current) return;
    epoch.current++;
    request.current?.abort();
    request.current = null;
    locked.current = false;
    setBusy(false);
    setError("已停止请求，输入和图片已保留。");
    setDiagnostic({ detail: null, transport: "cancelled" });
  };
  return {
    mode,
    status,
    message,
    setMessage,
    messages,
    image,
    clearImage: () => setImage(null),
    attach,
    useSearch,
    setUseSearch,
    busy: busy || checking,
    canCancel: busy,
    cancel,
    error,
    diagnostic,
    elapsed,
    cooldown,
    statusFailed,
    refreshStatus: () => {
      setRefresh((v) => v + 1);
      setError("");
      setDiagnostic(null);
    },
    send,
  };
}
