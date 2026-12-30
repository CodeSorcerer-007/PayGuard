import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import { ChevronLeft, ChevronRight, Cpu, Play, ShieldAlert, Square, Usb } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api'
import { formatIstShort } from '../format'
import type { MonitorAlert, MonitorStatus } from '../types'

const SWISS_EASE = [0.16, 1, 0.3, 1] as const

interface MonitorConsoleSectionProps {
  monitor: MonitorStatus | null
  demoMode: boolean
  isOwner: boolean
  displayState?: string
  displayVerified?: boolean
  onRefresh: () => Promise<void>
}

function categoryBadgeClass(cat: MonitorAlert['category']): string {
  if (cat === 'APPROVED') return 'ok'
  if (cat === 'SUSPICIOUS') return 'warn'
  if (cat === 'ACTIVE') return 'accent'
  return 'bad'
}

export function MonitorConsoleSection({
  monitor,
  demoMode,
  isOwner,
  displayState,
  displayVerified,
  onRefresh,
}: MonitorConsoleSectionProps) {
  const [busy, setBusy] = useState(false)
  const [slideDir, setSlideDir] = useState<1 | -1>(1)
  const [burstResults, setBurstResults] = useState<MonitorAlert[] | null>(null)
  const [feedback, setFeedback] = useState<{ kind: 'ok' | 'warn' | 'bad'; text: string } | null>(null)
  const reduce = useReducedMotion()

  async function runButton(button: 'STOP' | 'RESUME' | 'NEXT' | 'PREV') {
    setBusy(true)
    setFeedback(null)
    if (button === 'NEXT') setSlideDir(1)
    if (button === 'PREV') setSlideDir(-1)
    try {
      const res = await api.monitorButton(button)
      if (button === 'STOP') {
        setFeedback({ kind: 'bad', text: 'Emergency stop latched by backend. Active permissions revoked.' })
      } else if (button === 'RESUME') {
        if (res.result === 'RECOVERY_REQUESTED') {
          setFeedback({
            kind: 'warn',
            text: 'Authorised recovery started. Complete the 2s Key hold to clear Stop.',
          })
        } else if (res.ok) {
          setFeedback({ kind: 'ok', text: 'Monitoring active (emergency stop is clear).' })
        } else {
          setFeedback({ kind: 'warn', text: res.detail || 'Clear emergency stop via authorised recovery first.' })
        }
      }
      await onRefresh()
    } catch (e) {
      setFeedback({ kind: 'bad', text: e instanceof Error ? e.message : 'Console button command failed.' })
    } finally {
      setBusy(false)
    }
  }

  async function runDemo() {
    setBusy(true)
    setFeedback(null)
    try {
      const res = await api.monitorDemo(true, true)
      setBurstResults(res.results)
      if (res.stopped_during_run) {
        setFeedback({
          kind: 'bad',
          text: `Emergency stop blocked all ${res.total_requests} simultaneous AI agent requests.`,
        })
      } else {
        setFeedback({
          kind: 'warn',
          text: `Multi-agent burst complete: ${res.approved_count} approved, ${res.suspicious_count} suspicious, ${res.rejected_count} rejected.`,
        })
      }
      await onRefresh()
    } catch (e) {
      setFeedback({ kind: 'bad', text: e instanceof Error ? e.message : 'Could not run multi-agent demo.' })
    } finally {
      setBusy(false)
    }
  }

  if (!monitor) {
    return (
      <section className="monitor-section" aria-label="Hardware Monitoring Console">
        <div className="monitor-head">
          <span className="monitor-title-row">
            <Cpu size={15} aria-hidden="true" />
            <strong>Hardware Monitoring Console</strong>
          </span>
          <span className="badge">Connecting…</span>
        </div>
      </section>
    )
  }

  const stateClass =
    monitor.system_state === 'STOPPED'
      ? 'bad'
      : monitor.system_state === 'ALERT'
      ? 'warn'
      : 'ok'

  const connLabel = monitor.connected
    ? `USB connected${monitor.port ? ` (${monitor.port})` : ''}`
    : monitor.port
    ? 'Disconnected (software active)'
    : 'No USB attached'

  const sel = monitor.selected_alert
  const lastBtn = monitor.latest_button_action

  return (
    <section
      className={`monitor-section ${monitor.stopped ? 'is-stopped' : ''}`}
      aria-label="Hardware Monitoring Console"
    >
      <div className="monitor-head">
        <div className="monitor-title-group">
          <span className="monitor-title-row">
            <Cpu size={16} strokeWidth={1.9} aria-hidden="true" />
            <strong>Hardware Monitoring Console</strong>
          </span>
          <span className="monitor-sub">
            Optional ESP32 + 1.96&quot; OLED companion. Every rule is enforced on the host backend.
          </span>
        </div>

        <div className="monitor-badges">
          <span className={`badge ${monitor.connected ? 'ok' : ''}`}>
            <Usb size={12} aria-hidden="true" />
            {connLabel}
          </span>
          <span className={`badge ${stateClass}`} data-testid="monitor-state-badge">
            {monitor.system_state}
          </span>
        </div>
      </div>

      <div className="monitor-stat-strip" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))' }}>
        <div className="monitor-stat">
          <span className="field-label mono">OLED STATUS</span>
          <span className={`monitor-stat-val ${displayState === 'fault' ? 'bad-text' : monitor.connected || displayVerified ? 'ok-text' : ''}`} data-testid="monitor-oled-status">
            {monitor.oled_status === 'CONNECTED'
              ? 'USB OLED OK'
              : monitor.oled_status === 'DISCONNECTED'
              ? 'DISCONNECTED'
              : displayState === 'fault'
              ? 'FAULT'
              : displayVerified
              ? 'MIRROR OK'
              : 'UNVERIFIED'}
          </span>
        </div>
        <div className="monitor-stat">
          <span className="field-label mono">ACTIVE REQUESTS</span>
          <span className="monitor-stat-val num" data-testid="monitor-active-count">
            {monitor.active_requests}
          </span>
        </div>
        <div className="monitor-stat">
          <span className="field-label mono">SUSPICIOUS</span>
          <span
            className={`monitor-stat-val num ${monitor.suspicious_count > 0 ? 'warn-text' : ''}`}
            data-testid="monitor-suspicious-count"
          >
            {monitor.suspicious_count}
          </span>
        </div>
        <div className="monitor-stat">
          <span className="field-label mono">EMERGENCY STOP</span>
          <span className={`monitor-stat-val ${monitor.stopped ? 'bad-text' : 'ok-text'}`}>
            {monitor.stopped ? 'STOPPED' : 'Clear'}
          </span>
        </div>
        <div className="monitor-stat">
          <span className="field-label mono">LAST BUTTON ACTION</span>
          <span className="monitor-stat-sub" data-testid="monitor-last-button">
            {lastBtn
              ? `${lastBtn.button} (${lastBtn.result}, ${formatIstShort(lastBtn.ts)})`
              : 'None yet'}
          </span>
        </div>
      </div>

      {/* Matte anodized hardware OLED mirror bezel */}
      <div className="monitor-oled-bezel">
        <div className="monitor-oled-box" role="region" aria-live="polite" aria-label="Selected console alert">
          <div className="row-between">
            <span className="monitor-oled-label mono">
              OLED preview {monitor.alert_total > 0 ? `${monitor.alert_index + 1}/${monitor.alert_total}` : '0/0'}
            </span>
            <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
              {sel && (
                <span className={`badge oled-badge ${categoryBadgeClass(sel.category)}`}>
                  {sel.category === 'SUSPICIOUS' && <ShieldAlert size={11} aria-hidden="true" />}
                  {sel.category}
                </span>
              )}
              <motion.button
                type="button"
                whileTap={{ y: 1.5 }}
                className="btn-keycap xs"
                disabled={busy || !isOwner}
                onClick={() => runButton('PREV')}
                title="Button 4: Previous alert"
                aria-label="Prev"
              >
                <ChevronLeft size={13} aria-hidden="true" />
                Prev
              </motion.button>
              <motion.button
                type="button"
                whileTap={{ y: 1.5 }}
                className="btn-keycap xs"
                disabled={busy || !isOwner}
                onClick={() => runButton('NEXT')}
                title="Button 3: Next alert"
                aria-label="Next"
              >
                Next
                <ChevronRight size={13} aria-hidden="true" />
              </motion.button>
            </div>
          </div>

          <AnimatePresence mode="wait">
            {monitor.oled_mode && !monitor.stopped ? (
              <motion.div
                key={`oled-sec-${monitor.oled_mode}-${monitor.oled_line2}`}
                className="monitor-alert-body"
                initial={reduce ? false : { opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                transition={{ duration: 0.16, ease: SWISS_EASE }}
              >
                <span className="mono monitor-alert-main">{monitor.oled_line1 || monitor.oled_mode}</span>
                <span className="monitor-alert-meta mono">{monitor.oled_line2 || ''}</span>
              </motion.div>
            ) : sel ? (
              <motion.div
                key={`${sel.tx_id}-${monitor.alert_index}`}
                className="monitor-alert-body"
                initial={reduce ? false : { opacity: 0, x: slideDir * 16 }}
                animate={{ opacity: 1, x: 0 }}
                exit={reduce ? undefined : { opacity: 0, x: slideDir * -16 }}
                transition={{ duration: 0.18, ease: SWISS_EASE }}
              >
                <span className="mono monitor-alert-main">
                  {sel.agent_id}  {sel.amount_inr}  {sel.seller_id}
                </span>
                <span className="monitor-alert-meta mono">
                  {sel.reason_code} ({sel.status})
                </span>
              </motion.div>
            ) : (
              <motion.div key="empty" className="monitor-alert-body monitor-alert-meta mono">
                No payment requests yet. Run the multi-agent demo to inspect simultaneous requests on the OLED mirror.
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </div>

      {/* Live 4-agent burst breakdown cascade */}
      <AnimatePresence>
        {burstResults && burstResults.length > 0 && (
          <motion.div
            className="burst-grid"
            initial={reduce ? false : { opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.22, ease: SWISS_EASE }}
          >
            {burstResults.map((item, idx) => (
              <motion.div
                key={item.tx_id}
                className={`burst-row cat-${item.category.toLowerCase()}`}
                initial={reduce ? false : { opacity: 0, x: -10 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ delay: reduce ? 0 : idx * 0.06, duration: 0.22, ease: SWISS_EASE }}
              >
                <span className="mono burst-agent">{item.agent_id}</span>
                <span className="mono burst-amt">{item.amount_inr}</span>
                <span className="burst-seller">{item.seller_id}</span>
                <span className={`badge ${categoryBadgeClass(item.category)}`}>{item.category}</span>
              </motion.div>
            ))}
          </motion.div>
        )}
      </AnimatePresence>

      {/* Tactile actuator action bar */}
      {isOwner && (
        <div className="monitor-action-bar">
          {demoMode && (
            <motion.button
              type="button"
              whileTap={{ y: 1.5 }}
              className="btn btn-ghost btn-sm"
              disabled={busy}
              onClick={runDemo}
            >
              <Play size={13} aria-hidden="true" />
              Run Multi-Agent Demo
            </motion.button>
          )}
          <div className="monitor-action-right">
            <motion.button
              type="button"
              whileTap={{ y: 1.5 }}
              className="btn btn-ghost btn-sm"
              disabled={busy}
              onClick={() => runButton('RESUME')}
              title="Simulated Button 2: Resume (requires authorised stop clearance)"
            >
              {monitor.connected ? 'Resume' : 'Simulate Resume'}
            </motion.button>
            <motion.button
              type="button"
              whileTap={{ y: 1.5 }}
              className="btn-stop btn-sm"
              disabled={busy}
              onClick={() => runButton('STOP')}
              title="Simulated Button 1: Emergency stop (enforced by backend)"
            >
              <Square size={9} fill="currentColor" stroke="none" aria-hidden="true" />
              {monitor.connected ? 'STOP' : 'Simulate STOP'}
            </motion.button>
          </div>
        </div>
      )}

      {monitor.last_error && !monitor.connected && (
        <div className="banner warn" style={{ padding: '8px 12px', fontSize: 12.5 }}>
          USB link: {monitor.last_error}
        </div>
      )}

      {feedback && (
        <div className={`banner ${feedback.kind}`} role="status" style={{ padding: '8px 12px', fontSize: 12.5 }}>
          {feedback.text}
        </div>
      )}

      <p className="monitor-disclaimer">
        Non-authorising companion: the ESP32 never approves payments and is not claimed to be tamper-proof. Backend stop stays enforced if USB disconnects.
      </p>
    </section>
  )
}
