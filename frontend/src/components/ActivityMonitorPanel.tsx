"use client";

import React from "react";
import { Activity, Clock } from "lucide-react";
import type { JobEvent, JobTracker } from "@/lib/types";

interface ActivityMonitorPanelProps {
  events: JobEvent[];
  jobs: JobTracker[];
}

export function ActivityMonitorPanel({ events, jobs }: ActivityMonitorPanelProps) {
  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
      {/* Agent Activity Monitor */}
      <div className="flex flex-col rounded-xl border border-slate-800 bg-slate-900/70 p-4 lg:col-span-6">
        <div className="mb-3 flex items-center gap-2">
          <Activity className="h-4 w-4 text-cyan-400" />
          <h2 className="text-sm font-semibold text-slate-100">Agent Activity Monitor (Live SSE)</h2>
        </div>

        <div className="max-h-[420px] flex-1 space-y-2 overflow-y-auto rounded-lg bg-slate-950 p-3 font-mono text-xs">
          {events.length === 0 ? (
            <p className="text-slate-500">No telemetry events yet. Submit a query or demo hydration job to observe live progress.</p>
          ) : (
            events.map((ev, idx) => (
              <div key={`${ev.timestamp}-${idx}`} className="border-l-2 border-cyan-500/40 pl-2.5">
                <div className="flex items-center justify-between text-[10px] text-slate-400">
                  <span>
                    {new Date(ev.timestamp).toLocaleTimeString()} · [{ev.component}]
                  </span>
                  {typeof ev.progress === "number" && <span className="text-cyan-300">{ev.progress}%</span>}
                </div>
                <p className="text-slate-200">{ev.data}</p>
              </div>
            ))
          )}
        </div>
      </div>

      {/* Job Progress Dashboard */}
      <div className="flex flex-col rounded-xl border border-slate-800 bg-slate-900/70 p-4 lg:col-span-6">
        <div className="mb-3 flex items-center gap-2">
          <Clock className="h-4 w-4 text-emerald-400" />
          <h2 className="text-sm font-semibold text-slate-100">Job Progress Dashboard ({jobs.length})</h2>
        </div>

        <div className="max-h-[420px] flex-1 space-y-3 overflow-y-auto">
          {jobs.length === 0 ? (
            <p className="text-xs text-slate-500">No background jobs tracked yet.</p>
          ) : (
            jobs.map((job) => (
              <div key={job.job_id} className="rounded-lg border border-slate-800 bg-slate-950/70 p-3">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium text-slate-200">{job.label}</span>
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                      job.status === "completed"
                        ? "bg-emerald-500/20 text-emerald-300"
                        : job.status === "failed"
                        ? "bg-rose-500/20 text-rose-300"
                        : "bg-cyan-500/20 text-cyan-300"
                    }`}
                  >
                    {job.status}
                  </span>
                </div>
                <div className="mt-1 flex items-center justify-between text-[11px] text-slate-400">
                  <span className="font-mono">{job.job_id}</span>
                  <span>
                    {job.progress}% · attempts: {job.attempts}
                  </span>
                </div>
                <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                  <div
                    className={`h-full transition-all ${
                      job.status === "failed" ? "bg-rose-500" : "bg-cyan-400"
                    }`}
                    style={{ width: `${job.progress}%` }}
                  />
                </div>
                {job.error && <p className="mt-2 text-xs text-rose-300">{job.error}</p>}
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
