/**
 * Session Manager for MAS Legislative System
 * Handles persistent state across page reloads
 */

export interface SessionState {
  currentTaskId: string | null
  selectedAgents: string[]
  analysisPrompt: string
  analysisMode: string
  uploadedFiles: UploadedFile[]
  startTime: string | null
  status: "idle" | "uploading" | "analyzing" | "completed" | "error"
  lastUpdated: string
}

export interface UploadedFile {
  id: string
  name: string
  size: number
  fileId: string
  status: "uploading" | "completed" | "error"
}

const SESSION_KEY = "mas_session_v1"
const SESSION_TIMEOUT_MS = 24 * 60 * 60 * 1000 // 24 hours

/**
 * Save current session to localStorage
 */
export function saveSession(state: Partial<SessionState>): void {
  try {
    const existing = loadSession()
    const updated: SessionState = {
      ...existing,
      ...state,
      lastUpdated: new Date().toISOString()
    }
    localStorage.setItem(SESSION_KEY, JSON.stringify(updated))
    console.log("[SessionManager] Session saved:", {
      taskId: updated.currentTaskId,
      agents: updated.selectedAgents,
      status: updated.status
    })
  } catch (error) {
    console.error("[SessionManager] Failed to save session:", error)
  }
}

/**
 * Load session from localStorage
 */
export function loadSession(): SessionState {
  try {
    const stored = localStorage.getItem(SESSION_KEY)
    if (!stored) {
      return getDefaultSession()
    }

    const session: SessionState = JSON.parse(stored)
    
    // Check if session is expired
    const lastUpdated = new Date(session.lastUpdated)
    const now = new Date()
    const age = now.getTime() - lastUpdated.getTime()
    
    if (age > SESSION_TIMEOUT_MS) {
      console.log("[SessionManager] Session expired, clearing")
      clearSession()
      return getDefaultSession()
    }

    console.log("[SessionManager] Session loaded:", {
      taskId: session.currentTaskId,
      agents: session.selectedAgents,
      status: session.status,
      age_minutes: Math.round(age / 60000)
    })

    return session
  } catch (error) {
    console.error("[SessionManager] Failed to load session:", error)
    return getDefaultSession()
  }
}

/**
 * Clear session from localStorage
 */
export function clearSession(): void {
  try {
    localStorage.removeItem(SESSION_KEY)
    console.log("[SessionManager] Session cleared")
  } catch (error) {
    console.error("[SessionManager] Failed to clear session:", error)
  }
}

/**
 * Update specific session fields
 */
export function updateSession(updates: Partial<SessionState>): void {
  saveSession(updates)
}

/**
 * Get default session state
 */
function getDefaultSession(): SessionState {
  return {
    currentTaskId: null,
    selectedAgents: [],
    analysisPrompt: "",
    analysisMode: "intelligent",
    uploadedFiles: [],
    startTime: null,
    status: "idle",
    lastUpdated: new Date().toISOString()
  }
}

/**
 * Check if there's an active session
 */
export function hasActiveSession(): boolean {
  const session = loadSession()
  return !!(session.currentTaskId && session.status === "analyzing")
}

/**
 * Get session status
 */
export function getSessionStatus(): SessionState["status"] {
  const session = loadSession()
  return session.status
}

/**
 * Validate session against backend
 */
export async function validateSession(taskId: string): Promise<boolean> {
  try {
    // Reuse frontend API base URL
    const { BASE_URL } = await import("./a2aClient")
    const response = await fetch(`${BASE_URL}/a2a/task/${taskId}`)
    if (response.status === 404) {
      console.log(`[SessionManager] Task ${taskId} not found in backend, invalid session`)
      return false
    }
    if (!response.ok) {
      console.log(`[SessionManager] Task validation failed with status ${response.status}`)
      return false
    }
    const data = await response.json()
    console.log(`[SessionManager] Task ${taskId} validated successfully`, data.status)
    return true
  } catch (error) {
    console.error(`[SessionManager] Failed to validate task ${taskId}:`, error)
    return false
  }
}

