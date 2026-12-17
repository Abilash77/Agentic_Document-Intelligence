import { getStoredApiKey } from "./session";
import type {
  DocumentRecord,
  DocumentUploadResult,
  GraphResponse,
  JobEvent,
  ProviderSettingsPayload,
  SessionStatusPayload,
} from "./types";

export function getApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_URL?.trim();
  if (configured) {
    return configured.replace(/\/$/, "");
  }
  if (typeof window !== "undefined") {
    // In local `next dev` mode, route port 3000 requests directly to FastAPI on 8000;
    // in Docker/Nginx static export (`NODE_ENV === 'production'`), use same-origin `/api/...`.
    if (process.env.NODE_ENV === "development" && window.location.port === "3000") {
      return `http://${window.location.hostname || "127.0.0.1"}:8000`;
    }
    return window.location.origin.replace(/\/$/, "");
  }
  return "http://127.0.0.1:8000";
}

function buildHeaders(extra?: Record<string, string>): Record<string, string> {
  const headers: Record<string, string> = { ...(extra ?? {}) };
  const apiKey = getStoredApiKey();
  if (apiKey) {
    headers["X-API-Key"] = apiKey;
  }
  return headers;
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${getApiBaseUrl()}${path}`;
  const res = await fetch(url, {
    ...init,
    headers: buildHeaders(init?.headers as Record<string, string> | undefined),
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const errJson = (await res.json()) as { detail?: string };
      if (errJson?.detail) detail = typeof errJson.detail === "string" ? errJson.detail : JSON.stringify(errJson.detail);
    } catch {
      // keep default
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export async function checkHealth(): Promise<boolean> {
  try {
    const res = await apiFetch<{ ok: boolean }>("/health");
    return Boolean(res.ok);
  } catch {
    return false;
  }
}

export async function fetchSessionStatus(sessionId: string): Promise<SessionStatusPayload> {
  return apiFetch<SessionStatusPayload>(`/api/v1/session-status?session_id=${encodeURIComponent(sessionId)}`);
}

export async function fetchGraph(sessionId: string): Promise<GraphResponse> {
  return apiFetch<GraphResponse>(`/api/v1/graph?session_id=${encodeURIComponent(sessionId)}`);
}

export async function startDemoHydrateJob(sessionId: string): Promise<{ job_id: string }> {
  return apiFetch<{ job_id: string }>(`/api/v1/demo-hydrate/jobs?session_id=${encodeURIComponent(sessionId)}`, {
    method: "POST",
  });
}

export async function listDocuments(sessionId: string): Promise<DocumentRecord[]> {
  return apiFetch<DocumentRecord[]>(`/api/v1/documents?session_id=${encodeURIComponent(sessionId)}`);
}

export async function uploadDocumentFile(
  sessionId: string,
  file: File,
  asyncProcess: boolean
): Promise<DocumentUploadResult> {
  const form = new FormData();
  form.append("file", file);
  const url = `${getApiBaseUrl()}/api/v1/documents/upload?session_id=${encodeURIComponent(sessionId)}&async_process=${asyncProcess ? "true" : "false"}`;
  const res = await fetch(url, {
    method: "POST",
    body: form,
    headers: buildHeaders(),
  });
  if (!res.ok) {
    let detail = `Upload failed (${res.status})`;
    try {
      const errJson = (await res.json()) as { detail?: string };
      if (errJson?.detail) detail = errJson.detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return (await res.json()) as DocumentUploadResult;
}

export async function deleteDocumentById(sessionId: string, documentId: string): Promise<{ success: boolean }> {
  return apiFetch<{ success: boolean }>(
    `/api/v1/documents/${encodeURIComponent(documentId)}?session_id=${encodeURIComponent(sessionId)}`,
    { method: "DELETE" }
  );
}

export async function reindexDocumentById(
  sessionId: string,
  documentId: string
): Promise<{ success: boolean; upserted_vectors: number }> {
  return apiFetch<{ success: boolean; upserted_vectors: number }>(
    `/api/v1/documents/${encodeURIComponent(documentId)}/reindex?session_id=${encodeURIComponent(sessionId)}`,
    { method: "POST" }
  );
}

export async function startChatJob(
  sessionId: string,
  query: string,
  conversationHistory: Array<{
    turn_id: string;
    user_query: string;
    resolved_query: string;
    answer_summary: string;
    sources_used: string[];
  }>
): Promise<{ job_id: string }> {
  return apiFetch<{ job_id: string }>(`/api/v1/chat/jobs?session_id=${encodeURIComponent(sessionId)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query, conversation_history: conversationHistory }),
  });
}

export interface JobPollResponse {
  success: boolean;
  job_id: string;
  kind?: string;
  status: string;
  progress: number;
  attempts: number;
  events: JobEvent[];
  next_after: number;
  result?: Record<string, unknown> | null;
  error?: string | null;
}

export async function pollJobStatus(jobId: string, after = 0): Promise<JobPollResponse> {
  return apiFetch<JobPollResponse>(`/api/v1/jobs/${encodeURIComponent(jobId)}?after=${after}`);
}

export async function fetchProviderSettings(): Promise<ProviderSettingsPayload> {
  return apiFetch<ProviderSettingsPayload>("/api/v1/providers");
}

export async function saveProviderSettings(
  updates: Partial<{
    llm_provider: string;
    embedding_provider: string;
    vector_store: string;
    ollama_base_url: string;
    ollama_chat_model: string;
    ollama_embed_model: string;
    openai_pipeline_model: string;
    openai_answer_model: string;
  }>
): Promise<ProviderSettingsPayload> {
  return apiFetch<ProviderSettingsPayload>("/api/v1/providers", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(updates),
  });
}

export function subscribeToJobStream(
  jobId: string,
  handlers: {
    onTelemetry: (event: JobEvent) => void;
    onComplete: (result: Record<string, unknown>) => void;
    onError: (message: string) => void;
  }
): () => void {
  const apiKey = getStoredApiKey();
  const baseUrl = getApiBaseUrl();

  // EventSource cannot send custom headers when ADI_API_KEY is active; fall back to polling if key set
  if (apiKey || typeof EventSource === "undefined") {
    let active = true;
    let after = 0;
    const pollLoop = async () => {
      while (active) {
        try {
          const st = await pollJobStatus(jobId, after);
          for (const ev of st.events || []) {
            handlers.onTelemetry(ev);
          }
          after = st.next_after ?? after;
          if (st.status === "completed") {
            handlers.onComplete((st.result ?? {}) as Record<string, unknown>);
            return;
          }
          if (st.status === "failed") {
            handlers.onError(st.error || "Job failed");
            return;
          }
        } catch (err) {
          handlers.onError(err instanceof Error ? err.message : "Polling failed");
          return;
        }
        await new Promise((r) => setTimeout(r, 250));
      }
    };
    void pollLoop();
    return () => {
      active = false;
    };
  }

  let closed = false;
  let fallbackTimer: ReturnType<typeof setTimeout> | null = null;
  let receivedEvents = 0;
  const es = new EventSource(`${baseUrl}/api/v1/jobs/${encodeURIComponent(jobId)}/stream`);

  es.addEventListener("telemetry", (ev) => {
    try {
      const parsed = JSON.parse((ev as MessageEvent).data) as JobEvent;
      receivedEvents += 1;
      handlers.onTelemetry(parsed);
    } catch {
      // ignore malformed telemetry frame
    }
  });

  es.addEventListener("complete", (ev) => {
    closed = true;
    es.close();
    try {
      handlers.onComplete(JSON.parse((ev as MessageEvent).data) as Record<string, unknown>);
    } catch {
      handlers.onComplete({});
    }
  });

  es.addEventListener("error", (ev) => {
    if (closed) return;
    const data = (ev as MessageEvent)?.data;
    if (data) {
      closed = true;
      es.close();
      try {
        const parsed = JSON.parse(data) as { error?: string };
        handlers.onError(parsed.error || "Stream error");
      } catch {
        handlers.onError("Stream error");
      }
      return;
    }

    // Native network drop: fall back to polling once
    closed = true;
    es.close();
    fallbackTimer = setTimeout(async () => {
      let after = receivedEvents;
      for (let i = 0; i < 120; i++) {
        try {
          const st = await pollJobStatus(jobId, after);
          for (const item of st.events || []) handlers.onTelemetry(item);
          after = st.next_after ?? after;
          if (st.status === "completed") {
            handlers.onComplete((st.result ?? {}) as Record<string, unknown>);
            return;
          }
          if (st.status === "failed") {
            handlers.onError(st.error || "Job failed");
            return;
          }
        } catch (err) {
          handlers.onError(err instanceof Error ? err.message : "Job tracking failed");
          return;
        }
        await new Promise((r) => setTimeout(r, 300));
      }
      handlers.onError("Job timed out");
    }, 150);
  });

  return () => {
    closed = true;
    if (fallbackTimer) clearTimeout(fallbackTimer);
    es.close();
  };
}
