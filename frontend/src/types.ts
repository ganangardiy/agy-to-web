export interface AuthState {
  authenticated: boolean
  auth_enabled: boolean
  default_cwd: string
  setup_required?: boolean
  hostname?: string
}

export interface SetupStatus {
  setup_required: boolean
  hostname?: string
  agy_bin: string
  agy_found: boolean
  agy_logged_in?: boolean
  install_command?: string
  agy_server: {
    running: boolean
    exit_code: number
    output: string
  }
  default_host: string
  default_port: number
  default_cwd: string
}

export interface SessionInfo {
  id: string
  size: string
  modified: string
  status: string
  title: string
  is_running: boolean
}

export interface ToolCallSummary {
  name: string
  summary: string
  step_index: number
}

export interface StepItem {
  title: string
  status: 'pending' | 'in_progress' | 'done' | 'skipped' | 'failed' | string
}

export interface QuestionItem {
  question: string
  options: string[]
  is_multi_select: boolean
}

export interface QuestionBlock {
  step_index: number
  questions: QuestionItem[]
  answered: boolean
}

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  text: string
  step_index: number
  created_at: string
  model?: string
  thinking: string[]
  tool_calls: ToolCallSummary[]
  steps?: StepItem[]
  question_block?: QuestionBlock | null
}

export interface LiveSnapshot {
  text: string
  thinking: string[]
  tool_calls: ToolCallSummary[]
  steps?: StepItem[]
  question_block?: QuestionBlock | null
  pending_confirmation?: string | null
  model: string
  step_index: number
}

export interface MessagesResponse {
  conversation_id: string
  messages: ChatMessage[]
  has_more: boolean
  is_running: boolean
  live_snapshot: LiveSnapshot | null
}

export interface ArtifactItem {
  path: string
  name: string
  size: number
  modified: number
  kind: 'text' | 'image' | 'binary'
}

export interface StatusResponse {
  pid: number
  uptime: string
  host: string
  port: number
  agy_bin: string
  default_cwd: string
  running_sessions: string[]
  ws_clients: number
  agy_server: {
    running: boolean
    exit_code: number
    output: string
  }
}

export interface UsageResponse {
  ok: boolean
  exit_code: number
  output: string
}

export interface ModelInfo {
  id: string
  label: string
}

export interface UpdateStatus {
  is_git_repo: boolean
  branch: string
  current_commit: string
  latest_commit: string
  behind: number
  update_available: boolean
  dirty: boolean
  commits: string[]
  error: string
  auto_update_interval?: number
}

export interface Workspace {
  id: string
  name: string
  cwd: string
  created_at: number
}

export interface WorkspacesResponse {
  workspaces: Workspace[]
  assignments: Record<string, string>
}

export type WsEvent =
  | {
      type: 'connected'
      running_ids: string[]
      agy_server_running?: boolean
      agy_server_recovering?: boolean
      agy_server_reason?: string
    }
  | { type: 'pong' }
  | { type: 'session.list_updated' }
  | { type: 'workspaces.updated' }
  | { type: 'server.status'; running: boolean; recovering: boolean; reason?: string }
  | { type: 'turn.started'; conversation_id: string; prompt: string }
  | { type: 'turn.update'; conversation_id: string; snapshot: LiveSnapshot }
  | { type: 'turn.completed'; conversation_id: string; snapshot: LiveSnapshot; cancelled: boolean }
  | { type: 'turn.error'; conversation_id: string; message: string }
