"use client";

import React, { useEffect, useState } from "react";
import { Cpu, KeyRound, Save } from "lucide-react";
import { getStoredApiKey, setStoredApiKey } from "@/lib/session";
import type { ProviderSettingsPayload } from "@/lib/types";

interface ProviderSettingsPanelProps {
  settings: ProviderSettingsPayload | null;
  isSaving: boolean;
  notice: string | null;
  onSaveSettings: (updates: {
    llm_provider: string;
    embedding_provider: string;
    vector_store: string;
    ollama_base_url: string;
    ollama_chat_model: string;
    ollama_embed_model: string;
    openai_pipeline_model: string;
    openai_answer_model: string;
  }) => void;
}

export function ProviderSettingsPanel({
  settings,
  isSaving,
  notice,
  onSaveSettings,
}: ProviderSettingsPanelProps) {
  const [llmProvider, setLlmProvider] = useState(settings?.llm_provider ?? "ollama");
  const [embProvider, setEmbProvider] = useState(settings?.embedding_provider ?? "ollama");
  const [vectorStore, setVectorStore] = useState(settings?.vector_store ?? "chroma");
  const [ollamaUrl, setOllamaUrl] = useState(settings?.ollama_base_url ?? "http://localhost:11434");
  const [ollamaChat, setOllamaChat] = useState(settings?.ollama_chat_model ?? "llama3.2");
  const [ollamaEmbed, setOllamaEmbed] = useState(settings?.ollama_embed_model ?? "nomic-embed-text");
  const [openaiPipe, setOpenaiPipe] = useState(settings?.openai_pipeline_model ?? "gpt-4o-mini");
  const [openaiAns, setOpenaiAns] = useState(settings?.openai_answer_model ?? "gpt-4o");
  const [apiKeyInput, setApiKeyInput] = useState(() => getStoredApiKey());

  useEffect(() => {
    if (!settings) return;
    setLlmProvider(settings.llm_provider);
    setEmbProvider(settings.embedding_provider);
    setVectorStore(settings.vector_store);
    setOllamaUrl(settings.ollama_base_url);
    setOllamaChat(settings.ollama_chat_model);
    setOllamaEmbed(settings.ollama_embed_model);
    setOpenaiPipe(settings.openai_pipeline_model);
    setOpenaiAns(settings.openai_answer_model);
  }, [settings]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setStoredApiKey(apiKeyInput);
    onSaveSettings({
      llm_provider: llmProvider,
      embedding_provider: embProvider,
      vector_store: vectorStore,
      ollama_base_url: ollamaUrl,
      ollama_chat_model: ollamaChat,
      ollama_embed_model: ollamaEmbed,
      openai_pipeline_model: openaiPipe,
      openai_answer_model: openaiAns,
    });
  };

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
      <form
        onSubmit={handleSubmit}
        className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/70 p-4 lg:col-span-7"
      >
        <div className="flex items-center gap-2">
          <Cpu className="h-4 w-4 text-cyan-400" />
          <h2 className="text-sm font-semibold text-slate-100">Provider Configuration (Ollama, Groq, OpenAI)</h2>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <label className="text-xs text-slate-300">
            LLM Provider
            <select
              value={llmProvider}
              onChange={(e) => setLlmProvider(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-sm text-slate-100"
            >
              <option value="ollama">Ollama (Local)</option>
              <option value="groq">Groq Cloud</option>
              <option value="openai">OpenAI Cloud</option>
            </select>
          </label>

          <label className="text-xs text-slate-300">
            Embedding Provider
            <select
              value={embProvider}
              onChange={(e) => setEmbProvider(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-sm text-slate-100"
            >
              <option value="ollama">Ollama (Local)</option>
              <option value="openai">OpenAI Cloud</option>
            </select>
          </label>

          <label className="text-xs text-slate-300">
            Vector Store
            <select
              value={vectorStore}
              onChange={(e) => setVectorStore(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-sm text-slate-100"
            >
              <option value="chroma">ChromaDB (Local)</option>
              <option value="pinecone">Pinecone (Cloud)</option>
            </select>
          </label>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <label className="text-xs text-slate-300">
            Ollama Base URL
            <input
              type="text"
              value={ollamaUrl}
              onChange={(e) => setOllamaUrl(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
            />
          </label>
          <label className="text-xs text-slate-300">
            Ollama Chat Model
            <input
              type="text"
              value={ollamaChat}
              onChange={(e) => setOllamaChat(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
            />
          </label>
          <label className="text-xs text-slate-300">
            Ollama Embed Model
            <input
              type="text"
              value={ollamaEmbed}
              onChange={(e) => setOllamaEmbed(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
            />
          </label>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label className="text-xs text-slate-300">
            OpenAI Pipeline Model
            <input
              type="text"
              value={openaiPipe}
              onChange={(e) => setOpenaiPipe(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
            />
          </label>
          <label className="text-xs text-slate-300">
            OpenAI Answer Model
            <input
              type="text"
              value={openaiAns}
              onChange={(e) => setOpenaiAns(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
            />
          </label>
        </div>

        <div className="border-t border-slate-800 pt-3">
          <label className="flex items-center gap-1.5 text-xs text-slate-300">
            <KeyRound className="h-3.5 w-3.5 text-slate-400" />
            Optional Backend API Key (if ADI_API_KEY is enabled on server)
          </label>
          <input
            type="password"
            value={apiKeyInput}
            onChange={(e) => setApiKeyInput(e.target.value)}
            placeholder="Stored only in browser sessionStorage"
            className="mt-1 w-full rounded-md border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
          />
        </div>

        {notice && (
          <div className="rounded-md border border-cyan-500/30 bg-cyan-500/10 px-3 py-2 text-xs text-cyan-200">
            {notice}
          </div>
        )}

        <button
          type="submit"
          disabled={isSaving}
          className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
        >
          <Save className="h-4 w-4" />
          {isSaving ? "Saving..." : "Apply Provider Settings"}
        </button>
      </form>

      {/* Preflight & Key Readiness Status */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 lg:col-span-5">
        <h3 className="text-sm font-semibold text-slate-100">Environment &amp; Connectivity Preflight</h3>
        <div className="mt-3 space-y-2 text-xs">
          <div className="flex justify-between rounded bg-slate-950 px-3 py-2">
            <span className="text-slate-400">OpenAI Key (.env)</span>
            <span className={settings?.has_openai_key ? "text-emerald-300" : "text-slate-400"}>
              {settings?.has_openai_key ? "Configured" : "Not set"}
            </span>
          </div>
          <div className="flex justify-between rounded bg-slate-950 px-3 py-2">
            <span className="text-slate-400">Groq Key (.env)</span>
            <span className={settings?.has_groq_key ? "text-emerald-300" : "text-slate-400"}>
              {settings?.has_groq_key ? "Configured" : "Not set"}
            </span>
          </div>
          <div className="flex justify-between rounded bg-slate-950 px-3 py-2">
            <span className="text-slate-400">Pinecone Key (.env)</span>
            <span className={settings?.has_pinecone_key ? "text-emerald-300" : "text-slate-400"}>
              {settings?.has_pinecone_key ? "Configured" : "Not set"}
            </span>
          </div>
          <div className="flex justify-between rounded bg-slate-950 px-3 py-2">
            <span className="text-slate-400">LLM Connectivity</span>
            <span className="text-cyan-300">{settings?.preflight?.llm?.status ?? "unknown"}</span>
          </div>
          <div className="flex justify-between rounded bg-slate-950 px-3 py-2">
            <span className="text-slate-400">Vector Store</span>
            <span className="text-cyan-300">{settings?.preflight?.vector_store?.status ?? "unknown"}</span>
          </div>
        </div>
        {settings?.preflight?.errors && settings.preflight.errors.length > 0 && (
          <div className="mt-3 space-y-1 rounded border border-amber-500/30 bg-amber-500/10 p-2.5 text-[11px] text-amber-200">
            {settings.preflight.errors.map((err, i) => (
              <p key={i}>{err}</p>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
