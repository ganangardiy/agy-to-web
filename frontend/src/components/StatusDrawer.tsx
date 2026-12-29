import React, { useEffect, useState } from 'react'
import { X, RefreshCw, CheckCircle2, XCircle, Server, Gauge, RotateCw, Play, Zap } from 'lucide-react'
import { api } from '../api/client'
import type { StatusResponse, UsageResponse } from '../types'

interface StatusDrawerProps {
  open: boolean
  onClose: () => void
}

export const StatusDrawer: React.FC<StatusDrawerProps> = ({ open, onClose }) => {
  const [statusData, setStatusData] = useState<StatusResponse | null>(null)
  const [usageData, setUsageData] = useState<UsageResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [acting, setActing] = useState<string>('')
  const [actionMessage, setActionMessage] = useState<string>('')
  const [error, setError] = useState('')

  const load = async (refresh = false) => {
    setLoading(true)
    setError('')
    try {
      const [st, us] = await Promise.all([api.getStatus(refresh), api.getUsage(refresh)])
      setStatusData(st)
      setUsageData(us)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load status')
    } finally {
      setLoading(false)
    }
  }

  const handleServerAction = async (action: 'start' | 'restart' | 'force_restart') => {
    setActing(action)
    setError('')
    setActionMessage('')
    try {
      const res = await api.controlServer(action)
      setActionMessage(res.output || (res.ok ? 'agy server is running.' : 'Action finished.'))
      if (!res.ok) {
        setError(res.output || `Server ${action} failed (exit ${res.exit_code})`)
      }
      await load(true)
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to ${action} server`)
    } finally {
      setActing('')
    }
  }

  useEffect(() => {
    if (open) {
      setActionMessage('')
      void load(false)
    }
  }, [open])

  if (!open) return null

  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center p-4 bg-black/50 backdrop-blur-[1px]" onClick={onClose}>
      <div
        className="w-full max-w-2xl max-h-[85vh] rounded-2xl bg-[var(--bg-canvas)] border border-[var(--border-subtle)] flex flex-col shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between px-5 py-3.5 border-b border-[var(--border-subtle)]">
          <h2 className="text-sm font-semibold">System Status &amp; Account Quota</h2>
          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => void load(true)}
              className="p-1.5 rounded-lg hover:bg-[var(--bg-surface-hover)] text-[var(--text-secondary)]"
              title="Refresh"
            >
              <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
            </button>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg hover:bg-[var(--bg-surface-hover)] text-[var(--text-secondary)]"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-5 text-sm">
          {error && (
            <div className="p-3 rounded-xl bg-red-500/10 border border-red-500/20 text-red-400 text-xs">
              {error}
            </div>
          )}

          {actionMessage && !error && (
            <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/20 text-emerald-700 dark:text-emerald-400 text-xs whitespace-pre-wrap font-mono">
              {actionMessage}
            </div>
          )}

          {statusData && (
            <>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <div className="p-3 rounded-xl bg-[var(--bg-surface)] border border-[var(--border-subtle)]">
                  <div className="text-[11px] text-[var(--text-muted)]">agy server</div>
                  <div className="mt-1 flex items-center gap-1.5 font-medium">
                    {statusData.agy_server.running ? (
                      <>
                        <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                        <span>Running</span>
                      </>
                    ) : (
                      <>
                        <XCircle className="w-4 h-4 text-red-400" />
                        <span>Stopped</span>
                      </>
                    )}
                  </div>
                </div>
                <div className="p-3 rounded-xl bg-[var(--bg-surface)] border border-[var(--border-subtle)]">
                  <div className="text-[11px] text-[var(--text-muted)]">Uptime</div>
                  <div className="mt-1 font-medium font-mono text-xs">{statusData.uptime}</div>
                </div>
                <div className="p-3 rounded-xl bg-[var(--bg-surface)] border border-[var(--border-subtle)]">
                  <div className="text-[11px] text-[var(--text-muted)]">Active Runs</div>
                  <div className="mt-1 font-medium">{statusData.running_sessions.length} active</div>
                </div>
                <div className="p-3 rounded-xl bg-[var(--bg-surface)] border border-[var(--border-subtle)]">
                  <div className="text-[11px] text-[var(--text-muted)]">WS Clients</div>
                  <div className="mt-1 font-medium">{statusData.ws_clients}</div>
                </div>
              </div>

              <div>
                <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                  <div className="flex items-center gap-2 text-xs font-semibold text-[var(--text-secondary)]">
                    <Server className="w-3.5 h-3.5 text-[#d97757]" />
                    <span>agy server status</span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    {!statusData.agy_server.running && (
                      <button
                        type="button"
                        disabled={Boolean(acting)}
                        onClick={() => void handleServerAction('start')}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white transition-colors"
                      >
                        <Play className="w-3 h-3" />
                        <span>{acting === 'start' ? 'Starting...' : 'Start'}</span>
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={Boolean(acting)}
                      onClick={() => void handleServerAction('restart')}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs border border-[var(--border-subtle)] bg-[var(--bg-surface)] hover:bg-[var(--bg-surface-hover)] disabled:opacity-50 text-[var(--text-primary)] transition-colors"
                    >
                      <RotateCw className={`w-3 h-3 ${acting === 'restart' ? 'animate-spin' : ''}`} />
                      <span>{acting === 'restart' ? 'Restarting...' : 'Restart'}</span>
                    </button>
                    <button
                      type="button"
                      disabled={Boolean(acting)}
                      onClick={() => void handleServerAction('force_restart')}
                      title="Runs: agy server restart --force"
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs border border-amber-500/30 bg-amber-500/10 hover:bg-amber-500/20 disabled:opacity-50 text-amber-700 dark:text-amber-400 transition-colors"
                    >
                      <Zap className={`w-3 h-3 ${acting === 'force_restart' ? 'animate-pulse' : ''}`} />
                      <span>{acting === 'force_restart' ? 'Restarting...' : 'Force Restart'}</span>
                    </button>
                  </div>
                </div>
                <pre className="p-3.5 rounded-xl bg-[var(--code-bg)] text-[#ecebe6] text-xs font-mono overflow-x-auto whitespace-pre-wrap">
                  {statusData.agy_server.output || '(no output)'}
                </pre>
              </div>
            </>
          )}

          {usageData && (
            <div>
              <div className="flex items-center gap-2 text-xs font-semibold text-[var(--text-secondary)] mb-2">
                <Gauge className="w-3.5 h-3.5 text-[#d97757]" />
                <span>agy usage</span>
              </div>
              <pre className="p-3.5 rounded-xl bg-[var(--code-bg)] text-[#ecebe6] text-xs font-mono overflow-x-auto whitespace-pre-wrap">
                {usageData.output || '(no output)'}
              </pre>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
