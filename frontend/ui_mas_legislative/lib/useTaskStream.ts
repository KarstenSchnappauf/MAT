"use client"

import { useEffect, useState, useRef, useCallback } from "react"
import { BASE_URL, SSEEvent, a2aClient } from "./a2aClient"

export interface AgentStatus {
  id: string
  status: "idle" | "running" | "completed" | "error"
  progress: number
}

export interface KPIs {
  conflicts: number
  qualityIssues: number
  score: number
}

export interface TaskLogEntry {
  id: string
  text: string
  ts?: string
}

export interface TaskStreamState {
  connected: boolean
  reconnecting: boolean
  reconnectAttempts: number
  agents: AgentStatus[]
  selectedAgents: string[]
  kpis: KPIs
  lastEvent: SSEEvent | null
  error: string | null
  workflowStep: number
  workflowTotal: number
  lastWorkflowPercent: number
  logs: TaskLogEntry[]
  completion?: CompletionState | null
}

export const MAX_RECONNECT_ATTEMPTS = 10
const RECONNECT_DELAY_MS = 2000
const POLLING_INTERVAL_MS = 5000 // Fallback polling every 5 seconds
const HEARTBEAT_TIMEOUT_MS = 60000 // 60 seconds without events triggers reconnect
const MAX_LOG_ENTRIES = 1200

// Track completed task data so UI can access metrics even if polling snapshot
export interface CompletionState {
  success: boolean
  kpis?: KPIs
  findings_count?: number
  artifacts_count?: number
  duration_seconds?: number
}

export function useTaskStream(taskId: string | null): TaskStreamState {
  const [state, setState] = useState<TaskStreamState>({
    connected: false,
    reconnecting: false,
    reconnectAttempts: 0,
    agents: [],
    selectedAgents: [],
    kpis: { conflicts: 0, qualityIssues: 0, score: 0 },
    lastEvent: null,
    error: null,
    workflowStep: 0,
    workflowTotal: 0,
    lastWorkflowPercent: 0,
    logs: [],
    completion: null,
  })

  const completionRef = useRef<CompletionState | null>(null)
  const lastWarningRef = useRef<number>(0)

const normalizeStatus = (status?: string | null): "pending" | "running" | "succeeded" | "failed" | "unknown" => {
  if (!status) return "unknown"
  const lower = status.toLowerCase()
  if (["completed", "success", "succeeded"].includes(lower)) return "succeeded"
  if (["failed", "failure", "error"].includes(lower)) return "failed"
  if (["running", "analyzing", "in_progress"].includes(lower)) return "running"
  if (["queued", "pending", "waiting"].includes(lower)) return "pending"
  return "unknown"
}

  const eventSourceRef = useRef<EventSource | null>(null)
  const reconnectTimeoutRef = useRef<NodeJS.Timeout | null>(null)
  const pollingIntervalRef = useRef<NodeJS.Timeout | null>(null)
  const heartbeatTimeoutRef = useRef<NodeJS.Timeout | null>(null)
  const lastEventTimeRef = useRef<number>(Date.now())

  const stopPolling = useCallback(() => {
    if (pollingIntervalRef.current) {
      clearInterval(pollingIntervalRef.current)
      pollingIntervalRef.current = null
      console.log("[Polling] Stopped")
    }
  }, [])

  const cleanup = useCallback(() => {
    if (eventSourceRef.current) {
      eventSourceRef.current.close()
      eventSourceRef.current = null
    }
    if (reconnectTimeoutRef.current) {
      clearTimeout(reconnectTimeoutRef.current)
      reconnectTimeoutRef.current = null
    }
    if (heartbeatTimeoutRef.current) {
      clearTimeout(heartbeatTimeoutRef.current)
      heartbeatTimeoutRef.current = null
    }
    stopPolling()
  }, [stopPolling])

  const pollTaskState = useCallback(async () => {
    if (!taskId) return

    try {
      const response = await fetch(`${BASE_URL}/a2a/task/${taskId}`)
      if (!response.ok) return

      const snapshot = await response.json()
      const normalizedStatus = normalizeStatus(snapshot.status)

      // Update state from polling
      setState(prev => {
        const isFinished = normalizedStatus === "succeeded" || normalizedStatus === "failed"
        const completionData: CompletionState | null = isFinished
          ? {
              success: normalizedStatus === "succeeded",
              kpis: snapshot.kpis,
              findings_count: snapshot.findings_count,
              artifacts_count: snapshot.artifacts?.length,
              duration_seconds: snapshot.duration_seconds,
            }
          : null

        if (completionData) {
          completionRef.current = completionData
        }

        return {
          ...prev,
          agents: snapshot.agents || prev.agents,
          kpis: snapshot.kpis || prev.kpis,
          error: null,
          lastEvent: isFinished
            ? {
                type: "completed",
                data: completionData ?? { success: normalizedStatus === "succeeded" },
                ts: snapshot.finished_at,
              }
            : prev.lastEvent,
          completion: completionData ?? prev.completion,
          reconnecting: isFinished ? false : prev.reconnecting,
          reconnectAttempts: isFinished ? 0 : prev.reconnectAttempts,
        }
      })

      // Check if task completed and SSE missed it
      if (normalizedStatus === "succeeded" || normalizedStatus === "failed") {
        console.log(`[Polling] Task ${taskId} completed with status: ${normalizedStatus}`)

        const completionPayload: CompletionState = {
          success: normalizedStatus === "succeeded",
          kpis: snapshot.kpis,
          findings_count: snapshot.findings_count,
          artifacts_count: snapshot.artifacts?.length,
          duration_seconds: snapshot.duration_seconds,
        }

        completionRef.current = completionPayload

        setState(prev => ({
          ...prev,
          lastEvent: {
            type: "completed",
            data: completionPayload,
            ts: snapshot.finished_at || new Date().toISOString(),
          },
          connected: false,
          logs: [],
          completion: completionPayload,
          reconnecting: false,
          reconnectAttempts: 0,
        }))

        // Stop polling after completion
        if (pollingIntervalRef.current) {
          clearInterval(pollingIntervalRef.current)
          pollingIntervalRef.current = null
        }

        cleanup()
      }
    } catch (error) {
      console.warn("[Polling] Failed:", error)
    }
  }, [taskId, cleanup])

  const pollTaskStateRef = useRef(pollTaskState)
  useEffect(() => {
    pollTaskStateRef.current = pollTaskState
  }, [pollTaskState])

  const startPolling = useCallback(() => {
    if (pollingIntervalRef.current || completionRef.current) return

    console.log(`[Polling] Starting fallback polling for task ${taskId}`)
    pollingIntervalRef.current = setInterval(() => {
      void pollTaskStateRef.current()
    }, POLLING_INTERVAL_MS)
  }, [taskId])

  // Reset heartbeat timeout
  const resetHeartbeat = useCallback(() => {
    if (heartbeatTimeoutRef.current) {
      clearTimeout(heartbeatTimeoutRef.current)
    }

    heartbeatTimeoutRef.current = setTimeout(() => {
      console.warn("[Heartbeat] No events received for 30s, triggering reconnect")
      if (eventSourceRef.current) {
        eventSourceRef.current.close()
        setState((prev) => ({ ...prev, connected: false, reconnecting: true }))
      }
    }, HEARTBEAT_TIMEOUT_MS)
  }, [])

  // Connect to SSE
  const connect = useCallback(async () => {
    if (!taskId) return

    cleanup()

    // CRITICAL: Validate task exists BEFORE connecting SSE
    try {
      const validateResponse = await fetch(`${BASE_URL}/a2a/task/${taskId}`)
      if (validateResponse.status === 404) {
        console.error(`[SSE] Task ${taskId} not found (404), clearing localStorage`)
        localStorage.removeItem("currentTaskId")
        setState((prev) => ({
          ...prev,
          connected: false,
          reconnecting: false,
          error: "Task no longer exists. Please start a new analysis.",
        }))
        return
      }
      if (!validateResponse.ok) {
        console.error(`[SSE] Task validation failed with status ${validateResponse.status}`)
        return
      }
    } catch (err) {
      console.error(`[SSE] Failed to validate task before connecting:`, err)
      return
    }

    const url = `${BASE_URL}/a2a/events/${taskId}`
    console.log(`[SSE] Task validated, connecting to ${url}`)

    const handleError = (errorEvent: Event) => {
      const alreadyCompleted = Boolean(completionRef.current)
      const wasClosed = eventSourceRef.current?.readyState === EventSource.CLOSED

      if (eventSourceRef.current) {
        eventSourceRef.current.close()
      }

      if (alreadyCompleted || wasClosed) {
        stopPolling()
        setState((prev) => ({
          ...prev,
          connected: false,
          reconnecting: false,
          error: null,
        }))
        return
      }

      console.error("[SSE] Connection error:", errorEvent)

      // Check if task exists - if 404, clear localStorage
      fetch(`${BASE_URL}/a2a/task/${taskId}`)
        .then(res => {
          if (res.status === 404) {
            console.error(`[SSE] Task ${taskId} not found (404), clearing localStorage`)
            localStorage.removeItem("currentTaskId")
            setState((prev) => ({
              ...prev,
              connected: false,
              reconnecting: false,
              error: "Task no longer exists. Please start a new analysis.",
            }))
            return
          }
        })
        .catch(() => {
          // Network error, continue with reconnect logic
        })

      setState((prev) => {
        const newAttempts = prev.reconnectAttempts + 1

        if (newAttempts >= MAX_RECONNECT_ATTEMPTS) {
          console.error(`[SSE] Max reconnect attempts reached, switching to polling`)
          return {
            ...prev,
            connected: false,
            reconnecting: false,
            error: "SSE connection failed, using polling fallback",
            reconnectAttempts: newAttempts,
          }
        }

        // Immediately ensure polling continues while we try to reconnect
        startPolling()

        const delay = RECONNECT_DELAY_MS * Math.min(newAttempts, 5)
        if (reconnectTimeoutRef.current) {
          clearTimeout(reconnectTimeoutRef.current)
        }
        reconnectTimeoutRef.current = setTimeout(() => {
          console.log(`[SSE] Reconnecting in ${delay}ms (attempt ${newAttempts + 1})`)
          if (
            (!eventSourceRef.current || eventSourceRef.current.readyState === EventSource.CLOSED) &&
            taskId
          ) {
            connect()
          }
        }, delay)

        return {
          ...prev,
          connected: false,
          reconnecting: true,
          reconnectAttempts: newAttempts,
        }
      })
    }

    const es = a2aClient.streamEvents(taskId, {
      onEvent: (data) => {
        lastEventTimeRef.current = Date.now()
        resetHeartbeat()

        if (data.type === "heartbeat") {
          return
        }

        if (data.type === "task_started") {
          completionRef.current = null
          setState(prev => ({
            ...prev,
            logs: [],
            lastEvent: data,
            completion: null,
          }))
        } else if (data.type === "agent_status" && data.data) {
          setState((prev) => {
            const nextAgents = [...prev.agents]
            const idx = nextAgents.findIndex((agent) => agent.id === data.data.agent)
            if (idx >= 0) {
              nextAgents[idx] = {
                ...nextAgents[idx],
                status: data.data.status as AgentStatus["status"],
                progress: data.data.progress ?? nextAgents[idx].progress,
              }
            } else {
              nextAgents.push({
                id: data.data.agent,
                status: data.data.status as AgentStatus["status"],
                progress: data.data.progress ?? 0,
              })
            }

            return {
              ...prev,
              agents: nextAgents,
              workflowStep: Math.max(prev.workflowStep, idx >= 0 ? idx + 1 : nextAgents.length),
              lastEvent: data,
            }
          })
        } else if (data.type === "agent_selected") {
          setState((prev) => ({
            ...prev,
            selectedAgents: data.data.agents || [],
            lastEvent: data,
          }))
        } else if (data.type === "kpi_update" && data.data) {
          setState((prev) => ({
            ...prev,
            kpis: {
              conflicts: data.data.conflicts ?? prev.kpis.conflicts,
              qualityIssues: data.data.qualityIssues ?? prev.kpis.qualityIssues,
              score: data.data.score ?? prev.kpis.score,
            },
            lastEvent: data,
          }))
        } else if (data.type === "workflow_step") {
          setState((prev) => ({
            ...prev,
            workflowStep: data.data.current,
            workflowTotal: data.data.total,
            lastEvent: data,
          }))
        } else if (data.type === "workflow_progress") {
          setState((prev) => ({
            ...prev,
            lastWorkflowPercent: data.data.percent,
            lastEvent: data,
          }))
        } else if (data.type === "completed") {
          console.log(`[SSE] Task ${taskId} completed:`, data.data)
          const completionPayload: CompletionState = {
            success: data.data?.success !== false,
            kpis: data.data?.kpis,
            findings_count: data.data?.findings_count,
            artifacts_count: data.data?.artifacts_count,
            duration_seconds: data.data?.duration_seconds,
          }

          completionRef.current = completionPayload
          stopPolling()

          setState(prev => ({
            ...prev,
            logs: [],
            lastEvent: data,
            connected: false,
            reconnecting: false,
            reconnectAttempts: 0,
            kpis: completionPayload.kpis
              ? {
                  conflicts: completionPayload.kpis.conflicts ?? prev.kpis.conflicts,
                  qualityIssues: completionPayload.kpis.qualityIssues ?? prev.kpis.qualityIssues,
                  score: completionPayload.kpis.score ?? prev.kpis.score,
                }
              : prev.kpis,
            completion: completionPayload,
            error: null,
          }))

          if (eventSourceRef.current) {
            eventSourceRef.current.close()
            eventSourceRef.current = null
          }

          cleanup()
        } else if (data.type === "warning") {
          const now = Date.now()
          if (now - lastWarningRef.current > 5000) {
            window.dispatchEvent(new CustomEvent('backend-warning', {
              detail: data.data ?? {},
            }))
            lastWarningRef.current = now
          }
          setState((prev) => ({
            ...prev,
            lastEvent: data,
          }))
        } else if (data.type === "log") {
          const logText = typeof data.text === "string"
            ? data.text
            : typeof data.data === "object" && data.data && "text" in data.data && typeof (data.data as Record<string, unknown>).text === "string"
              ? (data.data as Record<string, unknown>).text as string
              : ""

          if (logText.trim().length === 0) {
            setState((prev) => ({
              ...prev,
              lastEvent: data,
            }))
            return
          }

          const timestamp = data.ts
          const lines = logText.split(/\r?\n/)

          setState((prev) => {
            const newEntries = lines
              .filter((line) => line.trim().length > 0)
              .map((line, index) => ({
                id: `${Date.now()}-${index}-${Math.random().toString(36).slice(2, 8)}`,
                text: line,
                ts: timestamp,
              }))

            if (newEntries.length === 0) {
              return {
                ...prev,
                lastEvent: data,
              }
            }

            const merged = [...prev.logs, ...newEntries]
            const trimmed = merged.length > MAX_LOG_ENTRIES ? merged.slice(-MAX_LOG_ENTRIES) : merged

            return {
              ...prev,
              logs: trimmed,
              lastEvent: data,
            }
          })
        } else {
          setState((prev) => ({
            ...prev,
            lastEvent: data,
          }))
        }
      },
      onError: handleError,
    })

    eventSourceRef.current = es

    es.onopen = () => {
      console.log(`[SSE] Connected to task ${taskId}`)
      setState((prev) => ({
        ...prev,
        connected: true,
        reconnecting: false,
        reconnectAttempts: 0,
        error: null,
      }))
      lastEventTimeRef.current = Date.now()
      resetHeartbeat()
      stopPolling() // Stop polling when SSE is active
    }

    es.onerror = handleError
  }, [taskId, cleanup, resetHeartbeat, stopPolling, startPolling])

  const connectRef = useRef(connect)
  useEffect(() => {
    connectRef.current = connect
  }, [connect])

  const cleanupRef = useRef(cleanup)
  useEffect(() => {
    cleanupRef.current = cleanup
  }, [cleanup])

  const startPollingRef = useRef(startPolling)
  useEffect(() => {
    startPollingRef.current = startPolling
  }, [startPolling])

  useEffect(() => {
    if (!taskId) {
      cleanupRef.current()
      setState((prev) => ({
        ...prev,
        connected: false,
        reconnecting: false,
        reconnectAttempts: 0,
        logs: [],
      }))
      return
    }

    connectRef.current()
    startPollingRef.current()

    return () => {
      cleanupRef.current()
    }
  }, [taskId, startPolling])

  return state
}
