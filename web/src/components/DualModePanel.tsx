import { motion, useReducedMotion } from 'motion/react'
import { Cpu, KeyRound, RefreshCw, ShieldCheck, Usb, AlertTriangle } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../api'
import { shortHex } from '../format'
import type { DashboardSnapshot, RuntimeProfile, RuntimeStatus, SerialPortInfo } from '../types'
import { PanelCard } from './MagicPrimitives'

const SWISS_EASE = [0.16, 1, 0.3, 1] as const

interface DualModePanelProps {
  snapshot: DashboardSnapshot
  isOwner: boolean
  busy: boolean
  onRefresh: () => void
}

function deriveRuntime(snapshot: DashboardSnapshot): RuntimeStatus {
  if (snapshot.runtime) return snapshot.runtime
  const isSim = snapshot.signer_mode === 'simulator'
  return {
    profile: isSim ? 'software' : 'hybrid',
    signer_mode: snapshot.signer_mode,
    serial_port: snapshot.device.port,
    serial_baud: 115200,
    monitor_mode: 'software',
    monitor_port: null,
    monitor_baud: 115200,
    monitor_connected: false,
    signer_online: snapshot.device.online,
    no_silent_fallback: true,
    demo_mode: snapshot.demo_mode,
    simulator_key_enrolled: isSim && Boolean(snapshot.device.enrolled_fingerprint),
    simulator_fingerprint: isSim ? snapshot.device.enrolled_fingerprint : null,
    hardware_key_enrolled: !isSim && Boolean(snapshot.device.enrolled_fingerprint),
    hardware_fingerprint: !isSim ? snapshot.device.enrolled_fingerprint : null,
    active_role: snapshot.device.role,
    active_enrolled_fingerprint: snapshot.device.enrolled_fingerprint,
  }
}

const PROFILE_META: {
  id: RuntimeProfile
  index: string
  title: string
  subtitle: string
  detail: string
}[] = [
  {
    id: 'software',
    index: '01',
    title: 'Software-Only',
    subtitle: 'SIM KEY + SW MONITOR',
    detail: 'Zero USB hardware required. Runs full Ed25519 signing, OLED mirror, ledger, and proofs locally.',
  },
  {
    id: 'hybrid',
    index: '02',
    title: 'Hybrid',
    subtitle: '1 USB ESP32 + 1 SW',
    detail: 'Combine either a real USB Key with the software OLED mirror, or simulator Key with a USB Monitor.',
  },
  {
    id: 'hardware',
    index: '03',
    title: 'Hardware-Combined',
    subtitle: '2 USB ESP32 BOARDS',
    detail: 'Full dual-board rig: physical PG2 Key signer plus dedicated ESP32 Monitor Console over USB.',
  },
]

export function DualModePanel({ snapshot, isOwner, busy, onRefresh }: DualModePanelProps) {
  const runtime = deriveRuntime(snapshot)
  const reduce = useReducedMotion()

  const [signerMode, setSignerMode] = useState<'simulator' | 'serial'>(runtime.signer_mode)
  const [serialPort, setSerialPort] = useState(runtime.serial_port || '')
  const [serialBaud, setSerialBaud] = useState(String(runtime.serial_baud || 115200))
  const [monitorMode, setMonitorMode] = useState<'software' | 'serial'>(runtime.monitor_mode)
  const [monitorPort, setMonitorPort] = useState(runtime.monitor_port || '')
  const [monitorBaud, setMonitorBaud] = useState(String(runtime.monitor_baud || 115200))
  const [ports, setPorts] = useState<SerialPortInfo[]>([])
  const [scanning, setScanning] = useState(false)
  const [applying, setApplying] = useState(false)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  useEffect(() => {
    setSignerMode(runtime.signer_mode)
    setSerialPort(runtime.serial_port || '')
    setSerialBaud(String(runtime.serial_baud || 115200))
    setMonitorMode(runtime.monitor_mode)
    setMonitorPort(runtime.monitor_port || '')
    setMonitorBaud(String(runtime.monitor_baud || 115200))
  }, [
    runtime.signer_mode,
    runtime.serial_port,
    runtime.serial_baud,
    runtime.monitor_mode,
    runtime.monitor_port,
    runtime.monitor_baud,
  ])

  const selectedProfile: RuntimeProfile =
    signerMode === 'serial' && monitorMode === 'serial'
      ? 'hardware'
      : signerMode === 'serial' || monitorMode === 'serial'
      ? 'hybrid'
      : 'software'

  const portConflict =
    signerMode === 'serial' &&
    monitorMode === 'serial' &&
    serialPort.trim() !== '' &&
    serialPort.trim().toLowerCase() === monitorPort.trim().toLowerCase()

  const missingSignerPort = signerMode === 'serial' && serialPort.trim() === ''
  const missingMonitorPort = monitorMode === 'serial' && monitorPort.trim() === ''

  const hasChanges =
    signerMode !== runtime.signer_mode ||
    (signerMode === 'serial' ? serialPort.trim() : '') !== (runtime.serial_port || '') ||
    (signerMode === 'serial' ? Number(serialBaud) : runtime.serial_baud) !== runtime.serial_baud ||
    monitorMode !== runtime.monitor_mode ||
    (monitorMode === 'serial' ? monitorPort.trim() : '') !== (runtime.monitor_port || '') ||
    (monitorMode === 'serial' ? Number(monitorBaud) : runtime.monitor_baud) !== runtime.monitor_baud

  async function scanPorts() {
    setScanning(true)
    setErr('')
    try {
      const res = await api.hardwarePorts()
      setPorts(res.ports)
      if (res.ports.length === 0) {
        setMsg('No USB serial ports detected. Software-Only mode remains ready.')
      } else {
        setMsg(`Detected ${res.ports.length} USB serial port${res.ports.length === 1 ? '' : 's'}.`)
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Could not scan USB ports')
    } finally {
      setScanning(false)
    }
  }

  function chooseProfilePreset(preset: RuntimeProfile) {
    setErr('')
    setMsg('')
    if (preset === 'software') {
      setSignerMode('simulator')
      setMonitorMode('software')
      return
    }
    if (preset === 'hardware') {
      setSignerMode('serial')
      setMonitorMode('serial')
      if (!serialPort && ports[0]) setSerialPort(ports[0].device)
      if (!monitorPort && ports[1] && ports[1].device.toLowerCase() !== (serialPort || ports[0]?.device || '').toLowerCase()) {
        setMonitorPort(ports[1].device)
      }
      return
    }
    // Hybrid preset: default to real USB Key + software OLED mirror (or preserve whichever is already serial)
    if (signerMode === 'simulator' && monitorMode === 'software') {
      setSignerMode('serial')
      setMonitorMode('software')
      if (!serialPort && ports[0]) setSerialPort(ports[0].device)
    }
  }

  async function applyMode() {
    if (portConflict || missingSignerPort || missingMonitorPort) return
    setApplying(true)
    setErr('')
    setMsg('')
    try {
      const res = await api.setRuntimeMode({
        profile: selectedProfile,
        signer_mode: signerMode,
        serial_port: signerMode === 'serial' ? serialPort.trim() : '',
        serial_baud: Number(serialBaud) || 115200,
        monitor_mode: monitorMode,
        monitor_port: monitorMode === 'serial' ? monitorPort.trim() : '',
        monitor_baud: Number(monitorBaud) || 115200,
      })
      const r = res.runtime
      if (r.profile === 'software') {
        setMsg('Switched to Software-Only mode. Simulator Key and OLED mirror are active.')
      } else if (r.profile === 'hardware') {
        setMsg(
          `Switched to Hardware-Combined mode (Key: ${r.serial_port}, Monitor: ${r.monitor_port}). No silent fallback to simulator.`,
        )
      } else {
        setMsg(
          `Switched to Hybrid mode (Key: ${r.signer_mode === 'serial' ? r.serial_port : 'Simulator'}, Monitor: ${r.monitor_mode === 'serial' ? r.monitor_port : 'Software OLED'}).`,
        )
      }
      onRefresh()
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Mode switch rejected')
    } finally {
      setApplying(false)
    }
  }

  const profileTone =
    runtime.profile === 'hardware'
      ? runtime.signer_online && runtime.monitor_connected
        ? 'ok'
        : 'warn'
      : runtime.profile === 'hybrid'
      ? 'warn'
      : 'ok'

  return (
    <PanelCard marks className="panel-pad dual-mode-panel">
      <div className="section-stack" style={{ gap: 18 }}>
        <div className="row-between" style={{ alignItems: 'flex-start' }}>
          <div style={{ flex: 1, minWidth: 220 }}>
            <div className="lab-kicker mono">DUAL-MODE RUNTIME MATRIX</div>
            <h2 className="panel-title">Operating Mode &amp; Hardware Ports</h2>
            <p className="panel-copy">
              Switch explicitly between Software-Only, Hybrid (1 ESP32), and Hardware-Combined (2 ESP32 boards).
              Hardware faults never downgrade silently to the simulator.
            </p>
          </div>
          <span className={`badge ${profileTone}`} data-testid="runtime-profile-badge">
            {runtime.profile.toUpperCase()}
          </span>
        </div>

        {/* 3-Column Swiss Profile Selector */}
        <div className="dual-mode-grid" role="group" aria-label="Operating mode presets">
          {PROFILE_META.map((item) => {
            const isSelected = selectedProfile === item.id
            const isActive = runtime.profile === item.id
            return (
              <motion.button
                key={item.id}
                type="button"
                whileTap={isOwner && !busy && !applying ? { scale: 0.99 } : undefined}
                disabled={!isOwner || busy || applying}
                className={`dual-mode-card ${isSelected ? 'is-selected' : ''} ${isActive ? 'is-active' : ''}`}
                onClick={() => chooseProfilePreset(item.id)}
                data-testid={`mode-preset-${item.id}`}
              >
                <div className="dual-mode-card-head">
                  <span className="mono dual-mode-idx">{item.index} / {item.subtitle}</span>
                  {isActive && <span className="badge ok" style={{ fontSize: 10 }}>LIVE</span>}
                </div>
                <div className="dual-mode-card-title">{item.title}</div>
                <p className="dual-mode-card-copy">{item.detail}</p>
              </motion.button>
            )
          })}
        </div>

        {/* USB Serial Discovery Bar */}
        <div className="dual-mode-ports">
          <div className="row-between">
            <span className="mono dual-mode-section-label">
              <Usb size={13} aria-hidden="true" /> USB SERIAL DISCOVERY
            </span>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              disabled={scanning || busy}
              onClick={scanPorts}
            >
              <RefreshCw size={13} className={scanning ? 'spin-icon' : ''} aria-hidden="true" />
              {scanning ? 'Scanning…' : 'Scan USB ports'}
            </button>
          </div>

          {ports.length > 0 ? (
            <div className="dual-mode-port-list">
              {ports.map((p) => (
                <div key={p.device} className="dual-mode-port-row">
                  <div className="dual-mode-port-info">
                    <span className="mono dual-mode-port-dev">{p.device}</span>
                    <span className="dual-mode-port-desc">
                      {p.description}
                      {p.vid && p.pid ? ` · ${p.vid}:${p.pid}` : ''}
                    </span>
                  </div>
                  <div className="dual-mode-port-actions">
                    {p.in_use_by && (
                      <span className="badge ok" style={{ fontSize: 10 }}>
                        {p.in_use_by.toUpperCase()}
                      </span>
                    )}
                    {isOwner && (
                      <>
                        <button
                          type="button"
                          className="choice-chip"
                          onClick={() => {
                            setSignerMode('serial')
                            setSerialPort(p.device)
                            setErr('')
                          }}
                        >
                          Use as Key
                        </button>
                        <button
                          type="button"
                          className="choice-chip"
                          onClick={() => {
                            setMonitorMode('serial')
                            setMonitorPort(p.device)
                            setErr('')
                          }}
                        >
                          Use as Monitor
                        </button>
                      </>
                    )}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="dual-mode-empty mono">
              No USB scan results shown yet. Click &ldquo;Scan USB ports&rdquo; or enter COM / /dev/serial paths manually below.
            </div>
          )}
        </div>

        {/* Independent Signer + Monitor Config Columns */}
        <div className="dual-mode-subsystems">
          {/* Authorisation Key Signer */}
          <div className="dual-mode-box">
            <div className="row-between">
              <span className="mono dual-mode-box-label">
                <KeyRound size={13} aria-hidden="true" /> AUTHORISATION KEY (SIGNER)
              </span>
              <span className={`badge ${runtime.signer_online ? 'ok' : 'warn'}`} style={{ fontSize: 10 }}>
                {runtime.signer_online ? 'ONLINE' : 'OFFLINE'}
              </span>
            </div>

            <div className="chip-row">
              <button
                type="button"
                className={`choice-chip ${signerMode === 'simulator' ? 'selected' : ''}`}
                disabled={!isOwner || busy || applying}
                onClick={() => setSignerMode('simulator')}
              >
                {signerMode === 'simulator' && <span className="choice-chip-bg" aria-hidden="true" />}
                <span style={{ position: 'relative', zIndex: 1 }}>Practice Simulator</span>
              </button>
              <button
                type="button"
                className={`choice-chip ${signerMode === 'serial' ? 'selected' : ''}`}
                disabled={!isOwner || busy || applying}
                onClick={() => setSignerMode('serial')}
              >
                {signerMode === 'serial' && <span className="choice-chip-bg" aria-hidden="true" />}
                <span style={{ position: 'relative', zIndex: 1 }}>USB Serial (PG2)</span>
              </button>
            </div>

            {signerMode === 'serial' && (
              <div className="dual-mode-fields">
                <div className="input-group">
                  <label htmlFor="dm-signer-port">Key serial port</label>
                  <input
                    id="dm-signer-port"
                    list="dm-serial-ports-list"
                    className="input-field mono"
                    placeholder="COM5 or /dev/ttyUSB0"
                    value={serialPort}
                    disabled={!isOwner || applying}
                    onChange={(e) => setSerialPort(e.target.value)}
                  />
                </div>
                <div className="input-group" style={{ maxWidth: 120, minWidth: 100 }}>
                  <label htmlFor="dm-signer-baud">Baud</label>
                  <input
                    id="dm-signer-baud"
                    className="input-field mono num"
                    value={serialBaud}
                    disabled={!isOwner || applying}
                    onChange={(e) => setSerialBaud(e.target.value)}
                  />
                </div>
              </div>
            )}

            <div className="dual-mode-pin-meta mono">
              <span>SIM PIN: {runtime.simulator_fingerprint ? shortHex(runtime.simulator_fingerprint, 12) : 'UNPAIRED'}</span>
              <span>HW PIN: {runtime.hardware_fingerprint ? shortHex(runtime.hardware_fingerprint, 12) : 'UNPAIRED'}</span>
            </div>
          </div>

          {/* Monitor Console */}
          <div className="dual-mode-box">
            <div className="row-between">
              <span className="mono dual-mode-box-label">
                <Cpu size={13} aria-hidden="true" /> MONITORING CONSOLE (OLED)
              </span>
              <span className={`badge ${runtime.monitor_mode === 'serial' ? (runtime.monitor_connected ? 'ok' : 'warn') : 'ok'}`} style={{ fontSize: 10 }}>
                {runtime.monitor_mode === 'serial'
                  ? runtime.monitor_connected
                    ? 'USB LIVE'
                    : 'DISCONNECTED'
                  : 'SW MIRROR'}
              </span>
            </div>

            <div className="chip-row">
              <button
                type="button"
                className={`choice-chip ${monitorMode === 'software' ? 'selected' : ''}`}
                disabled={!isOwner || busy || applying}
                onClick={() => setMonitorMode('software')}
              >
                {monitorMode === 'software' && <span className="choice-chip-bg" aria-hidden="true" />}
                <span style={{ position: 'relative', zIndex: 1 }}>Software OLED Mirror</span>
              </button>
              <button
                type="button"
                className={`choice-chip ${monitorMode === 'serial' ? 'selected' : ''}`}
                disabled={!isOwner || busy || applying}
                onClick={() => setMonitorMode('serial')}
              >
                {monitorMode === 'serial' && <span className="choice-chip-bg" aria-hidden="true" />}
                <span style={{ position: 'relative', zIndex: 1 }}>USB Serial (ESP32)</span>
              </button>
            </div>

            {monitorMode === 'serial' && (
              <div className="dual-mode-fields">
                <div className="input-group">
                  <label htmlFor="dm-monitor-port">Monitor serial port</label>
                  <input
                    id="dm-monitor-port"
                    list="dm-serial-ports-list"
                    className="input-field mono"
                    placeholder="COM6 or /dev/ttyUSB1"
                    value={monitorPort}
                    disabled={!isOwner || applying}
                    onChange={(e) => setMonitorPort(e.target.value)}
                  />
                </div>
                <div className="input-group" style={{ maxWidth: 120, minWidth: 100 }}>
                  <label htmlFor="dm-monitor-baud">Baud</label>
                  <input
                    id="dm-monitor-baud"
                    className="input-field mono num"
                    value={monitorBaud}
                    disabled={!isOwner || applying}
                    onChange={(e) => setMonitorBaud(e.target.value)}
                  />
                </div>
              </div>
            )}

            <div className="dual-mode-pin-meta mono">
              <span>ROLE: NON-AUTHORISING</span>
              <span>STOP: BACKEND LATCHED</span>
            </div>
          </div>
        </div>

        <datalist id="dm-serial-ports-list">
          {ports.map((p) => (
            <option key={p.device} value={p.device}>{p.description}</option>
          ))}
        </datalist>

        {portConflict && (
          <div className="banner bad">
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              <AlertTriangle size={14} /> Port conflict: the same USB serial port cannot serve both Signer and Monitor.
            </span>
          </div>
        )}
        {missingSignerPort && (
          <div className="banner warn">Enter or select a USB serial port for the PayGuard Key signer.</div>
        )}
        {missingMonitorPort && (
          <div className="banner warn">Enter or select a USB serial port for the ESP32 Monitor Console.</div>
        )}
        {msg && (
          <motion.div
            initial={reduce ? false : { opacity: 0, y: -4 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.2, ease: SWISS_EASE }}
            className="banner ok"
          >
            {msg}
          </motion.div>
        )}
        {err && <div className="banner bad">{err}</div>}

        <div className="dual-mode-footer">
          <span className="dual-mode-invariant mono">
            <ShieldCheck size={14} aria-hidden="true" />
            Switching cancels pending challenges, revokes cross-mode grants, keeps Stop latched, and separates SIM/HW pins.
          </span>
          {isOwner && (
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={busy || applying || portConflict || missingSignerPort || missingMonitorPort || !hasChanges}
              onClick={applyMode}
            >
              {applying ? 'Applying…' : 'Apply mode configuration'}
            </button>
          )}
        </div>
      </div>
    </PanelCard>
  )
}
