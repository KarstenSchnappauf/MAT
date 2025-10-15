"use client"

import { useState, useEffect } from "react"
import {
  Database,
  Brain,
  TrendingUp,
  Settings,
  Trash2,
  Download,
  Upload,
  RefreshCw,
  CheckCircle,
  AlertCircle,
  Clock,
  BarChart3,
  BookOpen,
  Zap,
  Filter,
  Search,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Progress } from "@/components/ui/progress"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Switch } from "@/components/ui/switch"
import { Label } from "@/components/ui/label"
import { a2aClient, type KnowledgeEntry, type TrainingDataEntry } from "@/lib/a2aClient"

interface MemoryStats {
  totalEntries: number
  activeRules: number
  avgAccuracy: number
  memoryUsage: number
  lastOptimization: string
  trainingExamples: number
}

// Mock data
const mockKnowledge: KnowledgeEntry[] = [
  {
    id: "kb-001",
    type: "pattern",
    category: "conflict",
    title: "Penalty Amount Contradiction Pattern",
    description: "Detects when different sections specify conflicting penalty amounts for similar violations",
    confidence: 95,
    usageCount: 23,
    accuracy: 91,
    lastUsed: "2024-01-15T14:30:00Z",
    createdFrom: "feedback",
    status: "active",
  },
  {
    id: "kb-002",
    type: "rule",
    category: "quality",
    title: "Competent Authority Definition Rule",
    description: "Flags undefined 'competent authority' references unless defined in parent regulations",
    confidence: 87,
    usageCount: 15,
    accuracy: 94,
    lastUsed: "2024-01-15T12:15:00Z",
    createdFrom: "correction",
    status: "active",
  },
  {
    id: "kb-003",
    type: "exception",
    category: "semantic",
    title: "Date Format Flexibility Exception",
    description: "Allows mixed date formats in transitional provisions sections",
    confidence: 78,
    usageCount: 8,
    accuracy: 85,
    lastUsed: "2024-01-14T16:45:00Z",
    createdFrom: "manual",
    status: "active",
  },
  {
    id: "kb-004",
    type: "correction",
    category: "compliance",
    title: "Appeal Process Requirement",
    description: "Enforcement sections must include appeal processes for contested decisions",
    confidence: 98,
    usageCount: 31,
    accuracy: 96,
    lastUsed: "2024-01-15T17:20:00Z",
    createdFrom: "feedback",
    status: "active",
  },
  {
    id: "kb-005",
    type: "pattern",
    category: "conflict",
    title: "Jurisdiction Overlap Detection",
    description: "Identifies overlapping regulatory authority claims between sections",
    confidence: 82,
    usageCount: 12,
    accuracy: 79,
    lastUsed: "2024-01-13T09:30:00Z",
    createdFrom: "analysis",
    status: "deprecated",
  },
]

const mockTrainingData: TrainingData[] = [
  {
    id: "td-001",
    documentType: "Data Protection Act",
    conflictType: "Penalty Contradiction",
    originalAnalysis: "No conflicts detected in penalty sections",
    correctedAnalysis: "Critical conflict: Section 4.2 (€5,000) vs Section 7.1 (€10,000) penalties",
    feedbackSource: "Dr. Sarah Johnson",
    confidence: 95,
    validated: true,
    createdAt: "2024-01-15T14:30:00Z",
  },
  {
    id: "td-002",
    documentType: "Privacy Regulation",
    conflictType: "Definition Ambiguity",
    originalAnalysis: "Ambiguous term: 'competent authority' undefined",
    correctedAnalysis: "False positive: Term defined in parent regulation EU-GDPR-2016",
    feedbackSource: "Prof. Michael Chen",
    confidence: 87,
    validated: true,
    createdAt: "2024-01-15T15:45:00Z",
  },
  {
    id: "td-003",
    documentType: "Enforcement Guidelines",
    conflictType: "Process Gap",
    originalAnalysis: "Missing appeal process in enforcement section",
    correctedAnalysis: "Confirmed: Appeal process required for all enforcement actions",
    feedbackSource: "Judge Patricia Williams",
    confidence: 98,
    validated: true,
    createdAt: "2024-01-15T17:10:00Z",
  },
]

const mockStats: MemoryStats = {
  totalEntries: 127,
  activeRules: 89,
  avgAccuracy: 89.3,
  memoryUsage: 67,
  lastOptimization: "2024-01-14T02:00:00Z",
  trainingExamples: 156,
}

export function MemoryManagement() {
  const [searchTerm, setSearchTerm] = useState("")
  const [categoryFilter, setCategoryFilter] = useState<string>("all")
  const [statusFilter, setStatusFilter] = useState<string>("all")
  const [typeFilter, setTypeFilter] = useState<string>("all")
  const [selectedEntry, setSelectedEntry] = useState<KnowledgeEntry | null>(null)
  const [knowledge, setKnowledge] = useState<KnowledgeEntry[]>(mockKnowledge)
  const [trainingData, setTrainingData] = useState<TrainingDataEntry[]>(mockTrainingData)

  // Load knowledge from backend
  useEffect(() => {
    const loadKnowledge = async () => {
      try {
        const result = await a2aClient.getKnowledge()
        setKnowledge(result.entries)
      } catch (error) {
        console.error("Failed to load knowledge:", error)
        setKnowledge(mockKnowledge)
      }
    }

    const loadTraining = async () => {
      try {
        const result = await a2aClient.getTrainingData()
        setTrainingData(result.training_data)
      } catch (error) {
        console.error("Failed to load training data:", error)
        setTrainingData(mockTrainingData)
      }
    }

    loadKnowledge()
    loadTraining()
  }, [])

  const filteredKnowledge = knowledge.filter((entry) => {
    const matchesSearch =
      entry.title.toLowerCase().includes(searchTerm.toLowerCase()) ||
      entry.description.toLowerCase().includes(searchTerm.toLowerCase())
    const matchesCategory = categoryFilter === "all" || entry.category === categoryFilter
    const matchesStatus = statusFilter === "all" || entry.status === statusFilter
    const matchesType = typeFilter === "all" || entry.type === typeFilter

    return matchesSearch && matchesCategory && matchesStatus && matchesType
  })

  const getStatusColor = (status: string) => {
    switch (status) {
      case "active":
        return "bg-green-100 text-green-800 border-green-200"
      case "inactive":
        return "bg-yellow-100 text-yellow-800 border-yellow-200"
      case "deprecated":
        return "bg-red-100 text-red-800 border-red-200"
      default:
        return "bg-gray-100 text-gray-800 border-gray-200"
    }
  }

  const getTypeIcon = (type: string) => {
    switch (type) {
      case "pattern":
        return <Brain className="h-4 w-4" />
      case "rule":
        return <BookOpen className="h-4 w-4" />
      case "exception":
        return <AlertCircle className="h-4 w-4" />
      case "correction":
        return <CheckCircle className="h-4 w-4" />
      default:
        return <Database className="h-4 w-4" />
    }
  }

  const getCategoryColor = (category: string) => {
    switch (category) {
      case "conflict":
        return "bg-red-500"
      case "quality":
        return "bg-blue-500"
      case "semantic":
        return "bg-purple-500"
      case "compliance":
        return "bg-green-500"
      default:
        return "bg-gray-500"
    }
  }

  const handleOptimizeMemory = async () => {
    try {
      await a2aClient.optimizeMemory()
      console.log("Memory optimized")
    } catch (error) {
      console.error("Failed to optimize memory:", error)
    }
  }

  const handleExportKnowledge = async () => {
    try {
      const data = await a2aClient.exportMemory()
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" })
      const url = URL.createObjectURL(blob)
      const a = document.createElement("a")
      a.href = url
      a.download = `memory-export-${new Date().toISOString()}.json`
      a.click()
      URL.revokeObjectURL(url)
    } catch (error) {
      console.error("Failed to export knowledge:", error)
    }
  }

  const handleImportKnowledge = async () => {
    const input = document.createElement("input")
    input.type = "file"
    input.accept = "application/json"
    input.onchange = async (e) => {
      const file = (e.target as HTMLInputElement).files?.[0]
      if (!file) return

      try {
        const text = await file.text()
        const data = JSON.parse(text)
        await a2aClient.importMemory(data)
        console.log("Memory imported")
        // Reload knowledge
        const result = await a2aClient.getKnowledge()
        setKnowledge(result.entries)
      } catch (error) {
        console.error("Failed to import knowledge:", error)
      }
    }
    input.click()
  }

  return (
    <div className="space-y-6">
      {/* Memory Statistics */}
      <div className="grid gap-4 md:grid-cols-6">
        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-muted-foreground">Total Entries</p>
                <p className="text-2xl font-bold">{mockStats.totalEntries}</p>
              </div>
              <Database className="h-8 w-8 text-muted-foreground" />
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-muted-foreground">Active Rules</p>
                <p className="text-2xl font-bold text-green-600">{mockStats.activeRules}</p>
              </div>
              <CheckCircle className="h-8 w-8 text-green-500" />
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-muted-foreground">Avg Accuracy</p>
                <p className="text-2xl font-bold text-blue-600">{mockStats.avgAccuracy}%</p>
              </div>
              <TrendingUp className="h-8 w-8 text-blue-500" />
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-muted-foreground">Memory Usage</p>
                <p className="text-2xl font-bold text-orange-600">{mockStats.memoryUsage}%</p>
              </div>
              <BarChart3 className="h-8 w-8 text-orange-500" />
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-muted-foreground">Training Data</p>
                <p className="text-2xl font-bold text-purple-600">{mockStats.trainingExamples}</p>
              </div>
              <Brain className="h-8 w-8 text-purple-500" />
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-muted-foreground">Last Optimized</p>
                <p className="text-sm font-bold">{new Date(mockStats.lastOptimization).toLocaleDateString()}</p>
              </div>
              <Clock className="h-8 w-8 text-muted-foreground" />
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Memory Management Controls */}
      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <div>
              <CardTitle className="flex items-center gap-2">
                <Settings className="h-5 w-5" />
                Memory Management
              </CardTitle>
              <CardDescription>Optimize and manage the system's knowledge base and memory</CardDescription>
            </div>
            <div className="flex gap-2">
              <Button variant="outline" size="sm" onClick={handleOptimizeMemory}>
                <RefreshCw className="h-4 w-4 mr-2" />
                Optimize
              </Button>
              <Button variant="outline" size="sm" onClick={handleExportKnowledge}>
                <Download className="h-4 w-4 mr-2" />
                Export
              </Button>
              <Button variant="outline" size="sm" onClick={handleImportKnowledge}>
                <Upload className="h-4 w-4 mr-2" />
                Import
              </Button>
            </div>
          </div>
        </CardHeader>
        <CardContent>
          <div className="space-y-4">
            <div>
              <Label htmlFor="memory-usage">Memory Usage</Label>
              <Progress value={mockStats.memoryUsage} className="h-3 mt-2" />
              <p className="text-sm text-muted-foreground mt-1">{mockStats.memoryUsage}% of allocated memory used</p>
            </div>

            <div className="grid gap-4 md:grid-cols-3">
              <div className="flex items-center justify-between">
                <Label htmlFor="auto-optimize">Auto Optimization</Label>
                <Switch id="auto-optimize" defaultChecked />
              </div>
              <div className="flex items-center justify-between">
                <Label htmlFor="learning-mode">Learning Mode</Label>
                <Switch id="learning-mode" defaultChecked />
              </div>
              <div className="flex items-center justify-between">
                <Label htmlFor="feedback-integration">Feedback Integration</Label>
                <Switch id="feedback-integration" defaultChecked />
              </div>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Knowledge Base Management */}
      <Tabs defaultValue="knowledge" className="space-y-4">
        <TabsList>
          <TabsTrigger value="knowledge">Knowledge Base</TabsTrigger>
          <TabsTrigger value="training">Training Data</TabsTrigger>
          <TabsTrigger value="performance">Performance</TabsTrigger>
        </TabsList>

        <TabsContent value="knowledge" className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Brain className="h-5 w-5" />
                Knowledge Base Entries
              </CardTitle>
              <CardDescription>Manage learned patterns, rules, and exceptions</CardDescription>
            </CardHeader>
            <CardContent>
              {/* Filters */}
              <div className="grid gap-4 md:grid-cols-5 mb-6">
                <div className="relative">
                  <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                  <Input
                    placeholder="Search knowledge..."
                    value={searchTerm}
                    onChange={(e) => setSearchTerm(e.target.value)}
                    className="pl-10"
                  />
                </div>

                <Select value={typeFilter} onValueChange={setTypeFilter}>
                  <SelectTrigger>
                    <SelectValue placeholder="Type" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">All Types</SelectItem>
                    <SelectItem value="pattern">Pattern</SelectItem>
                    <SelectItem value="rule">Rule</SelectItem>
                    <SelectItem value="exception">Exception</SelectItem>
                    <SelectItem value="correction">Correction</SelectItem>
                  </SelectContent>
                </Select>

                <Select value={categoryFilter} onValueChange={setCategoryFilter}>
                  <SelectTrigger>
                    <SelectValue placeholder="Category" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">All Categories</SelectItem>
                    <SelectItem value="conflict">Conflict</SelectItem>
                    <SelectItem value="quality">Quality</SelectItem>
                    <SelectItem value="semantic">Semantic</SelectItem>
                    <SelectItem value="compliance">Compliance</SelectItem>
                  </SelectContent>
                </Select>

                <Select value={statusFilter} onValueChange={setStatusFilter}>
                  <SelectTrigger>
                    <SelectValue placeholder="Status" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">All Statuses</SelectItem>
                    <SelectItem value="active">Active</SelectItem>
                    <SelectItem value="inactive">Inactive</SelectItem>
                    <SelectItem value="deprecated">Deprecated</SelectItem>
                  </SelectContent>
                </Select>

                <Button
                  variant="outline"
                  onClick={() => {
                    setSearchTerm("")
                    setCategoryFilter("all")
                    setStatusFilter("all")
                    setTypeFilter("all")
                  }}
                >
                  <Filter className="h-4 w-4 mr-2" />
                  Clear
                </Button>
              </div>

              {/* Knowledge Entries */}
              <ScrollArea className="h-[500px]">
                <div className="space-y-3">
                  {filteredKnowledge.map((entry) => (
                    <Card
                      key={entry.id}
                      className="border-l-4"
                      style={{ borderLeftColor: getCategoryColor(entry.category) }}
                    >
                      <CardContent className="p-4">
                        <div className="flex items-start justify-between">
                          <div className="space-y-2 flex-1">
                            <div className="flex items-center gap-2">
                              {getTypeIcon(entry.type)}
                              <h4 className="font-semibold">{entry.title}</h4>
                              <Badge className={getStatusColor(entry.status)}>{entry.status.toUpperCase()}</Badge>
                              <Badge variant="outline">{entry.category}</Badge>
                            </div>
                            <p className="text-sm text-muted-foreground">{entry.description}</p>
                            <div className="flex items-center gap-4 text-xs text-muted-foreground">
                              <span>Confidence: {entry.confidence}%</span>
                              <span>Accuracy: {entry.accuracy}%</span>
                              <span>Used: {entry.usageCount} times</span>
                              <span>Last used: {new Date(entry.lastUsed).toLocaleDateString()}</span>
                            </div>
                          </div>
                          <div className="flex gap-2">
                            <Button variant="outline" size="sm" onClick={() => setSelectedEntry(entry)}>
                              <Settings className="h-3 w-3" />
                            </Button>
                            <Button
                              variant="outline"
                              size="sm"
                              className="text-red-600 hover:text-red-700 bg-transparent"
                            >
                              <Trash2 className="h-3 w-3" />
                            </Button>
                          </div>
                        </div>
                      </CardContent>
                    </Card>
                  ))}
                </div>
              </ScrollArea>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="training" className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Zap className="h-5 w-5" />
                Training Data
              </CardTitle>
              <CardDescription>Review and manage training examples from feedback</CardDescription>
            </CardHeader>
            <CardContent>
              <ScrollArea className="h-[500px]">
                <div className="space-y-3">
                  {trainingData.map((data) => (
                    <Card key={data.id}>
                      <CardContent className="p-4">
                        <div className="space-y-3">
                          <div className="flex items-center justify-between">
                            <div className="flex items-center gap-2">
                              <h4 className="font-semibold">{data.conflictType}</h4>
                              <Badge variant="outline">{data.documentType}</Badge>
                              {data.validated && (
                                <Badge className="bg-green-100 text-green-800">
                                  <CheckCircle className="h-3 w-3 mr-1" />
                                  Validated
                                </Badge>
                              )}
                            </div>
                            <div className="text-sm text-muted-foreground">{data.confidence}% confidence</div>
                          </div>

                          <div className="grid gap-3 md:grid-cols-2">
                            <div className="bg-red-50 p-3 rounded-lg border border-red-200">
                              <h5 className="font-medium text-red-800 mb-1">Original Analysis:</h5>
                              <p className="text-sm text-red-700">{data.originalAnalysis}</p>
                            </div>
                            <div className="bg-green-50 p-3 rounded-lg border border-green-200">
                              <h5 className="font-medium text-green-800 mb-1">Corrected Analysis:</h5>
                              <p className="text-sm text-green-700">{data.correctedAnalysis}</p>
                            </div>
                          </div>

                          <div className="flex items-center justify-between text-sm text-muted-foreground">
                            <span>Source: {data.feedbackSource}</span>
                            <span>Created: {new Date(data.createdAt).toLocaleDateString()}</span>
                          </div>
                        </div>
                      </CardContent>
                    </Card>
                  ))}
                </div>
              </ScrollArea>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="performance" className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <TrendingUp className="h-5 w-5" />
                Performance Metrics
              </CardTitle>
              <CardDescription>Track system learning and accuracy over time</CardDescription>
            </CardHeader>
            <CardContent>
              <div className="grid gap-6 md:grid-cols-2">
                <div className="space-y-4">
                  <h4 className="font-semibold">Accuracy by Category</h4>
                  <div className="space-y-3">
                    <div className="flex items-center justify-between">
                      <span className="text-sm">Conflict Detection</span>
                      <div className="flex items-center gap-2">
                        <Progress value={91} className="w-24 h-2" />
                        <span className="text-sm font-medium">91%</span>
                      </div>
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-sm">Quality Analysis</span>
                      <div className="flex items-center gap-2">
                        <Progress value={87} className="w-24 h-2" />
                        <span className="text-sm font-medium">87%</span>
                      </div>
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-sm">Semantic Processing</span>
                      <div className="flex items-center gap-2">
                        <Progress value={94} className="w-24 h-2" />
                        <span className="text-sm font-medium">94%</span>
                      </div>
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-sm">Compliance Checking</span>
                      <div className="flex items-center gap-2">
                        <Progress value={89} className="w-24 h-2" />
                        <span className="text-sm font-medium">89%</span>
                      </div>
                    </div>
                  </div>
                </div>

                <div className="space-y-4">
                  <h4 className="font-semibold">Learning Progress</h4>
                  <div className="space-y-3">
                    <div className="flex items-center justify-between">
                      <span className="text-sm">Knowledge Base Growth</span>
                      <span className="text-sm font-medium text-green-600">+12% this month</span>
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-sm">False Positive Rate</span>
                      <span className="text-sm font-medium text-red-600">8.3%</span>
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-sm">Training Examples</span>
                      <span className="text-sm font-medium">{mockStats.trainingExamples}</span>
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-sm">Feedback Integration Rate</span>
                      <span className="text-sm font-medium text-blue-600">95%</span>
                    </div>
                  </div>
                </div>
              </div>
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  )
}
