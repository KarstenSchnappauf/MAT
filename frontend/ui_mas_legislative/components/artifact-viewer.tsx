"use client"

import { useState, useEffect } from "react"
import { Download, FileText, CheckCircle } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { BASE_URL, a2aClient } from "@/lib/a2aClient"

interface Artifact {
  artifact_id: string
  path: string
  exists: boolean
}

export function ArtifactViewer({ taskId }: { taskId: string | null }) {
  const [artifacts, setArtifacts] = useState<Artifact[]>([])
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    if (!taskId) {
      setArtifacts([])
      return
    }

    const loadArtifacts = async () => {
      setLoading(true)
      try {
        const response = await a2aClient.listArtifacts(taskId)
        if (response?.result?.artifacts) {
          setArtifacts(response.result.artifacts)
        } else {
          setArtifacts([])
        }
      } catch (error) {
        console.error("Failed to load artifacts:", error)
        setArtifacts([])
      } finally {
        setLoading(false)
      }
    }

    loadArtifacts()

    // Listen for artifacts-ready events to auto-reload
    const handleArtifactsReady = (event: CustomEvent<{ taskId?: string }>) => {
      if (event.detail?.taskId === taskId) {
        console.log('[ArtifactViewer] Artifacts ready, reloading...')
        loadArtifacts()
      }
    }

    const handleTaskCompleted = (event: CustomEvent<{ taskId?: string }>) => {
      if (event.detail?.taskId === taskId) {
        console.log('[ArtifactViewer] Task completed, reloading artifacts...')
        setTimeout(() => loadArtifacts(), 1000) // Slight delay to ensure files are written
      }
    }

    window.addEventListener('artifacts-ready', handleArtifactsReady as EventListener)
    window.addEventListener('task-completed', handleTaskCompleted as EventListener)

    return () => {
      window.removeEventListener('artifacts-ready', handleArtifactsReady as EventListener)
      window.removeEventListener('task-completed', handleTaskCompleted as EventListener)
    }
  }, [taskId])

  const downloadArtifact = (artifactId: string) => {
    const url = `${BASE_URL}/a2a/download/${taskId}/${artifactId}`
    window.open(url, "_blank")
  }

  const getArtifactIcon = (artifactId: string) => {
    if (artifactId.includes("md")) return <FileText className="h-4 w-4" />
    if (artifactId.includes("pdf")) return <FileText className="h-4 w-4 text-red-500" />
    return <FileText className="h-4 w-4" />
  }

  const getArtifactName = (artifactId: string) => {
    const names: Record<string, string> = {
      "pdf_input": "Original Input Document (PDF)",
      "report_md": "Analysis Report (Markdown)",
      "report_pdf": "Analysis Report (PDF)",
      "audit_jsonl": "Audit Log (JSONL)",
      "eval_csv": "Evaluation Results (CSV)"
    }
    return names[artifactId] || artifactId
  }

  if (!taskId) {
    return null
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Download className="h-5 w-5" />
          Analysis Artifacts
        </CardTitle>
        <CardDescription>
          {loading ? "Loading artifacts..." : `${artifacts.length} artifact(s) available`}
        </CardDescription>
      </CardHeader>
      <CardContent>
        {loading && (
          <div className="text-center py-4">
            <p className="text-muted-foreground">Loading artifacts...</p>
          </div>
        )}

        {!loading && artifacts.length === 0 && (
          <div className="text-center py-4">
            <p className="text-muted-foreground">No artifacts available yet</p>
          </div>
        )}

        {!loading && artifacts.length > 0 && (
          <div className="space-y-2">
            {artifacts.map((artifact) => (
              <div
                key={artifact.artifact_id}
                className="flex items-center justify-between p-3 border rounded-lg hover:bg-muted/50 transition-colors"
              >
                <div className="flex items-center gap-3">
                  {getArtifactIcon(artifact.artifact_id)}
                  <div>
                    <p className="font-medium">{getArtifactName(artifact.artifact_id)}</p>
                    {artifact.exists ? (
                      <Badge variant="outline" className="text-xs">
                        <CheckCircle className="h-3 w-3 mr-1" />
                        Ready
                      </Badge>
                    ) : (
                      <Badge variant="outline" className="text-xs text-muted-foreground">
                        Pending
                      </Badge>
                    )}
                  </div>
                </div>

                {artifact.exists && (
                  <div className="flex gap-2">
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => downloadArtifact(artifact.artifact_id)}
                    >
                      <Download className="h-3 w-3 mr-1" />
                      Download
                    </Button>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  )
}

