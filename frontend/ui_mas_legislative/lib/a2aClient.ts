function resolveBaseUrl(): string {
  const explicit = process.env.NEXT_PUBLIC_A2A_BASE_URL?.trim()
  if (explicit) {
    return explicit
  }

  if (typeof window !== "undefined") {
    const { protocol, hostname } = window.location
    const apiPort = process.env.NEXT_PUBLIC_A2A_PORT?.trim() || "8080"
    return `${protocol}//${hostname}:${apiPort}`
  }

  return "http://localhost:8080"
}

const BASE_URL = resolveBaseUrl()
export { BASE_URL }

type RequestOptions = RequestInit & { expectJson?: boolean }

function buildUrl(path: string, params?: Record<string, string | number | boolean | undefined>) {
  const url = new URL(path, BASE_URL)
  if (params) {
    Object.entries(params).forEach(([key, value]) => {
      if (value === undefined || value === null || value === "") return
      url.searchParams.append(key, String(value))
    })
  }
  return url.toString()
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { expectJson = true, ...fetchOptions } = options
  let response: Response
  try {
    response = await fetch(path, {
      ...fetchOptions,
      headers: {
        ...(fetchOptions.headers || {}),
        ...(fetchOptions.body instanceof FormData
          ? {}
          : { "Content-Type": "application/json", Accept: "application/json" }),
      },
    })
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err)
    throw new Error(`Network error reaching ${BASE_URL}. ${msg}. Configure NEXT_PUBLIC_A2A_BASE_URL or ensure backend is running.`)
  }

  if (!response.ok) {
    // Try to parse error response as JSON first
    let errorMessage: string
    try {
      const errorData = await response.json()
      errorMessage = errorData.detail || errorData.message || JSON.stringify(errorData)
    } catch {
      // Fallback to text if JSON parsing fails
      errorMessage = await response.text().catch(() => response.statusText)
    }
    throw new Error(errorMessage || `Request failed with status ${response.status}`)
  }

  if (!expectJson) {
    // @ts-expect-error Response type is caller defined
    return response as unknown as T
  }

  return (await response.json()) as T
}

export interface UploadResponse {
  file_id: string
  name: string
  size: number
  type: string
  server_path?: string
}

export interface StartTaskPayload {
  pdf_ids: string[]
  analysis_prompt?: string
  flags?: Record<string, unknown>
  selected_agents?: string[]
}

export interface StartTaskResponse {
  task_id: string
  status: string
  created_at: string
}

export interface CancelTaskResponse {
  status: string
  task_id: string
}

export interface AgentStatusEvent {
  id: string
  name?: string
  status: string
  progress: number
}

export interface KPIState {
  conflicts: number
  qualityIssues: number
  score: number
}

export interface HistoryRun {
  task_id: string
  status: string
  pdf_path?: string
  prompt?: string
  mode?: string
  selected_agents: string[]
  started_at?: string
  finished_at?: string
  duration_seconds?: number
  findings_count: number
  artifacts_count: number
  kpis: KPIState & Record<string, number>
  rfi?: Record<string, number>
  metadata?: Record<string, unknown>
  artifacts: { artifact_id: string; path: string }[]
}

export interface HistoryListResponse {
  analyses: HistoryRun[]
}

export interface RerunResponse {
  task_id: string
  status: string
}

export interface HistoryFilters {
  status?: string
}

export interface LegalConflictLocation {
  section: string
  paragraph: number
  line: number
}

export interface LegalConflict {
  id: string
  title: string
  description: string
  severity: string
  category: string
  status: string
  location: LegalConflictLocation
  conflictingElements: string[]
  recommendation: string
  detectedAt: string
  resolvedAt?: string
  confidence: number
}

export interface ConflictListResponse {
  conflicts: LegalConflict[]
  total?: number
}

export interface DocumentSection {
  id: string
  title: string
  startLine: number
  endLine: number
  level: number
}

export interface DocumentResponse {
  lines: string[]
  sections: DocumentSection[]
  total_lines: number
}

export interface DocumentAnnotation {
  id: string
  type: string
  startLine: number
  endLine: number
  startChar: number
  endChar: number
  text: string
  comment: string
  severity?: string
  conflictId?: string
}

export interface AnnotationResponse {
  annotations: DocumentAnnotation[]
  total?: number
}

export interface FeedbackEntry {
  id: string
  conflictId?: string
  conflictTitle?: string
  feedbackType: string
  isCorrect?: boolean
  rating?: number
  comment?: string
  correction?: string
  suggestion?: string
  reviewer?: string
  reviewDate?: string
  status?: string
  confidence?: number
}

export interface FeedbackListResponse {
  feedback: FeedbackEntry[]
  total?: number
}

export interface KnowledgeEntry {
  id: string
  type: string
  category: string
  title: string
  description: string
  confidence: number
  usageCount: number
  accuracy: number
  lastUsed: string
  createdFrom?: string
  status: string
}

export interface TrainingDataEntry {
  id: string
  documentType: string
  conflictType: string
  originalAnalysis: string
  correctedAnalysis: string
  feedbackSource: string
  confidence: number
  validated: boolean
  createdAt: string
}

export interface KnowledgeResponse {
  entries: KnowledgeEntry[]
}

export interface TrainingDataResponse {
  training_data: TrainingDataEntry[]
}

export type SSEEvent =
  | { type: "heartbeat"; ts?: string; event_id?: number }
  | { type: "task_started"; data: { task_id: string; selected_agents?: string[] }; ts?: string; event_id?: number }
  | { type: "agent_selected"; data: { agents: string[] }; ts?: string; event_id?: number }
  | { type: "agent_status"; data: { agent: string; id: string; name: string; status: string; progress?: number }; ts?: string; event_id?: number }
  | { type: "workflow_progress"; data: { percent: number }; ts?: string; event_id?: number }
  | { type: "workflow_step"; data: { current: number; total: number }; ts?: string; event_id?: number }
  | { type: "kpi_update"; data: KPIState; ts?: string; event_id?: number }
  | { type: "completed"; data: { success?: boolean; kpis?: KPIState; findings_count?: number; artifacts_count?: number; duration_seconds?: number }; ts?: string; event_id?: number }
  | { type: "artifacts_ready"; data: { artifacts: string[] }; ts?: string; event_id?: number }
  | { type: "warning"; data: { title?: string; message?: string; action?: string; category?: string }; ts?: string; event_id?: number }
  | { type: "sequence"; data: { sequence: string[] }; ts?: string; event_id?: number }
  | { type: "log"; text?: string; data?: { text?: string }; ts?: string; event_id?: number }
  | { type: "command"; cmd?: string; data?: { cmd?: string }; ts?: string; event_id?: number }
  | { type: "error"; data: { error?: string; message?: string }; ts?: string; event_id?: number }
  | { type: "message"; data?: unknown; ts?: string; event_id?: number }
  | { type: "end"; data?: unknown; ts?: string; event_id?: number }
  | { type: string; [key: string]: unknown }

export interface StreamHandlers {
  onEvent?: (event: SSEEvent) => void
  onError?: (event: Event) => void
}

export interface ArtifactListResponse {
  result?: {
    artifacts: { artifact_id: string; path: string; exists: boolean }[]
  }
}

export interface JsonRpcResponse<T> {
  result?: T
  error?: { code: number; message: string }
}

class A2AClient {
  uploadFile(file: File) {
    const formData = new FormData()
    formData.append("file", file)
    return request<UploadResponse>(`${BASE_URL}/a2a/upload`, {
      method: "POST",
      body: formData,
    })
  }

  listArtifacts(taskId: string) {
    return request<JsonRpcResponse<{ artifacts: { artifact_id: string; path: string; exists: boolean }[] }>>(`${BASE_URL}/a2a`, {
      method: "POST",
      body: JSON.stringify({
        jsonrpc: "2.0",
        id: `artifacts_${Date.now()}`,
        method: "artifacts.list",
        params: { task_id: taskId },
      }),
    })
  }

  startTask(payload: StartTaskPayload) {
    return request<StartTaskResponse>(`${BASE_URL}/a2a/start`, {
      method: "POST",
      body: JSON.stringify(payload),
    })
  }

  cancelTask(taskId: string) {
    return request<CancelTaskResponse>(`${BASE_URL}/a2a/task/${taskId}/cancel`, {
      method: "POST",
    })
  }

  getTaskSnapshot(taskId: string) {
    return request<{ task_id: string; status: string; [key: string]: unknown }>(`${BASE_URL}/a2a/task/${taskId}`)
  }

  getConflicts(taskId: string, params: Partial<Record<"severity" | "status" | "category" | "q", string>> = {}) {
    const url = buildUrl(`/a2a/task/${taskId}/conflicts`, params)
    return request<ConflictListResponse>(url)
  }

  getDocument(taskId: string) {
    return request<DocumentResponse>(`${BASE_URL}/a2a/task/${taskId}/document`)
  }

  getAnnotations(taskId: string) {
    return request<AnnotationResponse>(`${BASE_URL}/a2a/task/${taskId}/annotations`)
  }

  listFeedback(taskId: string) {
    return request<FeedbackListResponse>(`${BASE_URL}/a2a/task/${taskId}/feedback`)
  }

  createFeedback(
    taskId: string,
    payload: Partial<{
      conflict_id: string
      conflict_title?: string
      feedback_type: string
      is_correct?: boolean
      rating?: number
      comment?: string
      correction?: string
      suggestion?: string
      reviewer?: string
    }>,
  ) {
    return request<FeedbackEntry>(`${BASE_URL}/a2a/task/${taskId}/feedback`, {
      method: "POST",
      body: JSON.stringify(payload),
    })
  }

  getFeedbackStats(taskId: string) {
    return request<{
      totalFeedback: number
      accuracyRate: number
      avgRating: number
      pendingReviews: number
      implementedSuggestions: number
    }>(`${BASE_URL}/a2a/task/${taskId}/feedback/stats`)
  }

  exportTrainingData(taskId: string) {
    return request<{
      status: string
      task_id: string
      training_file: string
      findings_count: number
      feedback_count: number
    }>(`${BASE_URL}/a2a/task/${taskId}/export_training`, {
      method: "POST",
    })
  }

  getHistory(filters: HistoryFilters = {}) {
    const url = buildUrl("/a2a/history", filters)
    return request<HistoryListResponse>(url)
  }

  getHistoryRun(taskId: string) {
    return request<HistoryRun>(`${BASE_URL}/a2a/history/${taskId}`)
  }

  rerunHistory(taskId: string) {
    return request<RerunResponse>(`${BASE_URL}/a2a/history/${taskId}/rerun`, {
      method: "POST",
    })
  }

  getKnowledge() {
    return request<KnowledgeResponse>(`${BASE_URL}/a2a/memory/knowledge`)
  }

  getTrainingData() {
    return request<TrainingDataResponse>(`${BASE_URL}/a2a/memory/training`)
  }

  optimizeMemory() {
    return request<{ status: string; started_at?: string }>(`${BASE_URL}/a2a/memory/optimize`, {
      method: "POST",
    })
  }

  exportMemory() {
    return request<{ data: string }>(`${BASE_URL}/a2a/memory/export`)
  }

  importMemory(data: string) {
    return request<{ status: string }>(`${BASE_URL}/a2a/memory/import`, {
      method: "POST",
      body: JSON.stringify({ data }),
    })
  }

  streamEvents(taskId: string, handlers: StreamHandlers = {}) {
    const url = `${BASE_URL}/a2a/events/${taskId}`
    const eventSource = new EventSource(url)

    const dispatch = (event: MessageEvent<string>, explicitType?: string) => {
      let eventType = explicitType ?? event.type ?? "message"
      const eventId = Number(event.lastEventId ?? NaN)
      try {
        const parsed = event.data ? JSON.parse(event.data) : {}
        const isObject = typeof parsed === "object" && parsed !== null

        if (!explicitType && isObject) {
          const innerType = (parsed as Record<string, unknown>).type
          if (typeof innerType === "string" && innerType.trim().length > 0) {
            eventType = innerType
          }
        }

        const payload: SSEEvent = isObject
          ? { ...(parsed as Record<string, unknown>), type: eventType }
          : { type: eventType, data: parsed }

        if (!Number.isNaN(eventId)) {
          payload.event_id = eventId
        }

        handlers.onEvent?.(payload)
      } catch {
        const fallback: SSEEvent = { type: eventType, data: event.data }
        if (!Number.isNaN(eventId)) {
          fallback.event_id = eventId
        }
        handlers.onEvent?.(fallback)
      }
    }

    eventSource.onmessage = (event) => dispatch(event as MessageEvent<string>)

    const namedEvents = [
      "task_started",
      "agent_status",
      "kpi_update",
      "artifact",
      "completed",
      "error",
      "heartbeat",
      "warning",
      "sequence",
      "log",
      "end",
    ]
    namedEvents.forEach((eventName) => {
      eventSource.addEventListener(eventName, (event) => dispatch(event as MessageEvent<string>, eventName))
    })

    if (handlers.onError) {
      eventSource.onerror = handlers.onError
    }

    return eventSource
  }
}

export const a2aClient = new A2AClient()

export type { KnowledgeEntry as KnowledgeEntry, TrainingDataEntry as TrainingDataEntry, HistoryRun }
