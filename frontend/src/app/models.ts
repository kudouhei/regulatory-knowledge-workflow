/** These types mirror the small Python API contracts in regtrace/models.py. */
export type NodeKind =
  | "source"
  | "requirement"
  | "control"
  | "system"
  | "evidence"
  | "model"
  | "prompt";
export type Decision = "APPROVED" | "REJECTED";
export type AnalysisStatus = "PENDING_REVIEW" | Decision;

export interface GraphNode {
  id: string;
  kind: NodeKind;
  label: string;
  description: string;
  owner: string;
  version: string;
  source_url?: string | null;
  provenance?: string;
}
export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  relation: string;
  rationale: string;
  verified: boolean;
}
export interface GraphSnapshot {
  nodes: GraphNode[];
  edges: GraphEdge[];
}
export interface Scenario {
  id: string;
  title: string;
  description: string;
  changed_node_ids: string[];
  from_version: string;
  to_version: string;
  simulated: boolean;
}
export interface Source {
  id: string;
  title: string;
  kind: string;
  url?: string | null;
  version: string;
  description: string;
}
export interface Workspace extends GraphSnapshot {
  name: string;
  description: string;
  revision: string;
  scenarios: Scenario[];
  sources: Source[];
}
export interface ImpactPath {
  node_ids: string[];
  edge_ids: string[];
  explanation: string;
}
export interface Finding {
  node_id: string;
  kind: NodeKind;
  label: string;
  reason: string;
  action: string;
  paths: ImpactPath[];
}
export interface Review {
  decision: Decision;
  reviewer: string;
  rationale: string;
  reviewed_at: string;
}
export interface Analysis {
  id: string;
  scenario_id: string;
  title: string;
  status: AnalysisStatus;
  created_at: string;
  graph_revision: string;
  graph_snapshot: GraphSnapshot;
  scenario: Scenario;
  changed_node_ids: string[];
  findings: Finding[];
  unaffected_node_ids: string[];
  warnings: string[];
  review: Review | null;
}
export interface Citation {
  id: string;
  source_id: string;
  title: string;
  text: string;
  section: string;
  url?: string | null;
  source_kind: string;
  version: string;
}
export interface SearchResult {
  mode: "extractive" | "vector" | "rag";
  abstained: boolean;
  answer: string;
  citations: Citation[];
  related_node_ids: string[];
  message: string;
  retrieval?: {
    backend: string;
    embedding_model?: string;
    collection?: string;
    top_k?: number;
  };
  generation?: {
    enabled: boolean;
    model?: string;
    cited_passage_ids?: string[];
  };
}

export interface DocumentIndexing {
  status: "ready" | "pending" | "error";
  message: string;
}

export interface DocumentSummary {
  id: string;
  filename: string;
  media_type: string;
  size_bytes: number;
  sha256: string;
  uploaded_at: string;
  pages: number | null;
  paragraphs: number;
  characters: number;
  chunk_count: number;
  warnings: string[];
  source_id: string;
}

export interface DocumentChunk {
  id: string;
  section: string;
  text: string;
}

export interface DocumentDetail {
  document: DocumentSummary;
  chunks: DocumentChunk[];
}

export interface DocumentLibrary {
  documents: DocumentSummary[];
  indexing: DocumentIndexing;
}

export interface DocumentUpload {
  document: DocumentSummary;
  duplicate: boolean;
  indexing: DocumentIndexing;
}

export type IntegrationStatus =
  | "ready"
  | "unavailable"
  | "not_initialized"
  | "configured"
  | "disabled";

export interface IntegrationService {
  backend: string;
  status: IntegrationStatus;
  message?: string;
}

export interface Integrations {
  mode: "standard" | "offline";
  graph: IntegrationService & { backend: "neo4j" | "memory" };
  vector: IntegrationService & {
    backend: "qdrant" | "lexical";
    embedding_model?: string;
    collection?: string;
  };
  llm: IntegrationService & {
    backend: "openai_compatible" | "disabled";
    enabled: boolean;
    model?: string;
  };
}

export function kindLabel(kind: NodeKind): string {
  return {
    source: "Source",
    requirement: "Requirement",
    control: "Control",
    system: "AI system",
    evidence: "Evidence",
    model: "Model",
    prompt: "Prompt",
  }[kind];
}
export function statusLabel(status: AnalysisStatus): string {
  return {
    PENDING_REVIEW: "Pending review",
    APPROVED: "Approved plan",
    REJECTED: "Rejected plan",
  }[status];
}
export function statusClass(status: AnalysisStatus): string {
  return {
    PENDING_REVIEW: "pending",
    APPROVED: "approved",
    REJECTED: "rejected",
  }[status];
}
export function sourceURL(value?: string | null): string | null {
  if (value && /^\/api\/documents\/[a-f0-9]{32}\/file$/.test(value))
    return value;
  try {
    const url = new URL(value || "");
    return ["http:", "https:"].includes(url.protocol) ? url.href : null;
  } catch {
    return null;
  }
}
