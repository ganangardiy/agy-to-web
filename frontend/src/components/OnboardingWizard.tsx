import React, { useEffect, useState } from 'react'
import {
  Sparkles,
  CheckCircle2,
  AlertCircle,
  RefreshCw,
  ArrowRight,
  Lock,
  Globe,
  Laptop,
  Folder,
} from 'lucide-react'
import { api } from '../api/client'
import type { SetupStatus } from '../types'

interface OnboardingWizardProps {
  onComplete: () => void
}

export const OnboardingWizard: React.FC<OnboardingWizardProps> = ({ onComplete }) => {
  const [step, setStep] = useState<1 | 2>(1)
  const [status, setStatus] = useState<SetupStatus | null>(null)
  const [checking, setChecking] = useState(true)

  const [accessMode, setAccessMode] = useState<'local' | 'network'>(() => {
    const h = window.location.hostname
    return h === 'localhost' || h === '127.0.0.1' || h === '::1' ? 'local' : 'network'
  })
  const [port, setPort] = useState('8797')
  const [passcode, setPasscode] = useState('')
  const [confirmPasscode, setConfirmPasscode] = useState('')
  const [cwd, setCwd] = useState('~')

  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  const checkEnv = async () => {
    setChecking(true)
    setError('')
    try {
      const data = await api.setupStatus()
      setStatus(data)
      setPort(String(data.default_port || 8797))
      setCwd(data.default_cwd || '~')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to check environment')
    } finally {
      setChecking(false)
    }
  }

  useEffect(() => {
    void checkEnv()
  }, [])

  const handleFinish = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')

    const host = accessMode === 'network' ? '0.0.0.0' : '127.0.0.1'
    if (accessMode === 'network' && passcode.trim().length < 4) {
      setError('Please set a passcode (at least 4 characters) for network / Tailscale access.')
      return
    }
    if (passcode && passcode !== confirmPasscode) {
      setError('Passcodes do not match.')
      return
    }

    setSaving(true)
    try {
      await api.setupComplete({
        host,
        port: Number(port) || 8797,
        passcode: passcode.trim(),
        cwd: cwd.trim() || '~',
      })
      onComplete()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Setup failed')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center px-4 py-10 bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <div className="w-full max-w-lg rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-7 shadow-sm">
        {/* Header */}
        <div className="flex items-center justify-between mb-6">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-[#d97757]/12 text-[#d97757] flex items-center justify-center">
              <Sparkles className="w-5 h-5" />
            </div>
            <div>
              <h1 className="font-serif text-lg font-medium leading-tight">Welcome to Agy to Web</h1>
              <p className="text-xs text-[var(--text-muted)]">First-time setup · Step {step} of 2</p>
            </div>
          </div>
        </div>

        {step === 1 ? (
          <div className="space-y-5">
            <p className="text-sm text-[var(--text-secondary)]">
              Let&apos;s verify your local <code className="font-mono text-xs">agy</code> CLI and shared server before getting started.
            </p>

            <div className="space-y-2.5">
              <div className="flex items-center justify-between p-3.5 rounded-xl bg-[var(--bg-canvas)] border border-[var(--border-subtle)]">
                <div className="flex items-center gap-2.5 min-w-0">
                  {status?.agy_found ? (
                    <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0" />
                  ) : (
                    <AlertCircle className="w-4 h-4 text-amber-500 shrink-0" />
                  )}
                  <div className="min-w-0">
                    <div className="text-sm font-medium">Antigravity CLI (`agy`)</div>
                    <div className="text-xs font-mono text-[var(--text-muted)] truncate">
                      {checking ? 'Checking...' : status?.agy_bin || 'Not found'}
                    </div>
                  </div>
                </div>
              </div>

              <div className="flex items-center justify-between p-3.5 rounded-xl bg-[var(--bg-canvas)] border border-[var(--border-subtle)]">
                <div className="flex items-center gap-2.5 min-w-0">
                  {status?.agy_server.running ? (
                    <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0" />
                  ) : (
                    <AlertCircle className="w-4 h-4 text-amber-500 shrink-0" />
                  )}
                  <div className="min-w-0">
                    <div className="text-sm font-medium">Shared `agy server`</div>
                    <div className="text-xs text-[var(--text-muted)]">
                      {checking
                        ? 'Checking...'
                        : status?.agy_server.running
                          ? 'Running and ready for live sync'
                          : 'Not running — run `agy server start` in your terminal'}
                    </div>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => void checkEnv()}
                  disabled={checking}
                  className="p-1.5 rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-surface-hover)] hover:text-[var(--text-primary)]"
                  title="Re-check"
                >
                  <RefreshCw className={`w-4 h-4 ${checking ? 'animate-spin' : ''}`} />
                </button>
              </div>
            </div>

            {error && (
              <p className="text-xs text-red-600 bg-red-500/10 border border-red-500/20 rounded-lg px-3 py-2">
                {error}
              </p>
            )}

            <button
              type="button"
              onClick={() => setStep(2)}
              className="w-full py-2.5 rounded-xl bg-[#d97757] hover:bg-[#c76444] text-white text-sm font-medium flex items-center justify-center gap-2 transition-colors"
            >
              <span>Continue</span>
              <ArrowRight className="w-4 h-4" />
            </button>
          </div>
        ) : (
          <form onSubmit={handleFinish} className="space-y-4">
            {/* Access Mode */}
            <div>
              <label className="block text-xs font-medium text-[var(--text-secondary)] mb-2">
                Access Mode
              </label>
              <div className="grid grid-cols-2 gap-2.5">
                <button
                  type="button"
                  onClick={() => setAccessMode('local')}
                  className={`p-3 rounded-xl border text-left transition-colors ${
                    accessMode === 'local'
                      ? 'border-[#d97757] bg-[#d97757]/5'
                      : 'border-[var(--border-subtle)] bg-[var(--bg-canvas)]'
                  }`}
                >
                  <Laptop className="w-4 h-4 text-[#d97757] mb-1.5" />
                  <div className="text-xs font-medium">Local Only</div>
                  <div className="text-[11px] text-[var(--text-muted)]">127.0.0.1 / Tailscale Serve</div>
                </button>

                <button
                  type="button"
                  onClick={() => setAccessMode('network')}
                  className={`p-3 rounded-xl border text-left transition-colors ${
                    accessMode === 'network'
                      ? 'border-[#d97757] bg-[#d97757]/5'
                      : 'border-[var(--border-subtle)] bg-[var(--bg-canvas)]'
                  }`}
                >
                  <Globe className="w-4 h-4 text-[#d97757] mb-1.5" />
                  <div className="text-xs font-medium">LAN / Tailscale IP</div>
                  <div className="text-[11px] text-[var(--text-muted)]">0.0.0.0 (passcode required)</div>
                </button>
              </div>
            </div>

            {/* Passcode */}
            <div className="space-y-2">
              <label className="block text-xs font-medium text-[var(--text-secondary)]">
                Passcode {accessMode === 'local' ? '(optional for local-only)' : '(required)'}
              </label>
              <div className="relative">
                <Lock className="w-3.5 h-3.5 text-[var(--text-muted)] absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="password"
                  value={passcode}
                  onChange={(e) => setPasscode(e.target.value)}
                  placeholder="Set a login passcode"
                  className="w-full pl-9 pr-3 py-2 rounded-xl bg-[var(--bg-canvas)] border border-[var(--border-subtle)] text-sm focus:outline-none focus:border-[#d97757]"
                />
              </div>
              {passcode && (
                <input
                  type="password"
                  value={confirmPasscode}
                  onChange={(e) => setConfirmPasscode(e.target.value)}
                  placeholder="Confirm passcode"
                  className="w-full px-3 py-2 rounded-xl bg-[var(--bg-canvas)] border border-[var(--border-subtle)] text-sm focus:outline-none focus:border-[#d97757]"
                />
              )}
            </div>

            {/* Working directory */}
            <div>
              <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1.5">
                Default Working Directory
              </label>
              <div className="relative">
                <Folder className="w-3.5 h-3.5 text-[var(--text-muted)] absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={cwd}
                  onChange={(e) => setCwd(e.target.value)}
                  placeholder="~"
                  className="w-full pl-9 pr-3 py-2 rounded-xl bg-[var(--bg-canvas)] border border-[var(--border-subtle)] text-sm font-mono focus:outline-none focus:border-[#d97757]"
                />
              </div>
            </div>

            {error && (
              <p className="text-xs text-red-600 bg-red-500/10 border border-red-500/20 rounded-lg px-3 py-2">
                {error}
              </p>
            )}

            <div className="flex items-center gap-2.5 pt-1">
              <button
                type="button"
                onClick={() => setStep(1)}
                className="px-4 py-2.5 rounded-xl border border-[var(--border-subtle)] text-sm text-[var(--text-secondary)] hover:bg-[var(--bg-surface-hover)]"
              >
                Back
              </button>
              <button
                type="submit"
                disabled={saving}
                className="flex-1 py-2.5 rounded-xl bg-[#d97757] hover:bg-[#c76444] disabled:opacity-50 text-white text-sm font-medium transition-colors"
              >
                {saving ? 'Saving...' : 'Complete Setup'}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  )
}
