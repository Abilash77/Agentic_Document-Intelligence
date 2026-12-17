"use client";

import React, { useMemo, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { AlertTriangle, BookOpen, CheckCircle2, FileText, Send, ShieldAlert, Sparkles } from "lucide-react";
import type { ChatMessage, CitationItem } from "@/lib/types";

interface ChatWorkspaceProps {
  messages: ChatMessage[];
  isProcessing: boolean;
  questionsRemaining: number;
  onSendQuery: (query: string) => void;
}

const SAMPLE_PROMPTS = [
  "What was Core Cloud FY2026 revenue and what product does it provide?",
  "Compare Edge AI and DataMesh YoY growth in FY2026.",
  "Which products does ApexNova Cloud Systems operate?",
];

export function ChatWorkspace({
  messages,
  isProcessing,
  questionsRemaining,
  onSendQuery,
}: ChatWorkspaceProps) {
  const [input, setInput] = useState("");
  const [selectedCitation, setSelectedCitation] = useState<CitationItem | null>(null);
  const endRef = useRef<HTMLDivElement>(null);

  const latestCitations = useMemo(() => {
    for (let i = messages.length - 1; i >= 0; i--) {
      const msg = messages[i];
      if (msg.role === "assistant" && msg.citations && msg.citations.length > 0) {
        return msg.citations;
      }
    }
    return [];
  }, [messages]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || isProcessing) return;
    setInput("");
    onSendQuery(trimmed);
    setTimeout(() => endRef.current?.scrollIntoView({ behavior: "smooth" }), 50);
  };

  const renderMessageContent = (msg: ChatMessage) => {
    const citations = msg.citations ?? [];
    if (citations.length === 0) {
      return (
        <div className="prose prose-invert prose-sm max-w-none">
          <ReactMarkdown remarkPlugins={[remarkGfm]}>{msg.content}</ReactMarkdown>
        </div>
      );
    }

    const parts = msg.content.split(/(\[Evidence \d+\])/g);
    return (
      <div className="space-y-2 text-sm leading-relaxed text-slate-100">
        <div className="flex flex-wrap items-baseline gap-1">
          {parts.map((part, idx) => {
            const match = /^\[Evidence (\d+)\]$/.exec(part);
            if (!match) {
              return (
                <span key={idx} className="whitespace-pre-wrap">
                  {part}
                </span>
              );
            }
            const found = citations.find((c) => c.display_label === part);
            return (
              <button
                key={idx}
                type="button"
                onClick={() => found && setSelectedCitation(found)}
                className="inline-flex items-center gap-1 rounded bg-cyan-500/20 px-1.5 py-0.5 font-mono text-xs font-medium text-cyan-300 ring-1 ring-cyan-400/40 hover:bg-cyan-500/30"
                title={found ? found.title : part}
              >
                {part}
              </button>
            );
          })}
        </div>
      </div>
    );
  };

  return (
    <div className="grid h-full grid-cols-1 gap-4 lg:grid-cols-12">
      {/* Chat Stream Column */}
      <div className="flex flex-col rounded-xl border border-slate-800 bg-slate-900/70 lg:col-span-8">
        <div className="flex items-center justify-between border-b border-slate-800 px-4 py-3">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-cyan-400" />
            <h2 className="text-sm font-semibold text-slate-100">Agentic RAG Copilot</h2>
          </div>
          <span className="rounded-full bg-slate-800 px-2.5 py-0.5 text-xs text-slate-300">
            Session quota: {questionsRemaining} left
          </span>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto p-4 min-h-[340px] max-h-[62vh]">
          {messages.length === 0 ? (
            <div className="flex h-full flex-col items-center justify-center space-y-4 py-8 text-center">
              <p className="max-w-md text-sm text-slate-400">
                Ask questions across your uploaded PDF, DOCX, TXT, and Markdown documents, Kuzu Knowledge Graph, and read-only SQLite metrics.
              </p>
              <div className="flex flex-wrap justify-center gap-2">
                {SAMPLE_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    onClick={() => onSendQuery(prompt)}
                    disabled={isProcessing}
                    className="rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-1.5 text-left text-xs text-slate-200 hover:border-cyan-500/50 hover:bg-slate-800 disabled:opacity-50"
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((msg) => (
              <div
                key={msg.id}
                className={`flex flex-col ${msg.role === "user" ? "items-end" : "items-start"}`}
              >
                <div
                  className={`max-w-[92%] rounded-xl px-4 py-3 ${
                    msg.role === "user"
                      ? "bg-cyan-600/20 text-slate-100 ring-1 ring-cyan-500/30"
                      : "bg-slate-800/80 text-slate-100 ring-1 ring-slate-700"
                  }`}
                >
                  {renderMessageContent(msg)}

                  {msg.guardrails && (msg.guardrails.blocked || (msg.guardrails.pii_findings?.length ?? 0) > 0) && (
                    <div
                      className={`mt-2 flex items-start gap-2 rounded-md border px-2.5 py-1.5 text-xs ${
                        msg.guardrails.blocked
                          ? "border-rose-500/40 bg-rose-500/10 text-rose-200"
                          : "border-amber-500/40 bg-amber-500/10 text-amber-200"
                      }`}
                    >
                      <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                      <div>
                        {msg.guardrails.blocked
                          ? `Blocked by guardrails (${msg.guardrails.reason ?? "policy"}).`
                          : `PII redacted: ${msg.guardrails.pii_findings?.map((f) => f.type).join(", ")}.`}
                      </div>
                    </div>
                  )}

                  {msg.role === "assistant" && msg.evaluation?.overall_badge && msg.evaluation.overall_badge !== "N/A" && (
                    <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-slate-700/70 pt-2 text-[11px] text-slate-300">
                      <span
                        className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-semibold ${
                          msg.evaluation.overall_badge === "PASS"
                            ? "bg-emerald-500/20 text-emerald-300"
                            : "bg-amber-500/20 text-amber-300"
                        }`}
                      >
                        {msg.evaluation.overall_badge === "PASS" ? (
                          <CheckCircle2 className="h-3 w-3" />
                        ) : (
                          <AlertTriangle className="h-3 w-3" />
                        )}
                        {msg.evaluation.overall_badge}
                      </span>
                      {typeof msg.evaluation.faithfulness === "number" && (
                        <span>Faithfulness: {Math.round(msg.evaluation.faithfulness * 100)}%</span>
                      )}
                      {typeof msg.evaluation.citation_grounding === "number" && (
                        <span>Grounding: {Math.round(msg.evaluation.citation_grounding * 100)}%</span>
                      )}
                      {msg.sources_used && msg.sources_used.length > 0 && (
                        <span className="text-cyan-300">Sources: {msg.sources_used.join(", ")}</span>
                      )}
                    </div>
                  )}
                </div>
              </div>
            ))
          )}
          <div ref={endRef} />
        </div>

        <form onSubmit={handleSubmit} className="border-t border-slate-800 p-3">
          <div className="flex gap-2">
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask a question about uploaded documents, graph entities, or SQL metrics..."
              aria-label="Chat query input"
              className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
            />
            <button
              type="submit"
              disabled={isProcessing || !input.trim()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 px-4 py-2 text-sm font-medium text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
            >
              <Send className="h-4 w-4" />
              {isProcessing ? "Running..." : "Send"}
            </button>
          </div>
        </form>
      </div>

      {/* Source Citations & Document References Column */}
      <div className="flex flex-col rounded-xl border border-slate-800 bg-slate-900/70 lg:col-span-4">
        <div className="flex items-center gap-2 border-b border-slate-800 px-4 py-3">
          <BookOpen className="h-4 w-4 text-emerald-400" />
          <h2 className="text-sm font-semibold text-slate-100">Source Citations &amp; References</h2>
        </div>

        <div className="flex-1 space-y-3 overflow-y-auto p-4 max-h-[68vh]">
          {selectedCitation && (
            <div className="rounded-lg border border-cyan-500/40 bg-cyan-950/20 p-3">
              <div className="mb-1 flex items-center justify-between text-xs font-semibold text-cyan-300">
                <span>Selected {selectedCitation.display_label}</span>
                <button
                  type="button"
                  onClick={() => setSelectedCitation(null)}
                  className="text-slate-400 hover:text-slate-200"
                >
                  Clear
                </button>
              </div>
              <p className="text-xs font-medium text-slate-200">{selectedCitation.title}</p>
              <p className="mt-1 whitespace-pre-wrap text-xs text-slate-300">{selectedCitation.chunk_text}</p>
              <div className="mt-2 flex flex-wrap gap-2 text-[11px] text-slate-400">
                {selectedCitation.source_file && <span>File: {selectedCitation.source_file}</span>}
                {selectedCitation.page_number != null && <span>Page: {selectedCitation.page_number}</span>}
                {selectedCitation.table_name && <span>Table: {selectedCitation.table_name}</span>}
                {selectedCitation.relationship_type && <span>Rel: {selectedCitation.relationship_type}</span>}
              </div>
              {selectedCitation.sql_query && (
                <pre className="mt-2 overflow-x-auto rounded bg-slate-950 p-2 font-mono text-[10px] text-emerald-300">
                  {selectedCitation.sql_query}
                </pre>
              )}
            </div>
          )}

          {latestCitations.length === 0 ? (
            <p className="text-xs text-slate-500">
              Citations from the latest grounded response will appear here. Click any inline [Evidence N] badge to inspect its source passage, graph relationship, or SQL query.
            </p>
          ) : (
            latestCitations.map((cite) => (
              <button
                key={`${cite.display_label}-${cite.index}`}
                type="button"
                onClick={() => setSelectedCitation(cite)}
                className="w-full rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-left hover:border-cyan-500/40"
              >
                <div className="flex items-center justify-between text-xs">
                  <span className="font-mono font-semibold text-cyan-300">{cite.display_label}</span>
                  <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] uppercase text-slate-400">
                    {cite.source_type}
                  </span>
                </div>
                <div className="mt-1 flex items-center gap-1.5 text-xs font-medium text-slate-200">
                  <FileText className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                  <span className="truncate">{cite.title}</span>
                </div>
                <p className="mt-1 line-clamp-3 text-xs text-slate-400">{cite.chunk_text}</p>
              </button>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
