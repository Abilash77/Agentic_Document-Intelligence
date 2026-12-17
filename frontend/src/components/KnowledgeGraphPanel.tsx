"use client";

import React, { useMemo, useState } from "react";
import { Background, Controls, Edge, Node, ReactFlow } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { Network, Search } from "lucide-react";
import type { GraphNodePayload, GraphResponse } from "@/lib/types";

interface KnowledgeGraphPanelProps {
  graph: GraphResponse;
  onRefreshGraph: () => void;
}

export function KnowledgeGraphPanel({ graph, onRefreshGraph }: KnowledgeGraphPanelProps) {
  const [search, setSearch] = useState("");
  const [selectedNode, setSelectedNode] = useState<GraphNodePayload | null>(null);

  const { flowNodes, flowEdges } = useMemo(() => {
    const term = search.trim().toLowerCase();
    const rawNodes = graph.nodes ?? [];
    const filteredNodes = term
      ? rawNodes.filter((n) => n.name.toLowerCase().includes(term) || n.type.toLowerCase().includes(term))
      : rawNodes;

    const visibleIds = new Set(filteredNodes.map((n) => n.id));
    const cols = Math.max(2, Math.ceil(Math.sqrt(filteredNodes.length || 1)));

    const nodes: Node[] = filteredNodes.map((n, idx) => {
      const col = idx % cols;
      const row = Math.floor(idx / cols);
      return {
        id: n.id,
        position: { x: 80 + col * 240, y: 60 + row * 130 },
        data: { label: `${n.name}\n(${n.type})` },
        style: {
          background: "#0f172a",
          color: "#e2e8f0",
          border: selectedNode?.id === n.id ? "2px solid #22d3ee" : "1px solid #334155",
          borderRadius: "10px",
          padding: "8px 12px",
          fontSize: "12px",
          width: 190,
          textAlign: "center",
        },
      };
    });

    const edges: Edge[] = (graph.edges ?? [])
      .filter((e) => visibleIds.has(e.source) && visibleIds.has(e.target))
      .map((e) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        label: e.relationship,
        animated: true,
        style: { stroke: "#38bdf8" },
        labelStyle: { fill: "#94a3b8", fontSize: 10 },
      }));

    return { flowNodes: nodes, flowEdges: edges };
  }, [graph, search, selectedNode]);

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
      <div className="flex flex-col rounded-xl border border-slate-800 bg-slate-900/70 lg:col-span-9">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 px-4 py-3">
          <div className="flex items-center gap-2">
            <Network className="h-4 w-4 text-cyan-400" />
            <h2 className="text-sm font-semibold text-slate-100">
              Interactive Knowledge Graph ({graph.nodes?.length ?? 0} nodes, {graph.edges?.length ?? 0} edges)
            </h2>
          </div>
          <div className="flex items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Filter entities..."
                className="rounded-md border border-slate-700 bg-slate-950 py-1 pl-8 pr-2.5 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
              />
            </div>
            <button
              type="button"
              onClick={onRefreshGraph}
              className="rounded-md border border-slate-700 bg-slate-800 px-2.5 py-1 text-xs text-slate-200 hover:border-cyan-500/40"
            >
              Refresh
            </button>
          </div>
        </div>

        <div className="h-[460px] w-full bg-[#060b16]">
          <ReactFlow
            nodes={flowNodes}
            edges={flowEdges}
            fitView
            onNodeClick={(_, node) => {
              const found = graph.nodes.find((n) => n.id === node.id) ?? null;
              setSelectedNode(found);
            }}
          >
            <Background color="#1e293b" gap={20} />
            <Controls />
          </ReactFlow>
        </div>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 lg:col-span-3">
        <h3 className="text-sm font-semibold text-slate-100">Entity Details</h3>
        {selectedNode ? (
          <div className="mt-3 space-y-2 text-xs">
            <div>
              <span className="text-slate-400">Name:</span>
              <p className="font-semibold text-cyan-300">{selectedNode.name}</p>
            </div>
            <div>
              <span className="text-slate-400">Type:</span>
              <p className="text-slate-200">{selectedNode.type}</p>
            </div>
            {selectedNode.description && (
              <div>
                <span className="text-slate-400">Description:</span>
                <p className="text-slate-300">{selectedNode.description}</p>
              </div>
            )}
            {selectedNode.source_file && (
              <div>
                <span className="text-slate-400">Source:</span>
                <p className="text-slate-300">
                  {selectedNode.source_file} {selectedNode.page ? `(p. ${selectedNode.page})` : ""}
                </p>
              </div>
            )}
          </div>
        ) : (
          <p className="mt-3 text-xs text-slate-500">Click any node in the graph to inspect its metadata and provenance.</p>
        )}
      </div>
    </div>
  );
}
