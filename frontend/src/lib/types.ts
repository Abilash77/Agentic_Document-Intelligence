export interface CitationItem {
  index: number;
  source_type: "internal_document" | "graph_entity" | "database" | string;
  display_label: string;
  title: string;
  source_file?: string | null;
  page_number?: number | null;
  section?: string | null;
  chunk_text: string;
  entity_names?: string[];
  relationship_type?: string | null;
  table_name?: string | null;
  sql_query?: string | null;
  evidence_id?: string | null;
}

export interface GuardrailFinding {
  type?: string;
  action?: string;
  match_preview?: string;
}

export interface GuardrailInfo {
  blocked?: boolean;
  reason?: string;
  risk_level?: string;
  attack_types?: string[];
  pii_findings?: GuardrailFinding[];
  warnings?: string[];
}

export interface EvaluationMetrics {
  faithfulness?: number;
  answer_relevancy?: number;
  context_precision?: number;
  citation_grounding?: number;
  overall_badge?: string;
  reasoning?: string;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations?: CitationItem[];
  evaluation?: EvaluationMetrics;
  sources_used?: string[];
  resolved_query?: string;
  guardrails?: GuardrailInfo;
  status?: string;
}

export interface DocumentRecord {
  document_id: string;
  filename: string;
  file_size: number;
  page_count: number;
  chunk_count: number;
  session_id?: string | null;
  created_at: string;
  updated_at?: string | null;
  status: string;
  content_hash?: string | null;
  entity_count?: number;
  error?: string | null;
}

export interface DocumentUploadResult {
  success: boolean;
  duplicate: boolean;
  document_id: string;
  filename: string;
  page_count: number;
  chunk_count: number;
  upserted_vectors: number;
  entities_extracted: number;
  status: string;
  job_id?: string | null;
  created_at: string;
}

export interface JobEvent {
  timestamp: string;
  component: string;
  data: string;
  progress?: number | null;
}

export interface JobTracker {
  job_id: string;
  kind: string;
  status: string;
  progress: number;
  attempts: number;
  events: JobEvent[];
  error?: string | null;
  label: string;
}

export interface GraphNodePayload {
  id: string;
  name: string;
  type: string;
  description?: string;
  source_file?: string;
  page?: number;
}

export interface GraphEdgePayload {
  id: string;
  source: string;
  target: string;
  relationship: string;
  evidence?: string;
}

export interface GraphResponse {
  nodes: GraphNodePayload[];
  edges: GraphEdgePayload[];
  graph_summary?: {
    node_count: number;
    edge_count: number;
    max_page: number;
  };
}

export interface DemoCorpusInfo {
  corpus_id: string;
  document: {
    title: string;
    issuer: string;
    fiscal_period: string;
    download: {
      asset_id: string;
      label: string;
      file_name: string;
      download_path: string;
    };
  };
  dataset: {
    display_name: string;
    synthetic: boolean;
    tables: Array<{
      table_name: string;
      download: {
        asset_id: string;
        label: string;
        file_name: string;
        download_path: string;
      };
    }>;
  };
}

export interface SessionStatusPayload {
  session_id: string;
  has_any_data: boolean;
  uploaded_files: string[];
  uploaded_documents: DocumentRecord[];
  questions_remaining: number;
  graph_node_count: number;
  demo_corpus?: DemoCorpusInfo | null;
}

export interface ProviderSettingsPayload {
  llm_provider: string;
  embedding_provider: string;
  vector_store: string;
  ollama_base_url: string;
  ollama_chat_model: string;
  ollama_embed_model: string;
  openai_pipeline_model: string;
  openai_answer_model: string;
  has_openai_key: boolean;
  has_groq_key: boolean;
  has_pinecone_key: boolean;
  preflight: {
    valid: boolean;
    llm: { provider: string; status: string; models?: string[]; detail?: string };
    vector_store: { provider: string; status: string; index_name?: string; detail?: string };
    errors: string[];
  };
}
