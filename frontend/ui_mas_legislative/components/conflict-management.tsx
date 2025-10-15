"use client"

import { useState, useMemo, useEffect } from "react"
import {
  AlertTriangle,
  Search,
  Filter,
  Eye,
  CheckCircle,
  Clock,
  XCircle,
  ChevronDown,
  ChevronRight,
  FileText,
  MapPin,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Badge } from "@/components/ui/badge"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Separator } from "@/components/ui/separator"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { a2aClient, type LegalConflict } from "@/lib/a2aClient"

// Mock data for demonstration (fallback)
const mockConflicts: LegalConflict[] = [
  {
    id: "conf-001",
    title: "Contradictory Penalty Provisions",
    description:
      "Section 4.2 specifies a maximum penalty of €5,000, while Section 7.1 allows penalties up to €10,000 for the same violation type.",
    severity: "critical",
    category: "contradiction",
    status: "unresolved",
    location: { section: "Section 4.2 & 7.1", paragraph: 2, line: 15 },
    conflictingElements: ["§4.2 Penalty Clause", "§7.1 Enforcement Measures"],
    recommendation: "Harmonize penalty amounts or specify different violation categories",
    detectedAt: "2024-01-15T10:30:00Z",
    confidence: 95,
  },
  {
    id: "conf-002",
    title: "Ambiguous Jurisdiction Definition",
    description:
      "The term 'competent authority' is used without clear definition, creating potential enforcement ambiguity.",
    severity: "high",
    category: "ambiguity",
    status: "in-review",
    location: { section: "Section 3.4", paragraph: 1, line: 8 },
    conflictingElements: ["Competent Authority Reference"],
    recommendation: "Define 'competent authority' explicitly in definitions section",
    detectedAt: "2024-01-15T10:32:00Z",
    confidence: 87,
  },
  {
    id: "conf-003",
    title: "Inconsistent Date Formats",
    description: "Document uses both DD/MM/YYYY and MM/DD/YYYY date formats, potentially causing confusion.",
    severity: "medium",
    category: "inconsistency",
    status: "resolved",
    location: { section: "Multiple Sections", paragraph: 0, line: 0 },
    conflictingElements: ["Date Format Variations"],
    recommendation: "Standardize to single date format throughout document",
    detectedAt: "2024-01-15T10:35:00Z",
    resolvedAt: "2024-01-15T14:20:00Z",
    confidence: 92,
  },
  {
    id: "conf-004",
    title: "Missing Appeal Process",
    description: "Enforcement section lacks clear appeal process for contested decisions.",
    severity: "high",
    category: "gap",
    status: "unresolved",
    location: { section: "Section 8", paragraph: 3, line: 22 },
    conflictingElements: ["Enforcement Procedures"],
    recommendation: "Add comprehensive appeal process with timelines and procedures",
    detectedAt: "2024-01-15T10:38:00Z",
    confidence: 89,
  },
  {
    id: "conf-005",
    title: "Overlapping Regulatory Scope",
    description: "Sections 2.1 and 5.3 both claim authority over the same regulatory domain without clear hierarchy.",
    severity: "medium",
    category: "overlap",
    status: "dismissed",
    location: { section: "Section 2.1 & 5.3", paragraph: 1, line: 5 },
    conflictingElements: ["Regulatory Authority Claims"],
    recommendation: "Establish clear hierarchy or separate domains of authority",
    detectedAt: "2024-01-15T10:40:00Z",
    resolvedAt: "2024-01-15T16:45:00Z",
    confidence: 78,
  },
]

export function ConflictManagement({ currentTaskId }: { currentTaskId: string | null }) {
  const [conflicts, setConflicts] = useState<LegalConflict[]>([])
  const [loading, setLoading] = useState(false)
  const [searchTerm, setSearchTerm] = useState("")
  const [severityFilter, setSeverityFilter] = useState<string>("all")
  const [statusFilter, setStatusFilter] = useState<string>("all")
  const [categoryFilter, setCategoryFilter] = useState<string>("all")
  const [selectedConflict, setSelectedConflict] = useState<LegalConflict | null>(null)
  const [expandedConflicts, setExpandedConflicts] = useState<Set<string>>(new Set())

  // Load conflicts from backend
  useEffect(() => {
    if (!currentTaskId) {
      setConflicts([])
      return
    }

    const loadConflicts = async () => {
      setLoading(true)
      try {
        const result = await a2aClient.getConflicts(currentTaskId, {
          severity: severityFilter !== "all" ? severityFilter : undefined,
          status: statusFilter !== "all" ? statusFilter : undefined,
          category: categoryFilter !== "all" ? categoryFilter : undefined,
          q: searchTerm || undefined
        })
        setConflicts(result.conflicts)
      } catch (error) {
        console.error("Failed to load conflicts:", error)
      } finally {
        setLoading(false)
      }
    }

    loadConflicts()
  }, [currentTaskId, severityFilter, statusFilter, categoryFilter, searchTerm])

  const filteredConflicts = useMemo(() => {
    return conflicts.filter((conflict) => {
      const matchesSearch =
        conflict.title.toLowerCase().includes(searchTerm.toLowerCase()) ||
        conflict.description.toLowerCase().includes(searchTerm.toLowerCase())
      const matchesSeverity = severityFilter === "all" || conflict.severity === severityFilter
      const matchesStatus = statusFilter === "all" || conflict.status === statusFilter
      const matchesCategory = categoryFilter === "all" || conflict.category === categoryFilter

      return matchesSearch && matchesSeverity && matchesStatus && matchesCategory
    })
  }, [searchTerm, severityFilter, statusFilter, categoryFilter])

  const getSeverityColor = (severity: string) => {
    switch (severity) {
      case "critical":
        return "bg-red-500 text-white"
      case "high":
        return "bg-orange-500 text-white"
      case "medium":
        return "bg-yellow-500 text-black"
      case "low":
        return "bg-blue-500 text-white"
      default:
        return "bg-gray-500 text-white"
    }
  }

  const getStatusColor = (status: string) => {
    switch (status) {
      case "unresolved":
        return "bg-red-100 text-red-800 border-red-200"
      case "in-review":
        return "bg-yellow-100 text-yellow-800 border-yellow-200"
      case "resolved":
        return "bg-green-100 text-green-800 border-green-200"
      case "dismissed":
        return "bg-gray-100 text-gray-800 border-gray-200"
      default:
        return "bg-gray-100 text-gray-800 border-gray-200"
    }
  }

  const getCategoryIcon = (category: string) => {
    switch (category) {
      case "contradiction":
        return <XCircle className="h-4 w-4" />
      case "ambiguity":
        return <AlertTriangle className="h-4 w-4" />
      case "inconsistency":
        return <Clock className="h-4 w-4" />
      case "gap":
        return <FileText className="h-4 w-4" />
      case "overlap":
        return <MapPin className="h-4 w-4" />
      default:
        return <AlertTriangle className="h-4 w-4" />
    }
  }

  const toggleExpanded = (conflictId: string) => {
    const newExpanded = new Set(expandedConflicts)
    if (newExpanded.has(conflictId)) {
      newExpanded.delete(conflictId)
    } else {
      newExpanded.add(conflictId)
    }
    setExpandedConflicts(newExpanded)
  }

  const conflictStats = useMemo(() => {
    const stats = {
      total: conflicts.length,
      critical: conflicts.filter((c) => c.severity === "critical").length,
      unresolved: conflicts.filter((c) => c.status === "unresolved").length,
      resolved: conflicts.filter((c) => c.status === "resolved").length,
    }
    return stats
  }, [conflicts])

  return (
    <div className="space-y-6">
      {/* Conflict Statistics */}
      <div className="grid gap-4 md:grid-cols-4">
        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-muted-foreground">Total Conflicts</p>
                <p className="text-2xl font-bold">{conflictStats.total}</p>
              </div>
              <AlertTriangle className="h-8 w-8 text-muted-foreground" />
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-muted-foreground">Critical Issues</p>
                <p className="text-2xl font-bold text-red-600">{conflictStats.critical}</p>
              </div>
              <XCircle className="h-8 w-8 text-red-500" />
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-muted-foreground">Unresolved</p>
                <p className="text-2xl font-bold text-orange-600">{conflictStats.unresolved}</p>
              </div>
              <Clock className="h-8 w-8 text-orange-500" />
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-muted-foreground">Resolved</p>
                <p className="text-2xl font-bold text-green-600">{conflictStats.resolved}</p>
              </div>
              <CheckCircle className="h-8 w-8 text-green-500" />
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Search and Filters */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Filter className="h-5 w-5" />
            Search & Filter Conflicts
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-5">
            <div className="lg:col-span-2">
              <div className="relative">
                <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                <Input
                  placeholder="Search conflicts..."
                  value={searchTerm}
                  onChange={(e) => setSearchTerm(e.target.value)}
                  className="pl-10"
                />
              </div>
            </div>

            <Select value={severityFilter} onValueChange={setSeverityFilter}>
              <SelectTrigger>
                <SelectValue placeholder="Severity" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All Severities</SelectItem>
                <SelectItem value="critical">Critical</SelectItem>
                <SelectItem value="high">High</SelectItem>
                <SelectItem value="medium">Medium</SelectItem>
                <SelectItem value="low">Low</SelectItem>
              </SelectContent>
            </Select>

            <Select value={statusFilter} onValueChange={setStatusFilter}>
              <SelectTrigger>
                <SelectValue placeholder="Status" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All Statuses</SelectItem>
                <SelectItem value="unresolved">Unresolved</SelectItem>
                <SelectItem value="in-review">In Review</SelectItem>
                <SelectItem value="resolved">Resolved</SelectItem>
                <SelectItem value="dismissed">Dismissed</SelectItem>
              </SelectContent>
            </Select>

            <Select value={categoryFilter} onValueChange={setCategoryFilter}>
              <SelectTrigger>
                <SelectValue placeholder="Category" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All Categories</SelectItem>
                <SelectItem value="contradiction">Contradiction</SelectItem>
                <SelectItem value="ambiguity">Ambiguity</SelectItem>
                <SelectItem value="inconsistency">Inconsistency</SelectItem>
                <SelectItem value="gap">Gap</SelectItem>
                <SelectItem value="overlap">Overlap</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </CardContent>
      </Card>

      {/* Conflict List */}
      <Card>
        <CardHeader>
          <CardTitle>Detected Conflicts ({filteredConflicts.length})</CardTitle>
          <CardDescription>
            {loading ? "Loading conflicts..." : "Legal conflicts and issues identified by the analysis system"}
          </CardDescription>
        </CardHeader>
        <CardContent>
          {loading && (
            <div className="text-center py-8">
              <p className="text-muted-foreground">Loading conflicts...</p>
            </div>
          )}
          
          {!loading && (
            <div className="space-y-4">
              {filteredConflicts.map((conflict) => (
              <Card key={conflict.id} className="border-l-4 border-l-red-500">
                <CardContent className="p-4">
                  <Collapsible>
                    <CollapsibleTrigger
                      className="flex w-full items-center justify-between text-left"
                      onClick={() => toggleExpanded(conflict.id)}
                    >
                      <div className="flex items-center gap-3 flex-1">
                        <div className="flex items-center gap-2">
                          {getCategoryIcon(conflict.category)}
                          {expandedConflicts.has(conflict.id) ? (
                            <ChevronDown className="h-4 w-4" />
                          ) : (
                            <ChevronRight className="h-4 w-4" />
                          )}
                        </div>
                        <div className="flex-1">
                          <div className="flex items-center gap-2 mb-1">
                            <h4 className="font-semibold">{conflict.title}</h4>
                            <Badge className={getSeverityColor(conflict.severity)}>
                              {conflict.severity.toUpperCase()}
                            </Badge>
                            <Badge variant="outline" className={getStatusColor(conflict.status)}>
                              {conflict.status.replace("-", " ").toUpperCase()}
                            </Badge>
                          </div>
                          <p className="text-sm text-muted-foreground line-clamp-2">{conflict.description}</p>
                        </div>
                      </div>
                      <div className="flex items-center gap-2">
                        <Badge variant="secondary">{conflict.confidence}% confidence</Badge>
                        <Button variant="ghost" size="sm">
                          <Eye className="h-4 w-4" />
                        </Button>
                      </div>
                    </CollapsibleTrigger>

                    <CollapsibleContent className="mt-4">
                      <Separator className="mb-4" />
                      <div className="grid gap-4 md:grid-cols-2">
                        <div className="space-y-3">
                          <div>
                            <h5 className="font-medium mb-1">Location</h5>
                            <p className="text-sm text-muted-foreground">
                              {conflict.location.section}
                              {conflict.location.paragraph > 0 && `, Paragraph ${conflict.location.paragraph}`}
                              {conflict.location.line > 0 && `, Line ${conflict.location.line}`}
                            </p>
                          </div>

                          <div>
                            <h5 className="font-medium mb-1">Conflicting Elements</h5>
                            <div className="space-y-1">
                              {conflict.conflictingElements.map((element, index) => (
                                <Badge key={index} variant="outline" className="mr-1 mb-1">
                                  {element}
                                </Badge>
                              ))}
                            </div>
                          </div>

                          <div>
                            <h5 className="font-medium mb-1">Category</h5>
                            <Badge variant="secondary">
                              {conflict.category.charAt(0).toUpperCase() + conflict.category.slice(1)}
                            </Badge>
                          </div>
                        </div>

                        <div className="space-y-3">
                          <div>
                            <h5 className="font-medium mb-1">Recommendation</h5>
                            <p className="text-sm text-muted-foreground">{conflict.recommendation}</p>
                          </div>

                          <div>
                            <h5 className="font-medium mb-1">Detection Details</h5>
                            <p className="text-sm text-muted-foreground">
                              Detected: {new Date(conflict.detectedAt).toLocaleString()}
                            </p>
                            {conflict.resolvedAt && (
                              <p className="text-sm text-muted-foreground">
                                Resolved: {new Date(conflict.resolvedAt).toLocaleString()}
                              </p>
                            )}
                          </div>

                          <div className="flex gap-2">
                            <Button size="sm" variant="outline">
                              View in Document
                            </Button>
                            <Button size="sm" variant="outline">
                              Mark as Resolved
                            </Button>
                          </div>
                        </div>
                      </div>
                    </CollapsibleContent>
                  </Collapsible>
                </CardContent>
              </Card>
            ))}

              {filteredConflicts.length === 0 && (
                <div className="text-center py-8">
                  <AlertTriangle className="h-12 w-12 text-muted-foreground mx-auto mb-4" />
                  <h3 className="text-lg font-semibold mb-2">No conflicts found</h3>
                  <p className="text-muted-foreground">
                    {!currentTaskId 
                      ? "Start an analysis to detect conflicts"
                      : searchTerm || severityFilter !== "all" || statusFilter !== "all" || categoryFilter !== "all"
                      ? "Try adjusting your search criteria or filters"
                      : "No legal conflicts detected in the analyzed document"}
                  </p>
                </div>
              )}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
