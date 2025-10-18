const BASE_URL = process.env.NEXT_PUBLIC_A2A_BASE_URL ?? "http://localhost:8080"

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
  const response = await fetch(path, {
    ...fetchOptions,
    headers: {
      ...(fetchOptions.headers || {}),
      ...(fetchOptions.body instanceof FormData
        ? {}
        : { "Content-Type": "application/json", Accept: "application/json" }),
    },
  })

  if (!response.ok) {
    const message = await response.text().catch(() => response.statusText)
    throw new Error(message || `Request failed with status ${response.status}`)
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

export interface SSEEvent<T = unknown> {
  type: string
  data?: T
  ts?: string
}

export interface StreamHandlers {
  onEvent?: (event: SSEEvent) => void
  onError?: (event: Event) => void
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

        handlers.onEvent?.(payload)
      } catch {
        handlers.onEvent?.({ type: eventType, data: event.data })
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

export type { KnowledgeEntry as KnowledgeEntry, TrainingDataEntry as TrainingDataEntry }
