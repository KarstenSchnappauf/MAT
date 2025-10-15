"use client"

import { useEffect, useRef, useState } from "react"

import { a2aClient, type AgentStatusEvent, type KPIState, type SSEEvent } from "./a2aClient"

type AgentState = AgentStatusEvent

interface StreamState {
  connected: boolean
  reconnecting: boolean
  reconnectAttempts: number
  error: string | null
  agents: AgentState[]
  kpis: KPIState
  lastEvent?: SSEEvent
}

const INITIAL_STATE: StreamState = {
  connected: false,
  reconnecting: false,
  reconnectAttempts: 0,
  error: null,
  agents: [],
  kpis: { conflicts: 0, qualityIssues: 0, score: 0 },
  lastEvent: undefined,
}

export function useTaskStream(taskId: string | null): StreamState {
  const [state, setState] = useState<StreamState>(INITIAL_STATE)
  const eventSourceRef = useRef<EventSource | null>(null)
  const reconnectTimeout = useRef<ReturnType<typeof setTimeout> | null>(null)
  const pendingReconnectAttempts = useRef(0)

  useEffect(() => {
    if (!taskId) {
      if (eventSourceRef.current) {
        eventSourceRef.current.close()
        eventSourceRef.current = null
      }
      if (reconnectTimeout.current) {
        clearTimeout(reconnectTimeout.current)
        reconnectTimeout.current = null
      }
      pendingReconnectAttempts.current = 0
      setState(INITIAL_STATE)
      return
    }

    let cancelled = false

    const resetStateForNewConnection = () => {
      setState((prev) => ({
        ...INITIAL_STATE,
        reconnectAttempts: prev.reconnectAttempts,
      }))
    }

    const scheduleReconnect = () => {
      if (cancelled) return
      if (pendingReconnectAttempts.current >= 5) {
        setState((prev) => ({
          ...prev,
          reconnecting: false,
          connected: false,
          error: "Verbindung konnte nicht wiederhergestellt werden.",
        }))
        return
      }

      pendingReconnectAttempts.current += 1
      const delay = Math.min(1000 * pendingReconnectAttempts.current, 5000)
      setState((prev) => ({
        ...prev,
        reconnecting: true,
        reconnectAttempts: pendingReconnectAttempts.current,
      }))

      reconnectTimeout.current = setTimeout(() => {
        reconnectTimeout.current = null
        connect()
      }, delay)
    }

    const handleEvent = (event: SSEEvent) => {
      if (event.type === "end" && eventSourceRef.current) {
        eventSourceRef.current.close()
        eventSourceRef.current = null
      }

      setState((prev) => {
        let nextAgents = prev.agents
        let nextKpis = prev.kpis
        let nextError = prev.error
        let nextConnected = prev.connected
        let nextReconnecting = prev.reconnecting

        if (event.type === "agent_status" && event.data) {
          const agentData = event.data as Partial<AgentStatusEvent> & { agent?: string }
          const agentId =
            typeof agentData.id === "string" && agentData.id.trim().length > 0
              ? agentData.id
              : typeof agentData.agent === "string"
                ? agentData.agent
                : null

          if (agentId) {
            const normalizedAgent: AgentStatusEvent = {
              id: agentId,
              name: typeof agentData.name === "string" ? agentData.name : undefined,
              status:
                agentData.status && typeof agentData.status === "string"
                  ? agentData.status
                  : "running",
              progress:
                typeof agentData.progress === "number"
                  ? agentData.progress
                  : 0,
            }

            const existingIndex = prev.agents.findIndex((agent) => agent.id === agentId)

            if (existingIndex === -1) {
              nextAgents = [...prev.agents, normalizedAgent]
            } else {
              nextAgents = prev.agents.map((agent, index) =>
                index === existingIndex
                  ? {
                      ...agent,
                      ...normalizedAgent,
                      progress:
                        normalizedAgent.progress > 0
                          ? normalizedAgent.progress
                          : agent.progress,
                    }
                  : agent,
              )
            }
          }
        }

        if (event.type === "kpi_update" && event.data) {
          const kpiData = event.data as KPIState
          nextKpis = { ...prev.kpis, ...kpiData }
        }

        if (event.type === "completed" && event.data) {
          const completedData = event.data as { success?: boolean; kpis?: KPIState }
          if (completedData.kpis) {
            nextKpis = { ...nextKpis, ...completedData.kpis }
          }

          if (prev.agents.length > 0) {
            const success = completedData.success !== false
            nextAgents = prev.agents.map((agent) => ({
              ...agent,
              status: success ? "completed" : "error",
              progress: success ? 100 : agent.progress,
            }))
          }
        }

        if (event.type === "error" && event.data) {
          const errorMessage =
            typeof event.data === "string"
              ? event.data
              : typeof (event.data as { message?: string }).message === "string"
                ? (event.data as { message?: string }).message
                : null
          nextError = errorMessage ?? prev.error
        }

        if (event.type !== "error" && nextError && event.type !== "heartbeat") {
          nextError = null
        }

        if (event.type === "end" || event.type === "completed") {
          nextConnected = false
          nextReconnecting = false
        }

        return {
          ...prev,
          agents: nextAgents,
          kpis: nextKpis,
          error: nextError,
          connected: nextConnected,
          reconnecting: nextReconnecting,
          lastEvent: event,
        }
      })
    }

    const handleError = () => {
      if (cancelled) return

      if (eventSourceRef.current?.readyState === EventSource.CLOSED) {
        if (eventSourceRef.current) {
          eventSourceRef.current.close()
          eventSourceRef.current = null
        }
        setState((prev) => ({
          ...prev,
          connected: false,
          reconnecting: false,
        }))
        return
      }

      setState((prev) => ({
        ...prev,
        connected: false,
        reconnecting: true,
        error: "Verbindung unterbrochen",
      }))
      if (eventSourceRef.current) {
        eventSourceRef.current.close()
        eventSourceRef.current = null
      }
      scheduleReconnect()
    }

    const connect = () => {
      if (cancelled) return
      if (eventSourceRef.current) {
        eventSourceRef.current.close()
        eventSourceRef.current = null
      }

      resetStateForNewConnection()

      try {
        const source = a2aClient.streamEvents(taskId, {
          onEvent: handleEvent,
          onError: handleError,
        })

        source.onopen = () => {
          pendingReconnectAttempts.current = 0
          setState((prev) => ({
            ...prev,
            connected: true,
            reconnecting: false,
            error: null,
          }))
        }

        eventSourceRef.current = source
      } catch (error) {
        setState((prev) => ({
          ...prev,
          error: error instanceof Error ? error.message : "Unbekannter Verbindungsfehler",
        }))
        scheduleReconnect()
      }
    }

    connect()

    return () => {
      cancelled = true
      if (eventSourceRef.current) {
        eventSourceRef.current.close()
        eventSourceRef.current = null
      }
      if (reconnectTimeout.current) {
        clearTimeout(reconnectTimeout.current)
        reconnectTimeout.current = null
      }
      pendingReconnectAttempts.current = 0
      setState(INITIAL_STATE)
    }
  }, [taskId])

  return state
}
