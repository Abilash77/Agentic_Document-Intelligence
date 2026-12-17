"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Activity, Bot, Database, FileText, Network, Settings } from "lucide-react";
import { ActivityMonitorPanel } from "@/components/ActivityMonitorPanel";
import { ChatWorkspace } from "@/components/ChatWorkspace";
import { DocumentsPanel } from "@/components/DocumentsPanel";
import { KnowledgeGraphPanel } from "@/components/KnowledgeGraphPanel";
import { ProviderSettingsPanel } from "@/components/ProviderSettingsPanel";
import {
  checkHealth,
  deleteDocumentById,
  fetchGraph,
  fetchProviderSettings,
  fetchSessionStatus,
  listDocuments,
  reindexDocumentById,
  saveProviderSettings,
  startChatJob,
  startDemoHydrateJob,
  subscribeToJobStream,
  uploadDocumentFile,
} from "@/lib/api";
import { getOrCreateSessionId } from "@/lib/session";
import type {
  ChatMessage,
  CitationItem,
  DemoCorpusInfo,
  DocumentRecord,
  EvaluationMetrics,
  GraphResponse,
  GuardrailInfo,
  JobEvent,
  JobTracker,
  ProviderSettingsPayload,
} from "@/lib/types";

type TabId = "chat" | "documents" | "graph" | "monitor" | "providers";

export default function HomePage() {
  const [sessionId, setSessionId] = useState("session-init");
  const [activeTab, setActiveTab] = useState<TabId>("chat");
  const [backendHealthy, setBackendHealthy] = useState<boolean | null>(null);
  const [questionsRemaining, setQuestionsRemaining] = useState(50);
  const [demoCorpus, setDemoCorpus] = useState<DemoCorpusInfo | null>(null);
  const [documents, setDocuments] = useState<DocumentRecord[]>([]);
  const [graph, setGraph] = useState<GraphResponse>({ nodes: [], edges: [] });
  const [providerSettings, setProviderSettings] = useState<ProviderSettingsPayload | null>(null);

  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [isProcessingChat, setIsProcessingChat] = useState(false);
  const [isHydrating, setIsHydrating] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [uploadNotice, setUploadNotice] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [isSavingProviders, setIsSavingProviders] = useState(false);
  const [providerNotice, setProviderNotice] = useState<string | null>(null);

  const [events, setEvents] = useState<JobEvent[]>([]);
  const [jobs, setJobs] = useState<JobTracker[]>([]);

  const refreshAll = useCallback(async (sid: string) => {
    const ok = await checkHealth();
    setBackendHealthy(ok);
    if (!ok) return;

    try {
      const [statusRes, docsRes, graphRes, provRes] = await Promise.all([
        fetchSessionStatus(sid),
        listDocuments(sid),
        fetchGraph(sid),
        fetchProviderSettings(),
      ]);
      setQuestionsRemaining(statusRes.questions_remaining);
      setDemoCorpus(statusRes.demo_corpus ?? null);
      setDocuments(docsRes);
      setGraph(graphRes);
      setProviderSettings(provRes);
    } catch {
      // keep existing state on transient reload
    }
  }, []);

  useEffect(() => {
    const sid = getOrCreateSessionId();
    setSessionId(sid);
    void refreshAll(sid);
  }, [refreshAll]);

  const trackJob = useCallback(
    (
      jobId: string,
      kind: string,
      label: string,
      onDone?: (result: Record<string, unknown>) => void,
      onFail?: (err: string) => void
    ) => {
      setJobs((prev) => [
        { job_id: jobId, kind, status: "running", progress: 5, attempts: 1, events: [], label },
        ...prev.slice(0, 19),
      ]);

      subscribeToJobStream(jobId, {
        onTelemetry: (ev) => {
          setEvents((prev) => [...prev.slice(-199), ev]);
          setJobs((prev) =>
            prev.map((j) =>
              j.job_id === jobId
                ? {
                    ...j,
                    progress: typeof ev.progress === "number" ? ev.progress : j.progress,
                    events: [...j.events, ev],
                  }
                : j
            )
          );
        },
        onComplete: (result) => {
          setJobs((prev) =>
            prev.map((j) => (j.job_id === jobId ? { ...j, status: "completed", progress: 100 } : j))
          );
          onDone?.(result);
        },
        onError: (msg) => {
          setJobs((prev) =>
            prev.map((j) => (j.job_id === jobId ? { ...j, status: "failed", error: msg } : j))
          );
          onFail?.(msg);
        },
      });
    },
    []
  );

  const handleHydrateDemo = async () => {
    if (isHydrating) return;
    setIsHydrating(true);
    try {
      const { job_id } = await startDemoHydrateJob(sessionId);
      trackJob(
        job_id,
        "demo_hydrate",
        "ApexNova Demo Hydration",
        () => {
          setIsHydrating(false);
          void refreshAll(sessionId);
        },
        () => {
          setIsHydrating(false);
        }
      );
    } catch {
      setIsHydrating(false);
    }
  };

  const handleSendQuery = async (query: string) => {
    const userMsg: ChatMessage = {
      id: `u_${Date.now()}`,
      role: "user",
      content: query,
    };
    const nextMessages = [...messages, userMsg];
    setMessages(nextMessages);
    setIsProcessingChat(true);

    const historyTurns: Array<{
      turn_id: string;
      user_query: string;
      resolved_query: string;
      answer_summary: string;
      sources_used: string[];
    }> = [];
    for (let i = 0; i < messages.length - 1; i += 2) {
      const u = messages[i];
      const a = messages[i + 1];
      if (u?.role === "user" && a?.role === "assistant") {
        historyTurns.push({
          turn_id: a.id,
          user_query: u.content,
          resolved_query: a.resolved_query || u.content,
          answer_summary: a.content.slice(0, 500),
          sources_used: a.sources_used || [],
        });
      }
    }

    try {
      const { job_id } = await startChatJob(sessionId, query, historyTurns.slice(-10));
      trackJob(
        job_id,
        "chat",
        `Query: ${query.slice(0, 42)}`,
        (res) => {
          setIsProcessingChat(false);
          const assistantMsg: ChatMessage = {
            id: `a_${Date.now()}`,
            role: "assistant",
            content: String(res.answer ?? "No response returned."),
            citations: (res.citations as CitationItem[] | undefined) ?? [],
            evaluation: res.evaluation as EvaluationMetrics | undefined,
            sources_used: (res.sources_used as string[] | undefined) ?? [],
            resolved_query: res.resolved_query ? String(res.resolved_query) : undefined,
            guardrails: res.guardrails as GuardrailInfo | undefined,
            status: res.status ? String(res.status) : "ok",
          };
          setMessages((prev) => [...prev, assistantMsg]);
          void refreshAll(sessionId);
        },
        (err) => {
          setIsProcessingChat(false);
          setMessages((prev) => [
            ...prev,
            {
              id: `err_${Date.now()}`,
              role: "assistant",
              content: `Pipeline error: ${err}`,
            },
          ]);
        }
      );
    } catch (err) {
      setIsProcessingChat(false);
      setMessages((prev) => [
        ...prev,
        {
          id: `err_${Date.now()}`,
          role: "assistant",
          content: `Request error: ${err instanceof Error ? err.message : "Failed to start chat job"}`,
        },
      ]);
    }
  };

  const handleUploadFile = async (file: File, asyncProcess: boolean) => {
    setIsUploading(true);
    setUploadNotice(null);
    setUploadError(null);
    try {
      const res = await uploadDocumentFile(sessionId, file, asyncProcess);
      if (asyncProcess && res.job_id) {
        setUploadNotice(`Queued background ingestion job ${res.job_id} for '${res.filename}'.`);
        trackJob(
          res.job_id,
          "doc_ingest",
          `Ingest: ${res.filename}`,
          () => {
            setIsUploading(false);
            setUploadNotice(`Indexed '${res.filename}' successfully.`);
            void refreshAll(sessionId);
          },
          (err) => {
            setIsUploading(false);
            setUploadError(`Async ingestion failed: ${err}`);
          }
        );
        return;
      }
      setIsUploading(false);
      setUploadNotice(
        res.duplicate
          ? `Duplicate detected: '${res.filename}' already indexed (${res.document_id}).`
          : `Indexed '${res.filename}' (${res.chunk_count} chunks, ${res.entities_extracted} entities).`
      );
      await refreshAll(sessionId);
    } catch (err) {
      setIsUploading(false);
      setUploadError(err instanceof Error ? err.message : "Upload failed.");
    }
  };

  const handleDeleteDoc = async (docId: string) => {
    setUploadNotice(null);
    setUploadError(null);
    try {
      await deleteDocumentById(sessionId, docId);
      setUploadNotice(`Deleted document ${docId}.`);
      await refreshAll(sessionId);
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : "Delete failed.");
    }
  };

  const handleReindexDoc = async (docId: string) => {
    setUploadNotice(null);
    setUploadError(null);
    try {
      const res = await reindexDocumentById(sessionId, docId);
      setUploadNotice(`Reindexed ${docId} (${res.upserted_vectors} vectors upserted).`);
      await refreshAll(sessionId);
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : "Reindex failed.");
    }
  };

  const handleSaveProviders = async (updates: Parameters<typeof saveProviderSettings>[0]) => {
    setIsSavingProviders(true);
    setProviderNotice(null);
    try {
      const updated = await saveProviderSettings(updates);
      setProviderSettings(updated);
      setProviderNotice("Provider settings updated.");
    } catch (err) {
      setProviderNotice(err instanceof Error ? err.message : "Failed to save settings.");
    } finally {
      setIsSavingProviders(false);
    }
  };

  const navItems: Array<{ id: TabId; label: string; icon: React.ReactNode }> = [
    { id: "chat", label: "AI Chat & Citations", icon: <Bot className="h-4 w-4" /> },
    { id: "documents", label: `Documents (${documents.length})`, icon: <FileText className="h-4 w-4" /> },
    { id: "graph", label: `Knowledge Graph (${graph.nodes?.length ?? 0})`, icon: <Network className="h-4 w-4" /> },
    { id: "monitor", label: `Activity & Jobs (${jobs.length})`, icon: <Activity className="h-4 w-4" /> },
    { id: "providers", label: "Providers", icon: <Settings className="h-4 w-4" /> },
  ];

  return (
    <div className="flex min-h-screen flex-col bg-[#060b16] text-slate-100">
      {/* Header */}
      <header className="border-b border-slate-800 bg-slate-950/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div>
            <h1 className="text-base font-bold tracking-tight text-slate-100 sm:text-lg">
              Agentic Document Intelligence
            </h1>
            <p className="text-xs text-slate-400">
              Multi-Source RAG · LangGraph · ChromaDB · Kuzu GraphRAG · Read-Only SQLite
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ${
                backendHealthy
                  ? "bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/30"
                  : "bg-rose-500/15 text-rose-300 ring-1 ring-rose-500/30"
              }`}
            >
              <span className={`h-2 w-2 rounded-full ${backendHealthy ? "bg-emerald-400" : "bg-rose-400"}`} />
              {backendHealthy ? "Backend Online" : "Backend Offline"}
            </span>

            {providerSettings && (
              <span className="hidden rounded-full bg-slate-800 px-2.5 py-1 text-xs text-slate-300 sm:inline-block">
                LLM: {providerSettings.llm_provider} · Store: {providerSettings.vector_store}
              </span>
            )}

            <button
              type="button"
              onClick={handleHydrateDemo}
              disabled={isHydrating}
              className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-3 py-1.5 text-xs font-medium text-cyan-200 hover:bg-cyan-500/20 disabled:opacity-50"
            >
              <Database className="h-3.5 w-3.5" />
              {isHydrating ? "Hydrating..." : "Load ApexNova Demo"}
            </button>
          </div>
        </div>

        {/* Navigation Tabs (Mobile + Desktop) */}
        <nav className="mx-auto flex max-w-7xl gap-1 overflow-x-auto px-4 pb-2">
          {navItems.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setActiveTab(item.id)}
              className={`inline-flex shrink-0 items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                activeTab === item.id
                  ? "bg-cyan-500/20 text-cyan-300 ring-1 ring-cyan-500/40"
                  : "text-slate-400 hover:bg-slate-900 hover:text-slate-200"
              }`}
            >
              {item.icon}
              {item.label}
            </button>
          ))}
        </nav>
      </header>

      {/* Main Content */}
      <main className="mx-auto w-full max-w-7xl flex-1 p-4">
        {activeTab === "chat" && (
          <ChatWorkspace
            messages={messages}
            isProcessing={isProcessingChat}
            questionsRemaining={questionsRemaining}
            onSendQuery={handleSendQuery}
          />
        )}
        {activeTab === "documents" && (
          <DocumentsPanel
            documents={documents}
            demoCorpus={demoCorpus}
            isUploading={isUploading}
            uploadNotice={uploadNotice}
            uploadError={uploadError}
            onUploadFile={handleUploadFile}
            onDeleteDocument={handleDeleteDoc}
            onReindexDocument={handleReindexDoc}
          />
        )}
        {activeTab === "graph" && (
          <KnowledgeGraphPanel graph={graph} onRefreshGraph={() => void refreshAll(sessionId)} />
        )}
        {activeTab === "monitor" && <ActivityMonitorPanel events={events} jobs={jobs} />}
        {activeTab === "providers" && (
          <ProviderSettingsPanel
            settings={providerSettings}
            isSaving={isSavingProviders}
            notice={providerNotice}
            onSaveSettings={handleSaveProviders}
          />
        )}
      </main>
    </div>
  );
}
