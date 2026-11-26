export type ValueState = 'unknown' | 'known' | 'unspecified'
export type RequirementStatus = 'collecting' | 'ready'
export type ResponseStrategy = 'exploration' | 'consultation' | 'reference_plan' | 'concrete_plan' | 'modification' | 'general' | 'tool_limited'

export interface Travelers {
  adults: number | null
  children: number | null
  seniors: number | null
  total: number | null
  composition_confirmed: boolean
}
export interface Budget { amount: number; currency: 'CNY'; scope: 'total' | 'per_person' }
export interface Requirements {
  origin: string | null
  destination: string | null
  start_date: string | null
  start_date_state: ValueState
  days: number | null
  travelers: Travelers | null
  budget: Budget | null
  budget_state: ValueState
  preferences: string[]
  constraints: string[]
  transport: string | null
  transport_state: ValueState
  must_visit: string[]
  excluded_places: string[]
  status: RequirementStatus
}
export interface PendingConfirmation { field: string; proposed_value: string; reason: string }
export interface Clarification { field: string; question: string; reason: string }
export interface ReferencePlanDay { day: number; title: string; activities: string[] }
export interface ReferencePlan {
  plan_id: string
  destination: string
  days: number
  title: string
  daily: ReferencePlanDay[]
  assumptions: string[]
  validation_status: 'reference_only'
  source_request_id: string | null
}
export interface SessionState {
  session_id: string
  requirements: Requirements
  missing_fields: string[]
  pending_confirmations: PendingConfirmation[]
  status: RequirementStatus
  requirements_version: number
  response_strategy: ResponseStrategy
  answerable: boolean
  required_clarifications: Clarification[]
  optional_fields: string[]
  reference_plan: ReferencePlan | null
}
export interface SessionListItem {
  session_id: string
  title: string
  status: RequirementStatus
  updated_at: string
  requirements_version: number
}
export interface ToolResult { tool: string; status: string; queried_at: string; cached: boolean; demo: boolean; source: string; source_url: string; data: Record<string, unknown>[]; notes: string[] }
export interface Message { role: 'user' | 'assistant'; content: string; request_id: string; created_at: string; tool_results?: ToolResult[] }
export interface MessageResponse extends SessionState { assistant_message: string; tool_results?: ToolResult[] }
export interface PendingSend { text: string; requestId: string }
