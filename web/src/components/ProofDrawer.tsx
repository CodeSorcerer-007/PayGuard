import { motion } from 'motion/react'
import { useState } from 'react'
import { Check, Download, X } from 'lucide-react'
import { api } from '../api'
import { formatInr, formatIst, shortHex } from '../format'
import { humanAgentMode, humanCheckName, humanPurpose, humanReasonBody, humanReasonHeadline, humanSeller } from '../humanize'
import type { Permission, TransactionRecord, VerifyReport } from '../types'

interface Props {
  tx: TransactionRecord
  permission: Permission | null
  demoMode: boolean
  isOwner: boolean
  onClose: () => void
  onAfterAction: () => void
}

export function ProofDrawer({ tx, permission, demoMode, isOwner, onClose, onAfterAction }: Props) {
  const [report, setReport] = useState<VerifyReport | null>(null)
  const [label, setLabel] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')

  async function verify(alterCopy: boolean) {
    setBusy(true)
    setErr('')
    try {
      const ev = await api.exportEvidence(tx.tx_id)
      const rep = await api.verifyEvidence(ev, alterCopy)
      setReport(rep)
      setLabel(alterCopy ? 'Tampered copy (₹+1)' : 'Original receipt')
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Could not verify receipt')
    } finally {
      setBusy(false)
    }
  }

  async function downloadJson() {
    setBusy(true)
    setErr('')
    try {
      const ev = await api.exportEvidence(tx.tx_id)
      const blob = new Blob([JSON.stringify(ev, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `payguard-receipt-${tx.tx_id}.json`
      a.click()
      URL.revokeObjectURL(url)
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Could not export receipt')
    } finally {
      setBusy(false)
    }
  }

  async function runReplay() {
    setBusy(true)
    setErr('')
    try {
      await api.simulateTx(tx.tx_id, 'replay')
      onAfterAction()
      onClose()
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Replay check failed')
    } finally {
      setBusy(false)
    }
  }

  const paid = tx.status === 'PAID'

  return (
    <motion.div
      className="drawer-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="Receipt details"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      transition={{ duration: 0.18 }}
      onClick={(e) => { if (e.target === e.currentTarget) onClose() }}
    >
      <motion.div
        className="drawer-panel"
        initial={{ x: 64, opacity: 0.85 }}
        animate={{ x: 0, opacity: 1 }}
        exit={{ x: 64, opacity: 0 }}
        transition={{ type: 'spring', stiffness: 420, damping: 36 }}
      >
        <div className="drawer-kicker">
          <span className="mono">{tx.tx_id}</span>
          <span className={`badge ${paid ? 'ok' : 'bad'}`}>{paid ? 'Settled' : 'Deflected'}</span>
        </div>

        <div className="row-between">
          <div>
            <span className={`badge ${paid ? 'ok' : 'bad'}`}>{paid ? 'Paid' : 'No money charged'}</span>
            <h2 className="drawer-title">{humanReasonHeadline(tx)}</h2>
            <p className="drawer-ts mono">{formatIst(tx.decided_at || tx.issued_at)}</p>
          </div>
          <button type="button" className="btn btn-ghost btn-sm no-print" onClick={onClose}>Close</button>
        </div>

        <p style={{ margin: 0, color: 'var(--ink-secondary)', fontSize: 14.5 }}>{humanReasonBody(tx)}</p>

        <div className="drawer-summary">
          <div>
            <div className="field-label mono">AMOUNT CHARGED</div>
            <div className="pass-item-value num" style={{ fontSize: 24, color: paid ? 'var(--verified)' : 'var(--ink)' }}>
              {formatInr(tx.debited_paise, true)}
            </div>
          </div>
          <div>
            <div className="field-label mono">SELLER</div>
            <div className="pass-item-value">{humanSeller(tx.requested_seller_id)}</div>
          </div>
          <div>
            <div className="field-label mono">BALANCE CHANGE</div>
            <div className="pass-item-value num" style={{ fontSize: 13.5 }}>
              {formatInr(tx.balance_before_paise, true)} → {formatInr(tx.balance_after_paise, true)}
            </div>
          </div>
          <div>
            <div className="field-label mono">SUBMITTED BY</div>
            <div className="pass-item-value" style={{ fontSize: 13.5 }}>{humanAgentMode(tx.agent_mode)}</div>
          </div>
        </div>

        <div className="no-print" style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
          <button type="button" className="btn btn-primary btn-sm" disabled={busy || !tx.receipt_id} onClick={() => verify(false)}>
            Verify original
          </button>
          <button type="button" className="btn btn-ghost btn-sm" disabled={busy || !tx.receipt_id} onClick={() => verify(true)}>
            Test changing ₹1
          </button>
          <button type="button" className="btn btn-ghost btn-sm" disabled={busy || !tx.receipt_id} onClick={downloadJson}>
            <Download size={14} /> Download proof
          </button>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => window.print()}>
            Print
          </button>
          {demoMode && isOwner && paid && (
            <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={runReplay}>
              Try charging again
            </button>
          )}
        </div>

        {err && <div className="banner bad">{err}</div>}
        {busy && !report && <div className="banner verify-scan mono">Scanning Ed25519 cryptographic signature…</div>}
        {report && (
          <div className={`banner ${report.valid ? 'ok' : 'bad'}`} style={{ flexDirection: 'column', alignItems: 'flex-start' }}>
            <strong style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              {report.valid ? <Check size={15} /> : <X size={15} />} {label}: {report.valid ? 'Genuine & unchanged' : 'Tampering detected'}
            </strong>
            {report.first_failure && (
              <span style={{ fontSize: 12.5 }}>{report.first_failure.detail}</span>
            )}
          </div>
        )}

        <details className="disclosure">
          <summary>Technical proof and signatures</summary>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14, marginTop: 10 }}>
            <dl className="kv">
              <dt>Reference</dt><dd className="mono">{tx.ledger_ref || 'None (₹0 debited)'}</dd>
              <dt>Reason code</dt><dd className="mono">{tx.reason_code}</dd>
              <dt>Transaction ID</dt><dd className="mono">{tx.tx_id}</dd>
              <dt>Audit sequence</dt><dd className="mono">#{tx.event_seq ?? '—'}</dd>
            </dl>

            {permission && (
              <div>
                <div className="mono" style={{ fontSize: 11.5, fontWeight: 600, color: 'var(--ink-secondary)', marginBottom: 6 }}>
                  WHAT WAS SIGNED ({permission.mode})
                </div>
                <dl className="kv" style={{ marginBottom: 8 }}>
                  <dt>Seller ID</dt><dd className="mono">{permission.seller_id} ({permission.destination_ref})</dd>
                  <dt>Purpose</dt><dd>{humanPurpose(permission.purpose)} ({permission.purpose})</dd>
                  <dt>Key ID</dt><dd className="mono">{shortHex(permission.key_fingerprint, 20)}</dd>
                </dl>
                <pre className="code-block">{permission.payload_ascii}</pre>
                <div className="mono" style={{ fontSize: 11, color: 'var(--ink-muted)', marginTop: 6, marginBottom: 4 }}>ED25519 SIGNATURE</div>
                <pre className="code-block">{permission.signature_hex}</pre>
              </div>
            )}

            {tx.untrusted_excerpt && (
              <div>
                <div className="mono" style={{ fontSize: 11.5, fontWeight: 600, color: 'var(--warn)', marginBottom: 4 }}>
                  QUARANTINED SELLER TEXT (INERT PLAIN TEXT)
                </div>
                <pre className="inert-note">{tx.untrusted_excerpt}</pre>
              </div>
            )}

            <div>
              <div className="mono" style={{ fontSize: 11.5, fontWeight: 600, color: 'var(--ink-secondary)', marginBottom: 6 }}>RULE CHECK TRACE</div>
              <div className="compare-list">
                {tx.decision_trace.map((step, i) => (
                  <div key={i} className={`compare-row ${step.status === 'FAIL' ? 'mismatch' : ''}`} style={{ gridTemplateColumns: '1fr auto', padding: '8px 6px' }}>
                    <div>
                      <strong>{humanCheckName(step.check)}</strong>
                      <div className="mono" style={{ fontSize: 11, color: 'var(--ink-muted)' }}>
                        expected {String(step.expected)}, got {String(step.actual)}
                      </div>
                    </div>
                    <span className={`badge ${step.status === 'PASS' ? 'ok' : 'bad'}`}>{step.status}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </details>
      </motion.div>
    </motion.div>
  )
}
