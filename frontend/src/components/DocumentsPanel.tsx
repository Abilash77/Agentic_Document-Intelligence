"use client";

import React, { useRef, useState } from "react";
import { Download, FileUp, RefreshCw, Trash2 } from "lucide-react";
import { getApiBaseUrl } from "@/lib/api";
import type { DemoCorpusInfo, DocumentRecord } from "@/lib/types";

interface DocumentsPanelProps {
  documents: DocumentRecord[];
  demoCorpus: DemoCorpusInfo | null;
  isUploading: boolean;
  uploadNotice: string | null;
  uploadError: string | null;
  onUploadFile: (file: File, asyncProcess: boolean) => void;
  onDeleteDocument: (documentId: string) => void;
  onReindexDocument: (documentId: string) => void;
}

export function DocumentsPanel({
  documents,
  demoCorpus,
  isUploading,
  uploadNotice,
  uploadError,
  onUploadFile,
  onDeleteDocument,
  onReindexDocument,
}: DocumentsPanelProps) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [asyncMode, setAsyncMode] = useState(false);

  const handleFilePick = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      onUploadFile(file, asyncMode);
      e.target.value = "";
    }
  };

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
      {/* Upload Card */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 lg:col-span-5">
        <h2 className="text-sm font-semibold text-slate-100">Document Upload &amp; Ingestion</h2>
        <p className="mt-1 text-xs text-slate-400">
          Supported formats: <span className="text-slate-200">.pdf, .docx, .txt, .md, .markdown</span> (max 15 MB).
          Files are chunked hierarchically, embedded into ChromaDB/Pinecone, and indexed into Kuzu GraphRAG.
        </p>

        <label className="mt-3 flex items-center gap-2 text-xs text-slate-300">
          <input
            type="checkbox"
            checked={asyncMode}
            onChange={(e) => setAsyncMode(e.target.checked)}
            className="rounded border-slate-600 bg-slate-950"
          />
          Run background async ingestion job
        </label>

        <div className="mt-4">
          <input
            ref={fileRef}
            type="file"
            accept=".pdf,.docx,.txt,.md,.markdown"
            onChange={handleFilePick}
            className="hidden"
            data-testid="document-file-input"
          />
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            disabled={isUploading}
            className="inline-flex w-full items-center justify-center gap-2 rounded-lg border border-dashed border-cyan-500/50 bg-cyan-950/20 px-4 py-6 text-sm font-medium text-cyan-200 hover:bg-cyan-950/30 disabled:opacity-50"
          >
            <FileUp className="h-5 w-5" />
            {isUploading ? "Uploading & Indexing..." : "Select File to Upload"}
          </button>
        </div>

        {uploadNotice && (
          <div className="mt-3 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">
            {uploadNotice}
          </div>
        )}
        {uploadError && (
          <div className="mt-3 rounded-md border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
            {uploadError}
          </div>
        )}

        {demoCorpus && (
          <div className="mt-5 border-t border-slate-800 pt-4">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Synthetic Demo Corpus
            </h3>
            <p className="mt-1 text-xs text-slate-300">{demoCorpus.document.title}</p>
            <div className="mt-2 flex flex-wrap gap-2">
              <a
                href={`${getApiBaseUrl()}${demoCorpus.document.download.download_path}`}
                download={demoCorpus.document.download.file_name}
                className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-800 px-2.5 py-1 text-xs text-slate-200 hover:border-cyan-500/40"
              >
                <Download className="h-3.5 w-3.5" />
                {demoCorpus.document.download.label}
              </a>
              {demoCorpus.dataset.tables.map((t) => (
                <a
                  key={t.table_name}
                  href={`${getApiBaseUrl()}${t.download.download_path}`}
                  download={t.download.file_name}
                  className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-800 px-2.5 py-1 text-xs text-slate-200 hover:border-cyan-500/40"
                >
                  <Download className="h-3.5 w-3.5" />
                  {t.download.label}
                </a>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Indexed Documents List */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 lg:col-span-7">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-100">Managed Documents ({documents.length})</h2>
        </div>

        {documents.length === 0 ? (
          <p className="text-xs text-slate-500">
            No custom documents uploaded yet in this session. Upload a file on the left to index it.
          </p>
        ) : (
          <div className="space-y-2.5">
            {documents.map((doc) => (
              <div
                key={doc.document_id}
                className="flex flex-col justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950/70 p-3 sm:flex-row sm:items-center"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="truncate text-sm font-medium text-slate-100">{doc.filename}</span>
                    <span
                      className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                        doc.status === "indexed"
                          ? "bg-emerald-500/20 text-emerald-300"
                          : doc.status === "failed"
                          ? "bg-rose-500/20 text-rose-300"
                          : "bg-amber-500/20 text-amber-300"
                      }`}
                    >
                      {doc.status}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-slate-400">
                    {doc.page_count} page(s) · {doc.chunk_count} chunk(s) · {doc.entity_count ?? 0} graph entities ·{" "}
                    {(doc.file_size / 1024).toFixed(1)} KB
                  </p>
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => onReindexDocument(doc.document_id)}
                    className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-800 px-2.5 py-1 text-xs text-slate-200 hover:border-cyan-500/40"
                    title="Reindex document"
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                    Reindex
                  </button>
                  <button
                    type="button"
                    onClick={() => onDeleteDocument(doc.document_id)}
                    className="inline-flex items-center gap-1 rounded border border-rose-500/30 bg-rose-500/10 px-2.5 py-1 text-xs text-rose-300 hover:bg-rose-500/20"
                    title="Delete document"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    Delete
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
