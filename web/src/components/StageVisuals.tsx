import {
  Bolt,
  Coins,
  Lock,
  Route,
  ShieldCheck,
  Split,
} from 'lucide-react'

/* Single-weight geometric icons for Swiss Safety Lab index rows */
export function ScenarioIcon({ id }: { id: string }) {
  if (id === 'wrong_seller_750' || id === 'destination_version_mismatch') return <ShieldCheck size={15} strokeWidth={1.85} />
  if (id === 'fee_overrun_810' || id === 'overspend_1500' || id === 'boundary_79999' || id === 'boundary_80000_strict') {
    return <Coins size={15} strokeWidth={1.85} />
  }
  if (id === 'wrong_route_550') return <Route size={15} strokeWidth={1.85} />
  if (id === 'split_payment_cumulative') return <Split size={15} strokeWidth={1.85} />
  if (id === 'parallel_race_20' || id === 'parallel_retries_20') return <Bolt size={15} strokeWidth={1.85} />
  if (id === 'tampered_quote_sig' || id === 'wrong_purpose_hotel') return <Lock size={15} strokeWidth={1.85} />
  return <ShieldCheck size={15} strokeWidth={1.85} />
}
