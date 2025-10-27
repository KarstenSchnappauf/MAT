"use client"

import { useState, useEffect, useCallback } from "react"
import { useRouter } from "next/navigation"
import { Save, RotateCcw, Download, Upload, Info, ArrowLeft } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Label } from "@/components/ui/label"
import { Input } from "@/components/ui/input"
import { Switch } from "@/components/ui/switch"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Separator } from "@/components/ui/separator"
import { Badge } from "@/components/ui/badge"
import { useToast } from "@/components/ui/toast"
import { HistoryPanel } from "@/components/history/history-panel"

interface SettingsConfig {
  // Analysis
  analysis_mode: "standard" | "detailed" | "intelligent"
  enable_reflection: boolean
  max_reflection_iterations: number
  reasoning_force: boolean
  
  // Retrieval
  top_k: number
  enable_reranker: boolean
  reranker_topn: number
  enable_hyde: boolean
  hyde_blend_alpha: number
  
  // Evidence
  require_pinpoint: boolean
  require_canonical: boolean
  strict_dual_evidence: boolean
  require_ecli_rn: boolean
  
  // Budget
  budget_auto_approve: boolean
  supervisor_pdf_calls: number
  supervisor_qdrant_calls: number
  supervisor_web_calls: number
  
  // Memory
  enable_memory_semantic: boolean
  enable_memory_episodic: boolean
  enable_memory_procedural: boolean
  
  // Report
  report_min_confidence: number
  report_gating_enabled: boolean
  report_dedup_enabled: boolean
  
  // Advanced
  enable_deep_web: boolean
  enable_splade: boolean
  enable_colbert: boolean
  telemetry_enabled: boolean
}

type BackendSettings = {
  ENABLE_REFLECTION?: number
  MAX_REFLECTION_ITERATIONS?: number
  REASONING_FORCE?: number
  TOP_K?: number
  ENABLE_RERANKER?: number
  RERANKER_TOPN?: number
  ENABLE_HYDE?: number
  HYDE_BLEND_ALPHA?: number
  REQUIRE_PINPOINT?: number
  REQUIRE_CANONICAL?: number
  STRICT_DUAL_EVIDENCE?: number
  REQUIRE_ECLI_RN?: number
  BUDGET_AUTO_APPROVE?: number
  SUPERVISOR_PDF_CALLS?: number
  SUPERVISOR_QDRANT_CALLS?: number
  SUPERVISOR_WEB_CALLS?: number
  ENABLE_MEMORY_SEMANTIC?: number
  ENABLE_MEMORY_EPISODIC?: number
  ENABLE_MEMORY_PROCEDURAL?: number
  REPORT_MIN_CONFIDENCE?: number
  REPORT_GATING_ENABLED?: number
  REPORT_DEDUP_ENABLED?: number
  ENABLE_DEEP_WEB?: number
  ENABLE_SPLADE?: number
  ENABLE_COLBERT?: number
  TELEMETRY_ENABLED?: number
  ANALYSIS_MODE?: SettingsConfig["analysis_mode"]
  MAX_REFLECTION_ITERATIONS_LIMIT?: number
}

const A2A_ENDPOINT = "http://localhost:8080/a2a"

const parseBooleanFlag = (value: number | undefined, fallback: boolean) =>
  value === undefined ? fallback : value === 1

const defaultSettings: SettingsConfig = {
  analysis_mode: "intelligent",
  enable_reflection: true,
  max_reflection_iterations: 2,
  reasoning_force: true,
  
  top_k: 16,
  enable_reranker: true,
  reranker_topn: 15,
  enable_hyde: true,
  hyde_blend_alpha: 0.7,
  
  require_pinpoint: true,
  require_canonical: true,
  strict_dual_evidence: true,
  require_ecli_rn: true,
  
  budget_auto_approve: true,
  supervisor_pdf_calls: 24,
  supervisor_qdrant_calls: 16,
  supervisor_web_calls: 2,
  
  enable_memory_semantic: true,
  enable_memory_episodic: true,
  enable_memory_procedural: true,
  
  report_min_confidence: 0.5,
  report_gating_enabled: true,
  report_dedup_enabled: true,
  
  enable_deep_web: false,
  enable_splade: true,
  enable_colbert: true,
  telemetry_enabled: true,
}

export default function SettingsPage() {
  const router = useRouter()
  const { addToast } = useToast()
  const [settings, setSettings] = useState<SettingsConfig>(defaultSettings)
  const [hasChanges, setHasChanges] = useState(false)
  const [loading, setLoading] = useState(false)

  const mapBackendToUI = useCallback((backend: BackendSettings): Partial<SettingsConfig> => ({
    analysis_mode: (backend.ANALYSIS_MODE as SettingsConfig["analysis_mode"]) ?? defaultSettings.analysis_mode,
    enable_reflection: parseBooleanFlag(backend.ENABLE_REFLECTION, defaultSettings.enable_reflection),
    max_reflection_iterations: backend.MAX_REFLECTION_ITERATIONS ?? defaultSettings.max_reflection_iterations,
    reasoning_force: parseBooleanFlag(backend.REASONING_FORCE, defaultSettings.reasoning_force),
    top_k: backend.TOP_K ?? defaultSettings.top_k,
    enable_reranker: parseBooleanFlag(backend.ENABLE_RERANKER, defaultSettings.enable_reranker),
    reranker_topn: backend.RERANKER_TOPN ?? defaultSettings.reranker_topn,
    enable_hyde: parseBooleanFlag(backend.ENABLE_HYDE, defaultSettings.enable_hyde),
    hyde_blend_alpha: backend.HYDE_BLEND_ALPHA ?? defaultSettings.hyde_blend_alpha,
    require_pinpoint: parseBooleanFlag(backend.REQUIRE_PINPOINT, defaultSettings.require_pinpoint),
    require_canonical: parseBooleanFlag(backend.REQUIRE_CANONICAL, defaultSettings.require_canonical),
    strict_dual_evidence: parseBooleanFlag(backend.STRICT_DUAL_EVIDENCE, defaultSettings.strict_dual_evidence),
    require_ecli_rn: parseBooleanFlag(backend.REQUIRE_ECLI_RN, defaultSettings.require_ecli_rn),
    budget_auto_approve: parseBooleanFlag(backend.BUDGET_AUTO_APPROVE, defaultSettings.budget_auto_approve),
    supervisor_pdf_calls: backend.SUPERVISOR_PDF_CALLS ?? defaultSettings.supervisor_pdf_calls,
    supervisor_qdrant_calls: backend.SUPERVISOR_QDRANT_CALLS ?? defaultSettings.supervisor_qdrant_calls,
    supervisor_web_calls: backend.SUPERVISOR_WEB_CALLS ?? defaultSettings.supervisor_web_calls,
    enable_memory_semantic: parseBooleanFlag(backend.ENABLE_MEMORY_SEMANTIC, defaultSettings.enable_memory_semantic),
    enable_memory_episodic: parseBooleanFlag(backend.ENABLE_MEMORY_EPISODIC, defaultSettings.enable_memory_episodic),
    enable_memory_procedural: parseBooleanFlag(backend.ENABLE_MEMORY_PROCEDURAL, defaultSettings.enable_memory_procedural),
    report_min_confidence: backend.REPORT_MIN_CONFIDENCE ?? defaultSettings.report_min_confidence,
    report_gating_enabled: parseBooleanFlag(backend.REPORT_GATING_ENABLED, defaultSettings.report_gating_enabled),
    report_dedup_enabled: parseBooleanFlag(backend.REPORT_DEDUP_ENABLED, defaultSettings.report_dedup_enabled),
    enable_deep_web: parseBooleanFlag(backend.ENABLE_DEEP_WEB, defaultSettings.enable_deep_web),
    enable_splade: parseBooleanFlag(backend.ENABLE_SPLADE, defaultSettings.enable_splade),
    enable_colbert: parseBooleanFlag(backend.ENABLE_COLBERT, defaultSettings.enable_colbert),
    telemetry_enabled: parseBooleanFlag(backend.TELEMETRY_ENABLED, defaultSettings.telemetry_enabled),
  }), [])

  const loadSettings = useCallback(async () => {
    try {
      const response = await fetch(A2A_ENDPOINT, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          jsonrpc: "2.0",
          id: "settings",
          method: "settings.get",
        }),
      })
      const data = await response.json()
      if (data.result) {
        // Map backend settings to UI format
        setSettings((prev) => ({ ...prev, ...mapBackendToUI(data.result as BackendSettings) }))
      }
    } catch (error) {
      console.error("Failed to load settings:", error)
      addToast({
        variant: "destructive",
        title: "Load failed",
        description: error instanceof Error ? error.message : "Unknown error",
      })
    }
  }, [addToast, mapBackendToUI])

  const handleHistoryRerun = useCallback(
    async (taskId: string) => {
      try {
        const response = await fetch(`http://localhost:8080/a2a/history/${taskId}/rerun`, {
          method: "POST",
        })
        if (!response.ok) {
          throw new Error(`Re-run request failed (${response.status})`)
        }
        const result = await response.json()
        const newTaskId = result?.task_id
        if (newTaskId) {
          localStorage.setItem("currentTaskId", newTaskId)
          // updateSession({ // This line was removed as per the new_code, as it's not part of the HistoryPanel component
          //   currentTaskId: newTaskId,
          //   status: "analyzing",
          //   startTime: new Date().toISOString(),
          // })
          addToast({
            variant: "success",
            title: "Analysis restarted",
            description: "Redirecting to dashboard to monitor progress",
          })
          router.push("/")
        }
      } catch (error) {
        addToast({
          variant: "destructive",
          title: "Re-run failed",
          description: error instanceof Error ? error.message : "Unknown error",
        })
      }
    },
    [addToast, router],
  )

  // Load settings from backend
  useEffect(() => {
    loadSettings()
  }, [loadSettings])

  const saveSettings = async () => {
    setLoading(true)
    try {
      const backendFormat = mapUIToBackend(settings)
      const response = await fetch(A2A_ENDPOINT, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          jsonrpc: "2.0",
          id: "settings",
          method: "settings.set",
          params: { updates: backendFormat },
        }),
      })
      
      if (response.ok) {
        setHasChanges(false)
        addToast({
          variant: "success",
          title: "Settings saved",
          description: "Configuration updated successfully",
        })
      }
    } catch (error) {
      addToast({
        variant: "destructive",
        title: "Save failed",
        description: error instanceof Error ? error.message : "Unknown error",
      })
    } finally {
      setLoading(false)
    }
  }

  const resetToDefaults = () => {
    setSettings(defaultSettings)
    setHasChanges(true)
    addToast({
      title: "Reset to defaults",
      description: "Settings reset. Click Save to apply.",
    })
  }

  const exportSettings = () => {
    const blob = new Blob([JSON.stringify(settings, null, 2)], { type: "application/json" })
    const url = URL.createObjectURL(blob)
    const a = document.createElement("a")
    a.href = url
    a.download = `mas-settings-${new Date().toISOString()}.json`
    a.click()
    URL.revokeObjectURL(url)
  }

  const importSettings = () => {
    const input = document.createElement("input")
    input.type = "file"
    input.accept = "application/json"
    input.onchange = async (e) => {
      const file = (e.target as HTMLInputElement).files?.[0]
      if (!file) return
      
      try {
        const text = await file.text()
        const imported = JSON.parse(text) as Partial<SettingsConfig>
        setSettings((prev) => ({ ...prev, ...imported }))
        setHasChanges(true)
        addToast({
          variant: "success",
          title: "Settings imported",
          description: "Click Save to apply imported configuration",
        })
        } catch (error) {
          addToast({
            variant: "destructive",
            title: "Import failed",
            description:
              error instanceof Error ? error.message : "Invalid settings file",
          })
        }
    }
    input.click()
  }

  const updateSetting = <K extends keyof SettingsConfig>(key: K, value: SettingsConfig[K]) => {
    setSettings((prev) => ({ ...prev, [key]: value }))
    setHasChanges(true)
  }

  const handleAnalysisModeChange = (value: string) => {
    if (value === "standard" || value === "detailed" || value === "intelligent") {
      updateSetting("analysis_mode", value)
    }
  }

  const mapUIToBackend = (ui: SettingsConfig): BackendSettings => ({
    ANALYSIS_MODE: ui.analysis_mode,
    ENABLE_REFLECTION: ui.enable_reflection ? 1 : 0,
    MAX_REFLECTION_ITERATIONS: ui.max_reflection_iterations,
    REASONING_FORCE: ui.reasoning_force ? 1 : 0,
    TOP_K: ui.top_k,
    ENABLE_RERANKER: ui.enable_reranker ? 1 : 0,
    RERANKER_TOPN: ui.reranker_topn,
    ENABLE_HYDE: ui.enable_hyde ? 1 : 0,
    HYDE_BLEND_ALPHA: ui.hyde_blend_alpha,
    REQUIRE_PINPOINT: ui.require_pinpoint ? 1 : 0,
    REQUIRE_CANONICAL: ui.require_canonical ? 1 : 0,
    STRICT_DUAL_EVIDENCE: ui.strict_dual_evidence ? 1 : 0,
    REQUIRE_ECLI_RN: ui.require_ecli_rn ? 1 : 0,
    BUDGET_AUTO_APPROVE: ui.budget_auto_approve ? 1 : 0,
    SUPERVISOR_PDF_CALLS: ui.supervisor_pdf_calls,
    SUPERVISOR_QDRANT_CALLS: ui.supervisor_qdrant_calls,
    SUPERVISOR_WEB_CALLS: ui.supervisor_web_calls,
    ENABLE_MEMORY_SEMANTIC: ui.enable_memory_semantic ? 1 : 0,
    ENABLE_MEMORY_EPISODIC: ui.enable_memory_episodic ? 1 : 0,
    ENABLE_MEMORY_PROCEDURAL: ui.enable_memory_procedural ? 1 : 0,
    REPORT_MIN_CONFIDENCE: ui.report_min_confidence,
    REPORT_GATING_ENABLED: ui.report_gating_enabled ? 1 : 0,
    REPORT_DEDUP_ENABLED: ui.report_dedup_enabled ? 1 : 0,
    ENABLE_DEEP_WEB: ui.enable_deep_web ? 1 : 0,
    ENABLE_SPLADE: ui.enable_splade ? 1 : 0,
    ENABLE_COLBERT: ui.enable_colbert ? 1 : 0,
    TELEMETRY_ENABLED: ui.telemetry_enabled ? 1 : 0,
  })

  return (
    <div className="min-h-screen bg-background">
      {/* Header */}
      <div className="border-b bg-card">
        <div className="container mx-auto px-4 py-6">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <Button
                variant="ghost"
                size="icon"
                onClick={() => router.push('/')}
                className="flex h-10 w-10 items-center justify-center rounded-lg bg-primary text-primary-foreground hover:bg-primary/90"
              >
                <ArrowLeft className="h-5 w-5" />
              </Button>
              <div>
                <h1 className="text-2xl font-bold">System Settings</h1>
                <p className="text-sm text-muted-foreground">Configure MAS Legislative analysis parameters</p>
              </div>
            </div>
            
            <div className="flex items-center gap-2">
              {hasChanges && (
                <Badge variant="secondary" className="animate-pulse">
                  Unsaved Changes
                </Badge>
              )}
              
              <Button variant="outline" size="sm" onClick={exportSettings}>
                <Download className="h-4 w-4 mr-2" />
                Export
              </Button>
              
              <Button variant="outline" size="sm" onClick={importSettings}>
                <Upload className="h-4 w-4 mr-2" />
                Import
              </Button>
              
              <Button variant="outline" size="sm" onClick={resetToDefaults}>
                <RotateCcw className="h-4 w-4 mr-2" />
                Reset
              </Button>
              
              <Button onClick={saveSettings} disabled={!hasChanges || loading}>
                <Save className="h-4 w-4 mr-2" />
                {loading ? "Saving..." : "Save Settings"}
              </Button>
            </div>
          </div>
        </div>
      </div>

      {/* Settings Content */}
      <div className="container mx-auto px-4 py-8">
        <Tabs defaultValue="analysis" className="space-y-6">
          <TabsList className="grid w-full grid-cols-7 max-w-5xl">
            <TabsTrigger value="analysis">Analysis</TabsTrigger>
            <TabsTrigger value="retrieval">Retrieval</TabsTrigger>
            <TabsTrigger value="evidence">Evidence</TabsTrigger>
            <TabsTrigger value="budget">Budget</TabsTrigger>
            <TabsTrigger value="memory">Memory</TabsTrigger>
            <TabsTrigger value="history">History</TabsTrigger>
            <TabsTrigger value="advanced">Advanced</TabsTrigger>
          </TabsList>

          {/* Analysis Tab */}
          <TabsContent value="analysis" className="space-y-4">
            <Card>
              <CardHeader>
                <CardTitle>Analysis Configuration</CardTitle>
                <CardDescription>
                  Control the depth and quality of legal analysis
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-6">
                <div className="space-y-2">
                  <Label htmlFor="analysis-mode">Default Analysis Mode</Label>
                  <Select value={settings.analysis_mode} onValueChange={handleAnalysisModeChange}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="standard">Standard (Fast - 8 results/collection)</SelectItem>
                      <SelectItem value="intelligent">Intelligent (Balanced - 14 results) ⭐</SelectItem>
                      <SelectItem value="detailed">Detailed (Thorough - 20 results)</SelectItem>
                    </SelectContent>
                  </Select>
                  <p className="text-xs text-muted-foreground">
                    Intelligent mode balances speed and quality with judge-driven escalation
                  </p>
                </div>

                <Separator />

                <div className="flex items-center justify-between">
                  <div className="space-y-0.5">
                    <Label>Enable Reflection</Label>
                    <p className="text-sm text-muted-foreground">
                      Self-critique cycle to improve findings quality
                    </p>
                  </div>
                  <Switch
                    checked={settings.enable_reflection}
                    onCheckedChange={(checked) => updateSetting("enable_reflection", checked)}
                  />
                </div>

                {settings.enable_reflection && (
                  <div className="space-y-2 ml-4">
                    <Label htmlFor="reflection-iterations">Max Reflection Iterations</Label>
                    <Input
                      id="reflection-iterations"
                      type="number"
                      min={1}
                      max={5}
                      value={settings.max_reflection_iterations}
                      onChange={(e) => updateSetting("max_reflection_iterations", parseInt(e.target.value))}
                    />
                    <p className="text-xs text-muted-foreground">
                      Number of self-improvement cycles (1-5). Higher = better quality but slower.
                    </p>
                  </div>
                )}

                <div className="flex items-center justify-between">
                  <div className="space-y-0.5">
                    <Label>Force O3 Reasoning</Label>
                    <p className="text-sm text-muted-foreground">
                      Always use O3 model for detailed logical reasoning
                    </p>
                  </div>
                  <Switch
                    checked={settings.reasoning_force}
                    onCheckedChange={(checked) => updateSetting("reasoning_force", checked)}
                  />
                </div>
              </CardContent>
            </Card>
          </TabsContent>

          {/* Retrieval Tab */}
          <TabsContent value="retrieval" className="space-y-4">
            <Card>
              <CardHeader>
                <CardTitle>Retrieval Configuration</CardTitle>
                <CardDescription>
                  Control how legal sources are searched and ranked
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-6">
                <div className="space-y-2">
                  <Label htmlFor="top-k">Top-K Results per Collection</Label>
                  <Input
                    id="top-k"
                    type="number"
                    min={5}
                    max={30}
                    value={settings.top_k}
                    onChange={(e) => updateSetting("top_k", parseInt(e.target.value))}
                  />
                  <p className="text-xs text-muted-foreground">
                    Number of results retrieved per collection (bundesgesetze, eu_law). Higher = more coverage, slower.
                  </p>
                </div>

                <Separator />

                <div className="flex items-center justify-between">
                  <div className="space-y-0.5">
                    <Label>Enable Cross-Encoder Reranking</Label>
                    <p className="text-sm text-muted-foreground">
                      Improves precision with BGE reranker (recommended)
                    </p>
                  </div>
                  <Switch
                    checked={settings.enable_reranker}
                    onCheckedChange={(checked) => updateSetting("enable_reranker", checked)}
                  />
                </div>

                {settings.enable_reranker && (
                  <div className="space-y-2 ml-4">
                    <Label htmlFor="reranker-topn">Reranker Top-N</Label>
                    <Input
                      id="reranker-topn"
                      type="number"
                      min={10}
                      max={100}
                      value={settings.reranker_topn}
                      onChange={(e) => updateSetting("reranker_topn", parseInt(e.target.value))}
                    />
                    <p className="text-xs text-muted-foreground">
                      Number of candidates to rerank. Higher = better but slower.
                    </p>
                  </div>
                )}

                <Separator />

                <div className="flex items-center justify-between">
                  <div className="space-y-0.5">
                    <Label>Enable HyDE (Hypothetical Document Embeddings)</Label>
                    <p className="text-sm text-muted-foreground">
                      Improves dense retrieval for anchor-poor queries
                    </p>
                  </div>
                  <Switch
                    checked={settings.enable_hyde}
                    onCheckedChange={(checked) => updateSetting("enable_hyde", checked)}
                  />
                </div>

                {settings.enable_hyde && (
                  <div className="space-y-2 ml-4">
                    <Label htmlFor="hyde-alpha">HyDE Blend Alpha</Label>
                    <Input
                      id="hyde-alpha"
                      type="number"
                      min={0}
                      max={1}
                      step={0.1}
                      value={settings.hyde_blend_alpha}
                      onChange={(e) => updateSetting("hyde_blend_alpha", parseFloat(e.target.value))}
                    />
                    <p className="text-xs text-muted-foreground">
                      Weight for HyDE vector (0.0-1.0). Default: 0.7
                    </p>
                  </div>
                )}
              </CardContent>
            </Card>
          </TabsContent>

          {/* Evidence Tab */}
          <TabsContent value="evidence" className="space-y-4">
            <Card>
              <CardHeader>
                <CardTitle>Evidence Requirements</CardTitle>
                <CardDescription>
                  Enforce evidence quality standards (pinpoints, citations, canonicals)
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="flex items-center justify-between">
                  <div className="space-y-0.5">
                    <Label>Require Pinpoint Citations</Label>
                    <p className="text-sm text-muted-foreground">
                      Enforce Art./§ + Abs./Satz or ECLI + Rn.
                    </p>
                  </div>
                  <Switch
                    checked={settings.require_pinpoint}
                    onCheckedChange={(checked) => updateSetting("require_pinpoint", checked)}
                  />
                </div>

                <div className="flex items-center justify-between">
                  <div className="space-y-0.5">
                    <Label>Require Canonical Sources</Label>
                    <p className="text-sm text-muted-foreground">
                      Enforce official URLs (gesetze-im-internet, EUR-Lex, Curia, BVerfG)
                    </p>
                  </div>
                  <Switch
                    checked={settings.require_canonical}
                    onCheckedChange={(checked) => updateSetting("require_canonical", checked)}
                  />
                </div>

                <div className="flex items-center justify-between">
                  <div className="space-y-0.5">
                    <Label>Strict Dual Evidence</Label>
                    <p className="text-sm text-muted-foreground">
                      Require quote window + URL for all findings
                    </p>
                  </div>
                  <Switch
                    checked={settings.strict_dual_evidence}
                    onCheckedChange={(checked) => updateSetting("strict_dual_evidence", checked)}
                  />
                </div>

                <div className="flex items-center justify-between">
                  <div className="space-y-0.5">
                    <Label>Require ECLI + Randnummer for Case Law</Label>
                    <p className="text-sm text-muted-foreground">
                      Enforce ECLI identifier and paragraph numbers for court decisions
                    </p>
                  </div>
                  <Switch
                    checked={settings.require_ecli_rn}
                    onCheckedChange={(checked) => updateSetting("require_ecli_rn", checked)}
                  />
                </div>
              </CardContent>
            </Card>
          </TabsContent>

          {/* Budget Tab */}
          <TabsContent value="budget" className="space-y-4">
            <Card>
              <CardHeader>
                <CardTitle>Retrieval Budget</CardTitle>
                <CardDescription>
                  Control resource usage per agent to manage costs and performance
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-6">
                <div className="flex items-center justify-between">
                  <div className="space-y-0.5">
                    <Label>Auto-Approve Budget Requests</Label>
                    <p className="text-sm text-muted-foreground">
                      Automatically grant extra budget when agents need more resources
                    </p>
                  </div>
                  <Switch
                    checked={settings.budget_auto_approve}
                    onCheckedChange={(checked) => updateSetting("budget_auto_approve", checked)}
                  />
                </div>

                <Separator />

                <div className="grid gap-4 md:grid-cols-3">
                  <div className="space-y-2">
                    <Label htmlFor="pdf-calls">PDF Search Calls</Label>
                    <Input
                      id="pdf-calls"
                      type="number"
                      min={5}
                      max={50}
                      value={settings.supervisor_pdf_calls}
                      onChange={(e) => updateSetting("supervisor_pdf_calls", parseInt(e.target.value))}
                    />
                    <p className="text-xs text-muted-foreground">
                      Max FAISS PDF searches per agent (default: 24)
                    </p>
                  </div>

                  <div className="space-y-2">
                    <Label htmlFor="qdrant-calls">Qdrant Calls</Label>
                    <Input
                      id="qdrant-calls"
                      type="number"
                      min={5}
                      max={50}
                      value={settings.supervisor_qdrant_calls}
                      onChange={(e) => updateSetting("supervisor_qdrant_calls", parseInt(e.target.value))}
                    />
                    <p className="text-xs text-muted-foreground">
                      Max Qdrant collection queries per agent (default: 16)
                    </p>
                  </div>

                  <div className="space-y-2">
                    <Label htmlFor="web-calls">Web Search Calls</Label>
                    <Input
                      id="web-calls"
                      type="number"
                      min={0}
                      max={10}
                      value={settings.supervisor_web_calls}
                      onChange={(e) => updateSetting("supervisor_web_calls", parseInt(e.target.value))}
                    />
                    <p className="text-xs text-muted-foreground">
                      Max Tavily web searches per agent (default: 2)
                    </p>
                  </div>
                </div>

                <div className="bg-blue-50 dark:bg-blue-950 p-4 rounded-lg border border-blue-200 dark:border-blue-800">
                  <div className="flex gap-2">
                    <Info className="h-5 w-5 text-blue-600 shrink-0 mt-0.5" />
                    <div className="text-sm text-blue-900 dark:text-blue-100">
                      <p className="font-medium mb-1">Budget Management</p>
                      <p>
                        When auto-approve is enabled, agents automatically get +3 PDF/Qdrant calls and +2 web
                        searches when they reach their limit. This ensures analyses complete without manual intervention.
                      </p>
                    </div>
                  </div>
                </div>
              </CardContent>
            </Card>
          </TabsContent>

          {/* Memory Tab */}
          <TabsContent value="memory" className="space-y-4">
            <Card>
              <CardHeader>
                <CardTitle>Memory & Learning</CardTitle>
                <CardDescription>
                  Configure the multi-agent learning and memory systems
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="flex items-center justify-between">
                  <div className="space-y-0.5">
                    <Label>Semantic Memory (Long-term)</Label>
                    <p className="text-sm text-muted-foreground">
                      Store reusable patterns, canonicals, collision pairs
                    </p>
                  </div>
                  <Switch
                    checked={settings.enable_memory_semantic}
                    onCheckedChange={(checked) => updateSetting("enable_memory_semantic", checked)}
                  />
                </div>

                <div className="flex items-center justify-between">
                  <div className="space-y-0.5">
                    <Label>Episodic Memory</Label>
                    <p className="text-sm text-muted-foreground">
                      Store run episodes with RFI metrics for reflection
                    </p>
                  </div>
                  <Switch
                    checked={settings.enable_memory_episodic}
                    onCheckedChange={(checked) => updateSetting("enable_memory_episodic", checked)}
                  />
                </div>

                <div className="flex items-center justify-between">
                  <div className="space-y-0.5">
                    <Label>Procedural Memory</Label>
                    <p className="text-sm text-muted-foreground">
                      Store runtime thresholds and policy settings
                    </p>
                  </div>
                  <Switch
                    checked={settings.enable_memory_procedural}
                    onCheckedChange={(checked) => updateSetting("enable_memory_procedural", checked)}
                  />
                </div>
              </CardContent>
            </Card>
          </TabsContent>

          {/* History Tab */}
          <TabsContent value="history" className="space-y-4">
            <Card>
              <CardHeader>
                <CardTitle>Run History</CardTitle>
                <CardDescription>
                  Review past analyses, metrics, and artifacts
                </CardDescription>
              </CardHeader>
              <CardContent>
                <HistoryPanel onReRun={handleHistoryRerun} />
              </CardContent>
            </Card>
          </TabsContent>

          {/* Advanced Tab */}
          <TabsContent value="advanced" className="space-y-4">
            <Card>
              <CardHeader>
                <CardTitle>Advanced Features</CardTitle>
                <CardDescription>
                  Experimental and advanced retrieval enhancements
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="flex items-center justify-between">
                  <div className="space-y-0.5">
                    <Label>Deep Web Research</Label>
                    <p className="text-sm text-muted-foreground">
                      Enable Tavily web search for current legal context
                    </p>
                  </div>
                  <Switch
                    checked={settings.enable_deep_web}
                    onCheckedChange={(checked) => updateSetting("enable_deep_web", checked)}
                  />
                </div>

                <div className="flex items-center justify-between">
                  <div className="space-y-0.5">
                    <Label>SPLADE Lexical Expansion</Label>
                    <p className="text-sm text-muted-foreground">
                      Sparse lexical expansion for better recall
                    </p>
                  </div>
                  <Switch
                    checked={settings.enable_splade}
                    onCheckedChange={(checked) => updateSetting("enable_splade", checked)}
                  />
                </div>

                <div className="flex items-center justify-between">
                  <div className="space-y-0.5">
                    <Label>ColBERT Late Interaction</Label>
                    <p className="text-sm text-muted-foreground">
                      Token-level matching for fine-grained relevance
                    </p>
                  </div>
                  <Switch
                    checked={settings.enable_colbert}
                    onCheckedChange={(checked) => updateSetting("enable_colbert", checked)}
                  />
                </div>

                <Separator />

                <div className="flex items-center justify-between">
                  <div className="space-y-0.5">
                    <Label>Telemetry & Logging</Label>
                    <p className="text-sm text-muted-foreground">
                      Enable detailed telemetry for performance tracking
                    </p>
                  </div>
                  <Switch
                    checked={settings.telemetry_enabled}
                    onCheckedChange={(checked) => updateSetting("telemetry_enabled", checked)}
                  />
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Report Generation</CardTitle>
                <CardDescription>
                  Control report quality thresholds and filtering
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-6">
                <div className="space-y-2">
                  <Label htmlFor="report-confidence">Minimum Confidence</Label>
                  <Input
                    id="report-confidence"
                    type="number"
                    min={0}
                    max={1}
                    step={0.1}
                    value={settings.report_min_confidence}
                    onChange={(e) => updateSetting("report_min_confidence", parseFloat(e.target.value))}
                  />
                  <p className="text-xs text-muted-foreground">
                    Minimum confidence score for findings to appear in report (0.0-1.0)
                  </p>
                </div>

                <div className="flex items-center justify-between">
                  <div className="space-y-0.5">
                    <Label>Report Gating</Label>
                    <p className="text-sm text-muted-foreground">
                      Pre-validate findings before rendering
                    </p>
                  </div>
                  <Switch
                    checked={settings.report_gating_enabled}
                    onCheckedChange={(checked) => updateSetting("report_gating_enabled", checked)}
                  />
                </div>

                <div className="flex items-center justify-between">
                  <div className="space-y-0.5">
                    <Label>Report Deduplication</Label>
                    <p className="text-sm text-muted-foreground">
                      Remove near-duplicate findings
                    </p>
                  </div>
                  <Switch
                    checked={settings.report_dedup_enabled}
                    onCheckedChange={(checked) => updateSetting("report_dedup_enabled", checked)}
                  />
                </div>
              </CardContent>
            </Card>
          </TabsContent>
        </Tabs>

        {/* Sticky Save Button */}
        {hasChanges && (
          <div className="fixed bottom-8 right-8 z-50">
            <Button size="lg" onClick={saveSettings} disabled={loading} className="shadow-lg">
              <Save className="h-5 w-5 mr-2" />
              {loading ? "Saving..." : "Save All Changes"}
            </Button>
          </div>
        )}
      </div>
    </div>
  )
}

