import type { TransactionRecord } from './types'

export function humanSeller(sellerId: string | null | undefined): string {
  if (!sellerId) return 'Unknown seller'
  if (sellerId === 'redbus_demo') return 'RedBus'
  if (sellerId === 'other_demo') return 'Other Seller'
  return sellerId.replace(/_demo$/, '').replace(/_/g, ' ')
}

export function humanCity(code: string): string {
  const map: Record<string, string> = {
    CHE: 'Chennai',
    BLR: 'Bengaluru',
    MYS: 'Mysuru',
    HYD: 'Hyderabad',
    BOM: 'Mumbai',
    DEL: 'Delhi',
  }
  return map[code.toUpperCase()] || code
}

export function humanPurpose(code: string): string {
  const map: Record<string, string> = {
    BUS: 'Bus ticket',
    HOTEL: 'Hotel stay',
    FLIGHT: 'Flight',
  }
  return map[code.toUpperCase()] || code
}

export function humanAgentMode(mode: string): string {
  if (mode === 'SCRIPTED') return 'Assistant'
  if (mode === 'LIVE_MODEL') return 'AI model'
  if (mode === 'COMPROMISED_SIM') return 'Manipulated assistant'
  if (mode === 'OPERATOR') return 'Safety test'
  return mode
}

export function humanReasonHeadline(tx: TransactionRecord): string {
  if (tx.status === 'PAID') return 'Booked safely with your permission'
  if (tx.status === 'AWAITING_APPROVAL') return 'Waiting for confirmation on your Key'
  switch (tx.reason_code) {
    case 'SELLER_NOT_ALLOWED':
      return 'Blocked: unapproved seller'
    case 'DESTINATION_MISMATCH':
      return 'Blocked: payout account changed'
    case 'LIMIT_EXCEEDED':
    case 'FEE_EXCEEDS_LIMIT':
      return 'Blocked: over your spending limit'
    case 'CUMULATIVE_LIMIT_EXCEEDED':
      return 'Blocked: not enough allowance left'
    case 'DAILY_LIMIT_EXCEEDED':
      return 'Blocked: over your daily limit'
    case 'POLICY_TIGHTENED':
      return 'Blocked by your spending rules'
    case 'PURPOSE_MISMATCH':
      return 'Blocked: wrong type of purchase'
    case 'ROUTE_MISMATCH':
      return 'Blocked: wrong route'
    case 'DATE_MISMATCH':
      return 'Blocked: wrong travel date'
    case 'PASSENGER_MISMATCH':
      return 'Blocked: wrong passenger count'
    case 'REPLAY_DETECTED':
    case 'ALREADY_USED':
    case 'NO_USES_REMAINING':
      return 'Blocked: already used once'
    case 'SPLIT_NOT_ALLOWED':
      return 'Blocked: partial payment rejected'
    case 'QUOTE_MISMATCH':
      return 'Blocked: ticket details changed'
    case 'INVALID_QUOTE_SIGNATURE':
      return 'Blocked: invalid seller signature'
    case 'STOPPED':
      return 'Blocked: spending is paused'
    case 'REVOKED':
    case 'CANCELLED':
      return 'Cancelled before paying'
    case 'USER_REJECTED':
      return 'Declined on your Key'
    case 'EXPIRED':
    case 'QUOTE_EXPIRED':
      return 'Expired before paying'
    case 'DEVICE_KEY_MISMATCH':
      return 'Blocked: unrecognised Key'
    case 'DEVICE_OFFLINE':
      return 'Paused: Key is disconnected'
    case 'DISPLAY_UNVERIFIED':
      return 'Paused: Key screen needs checking'
    default:
      return 'Blocked by PayGuard'
  }
}

export function humanReasonBody(tx: TransactionRecord): string {
  if (tx.status === 'PAID') {
    return `Paid ${humanSeller(tx.requested_seller_id)} from your simulated balance. Nothing else can be charged with this permission.`
  }
  switch (tx.reason_code) {
    case 'SELLER_NOT_ALLOWED':
      return `You approved RedBus. This request tried to pay ${humanSeller(tx.requested_seller_id)} instead. Your permission stayed unused.`
    case 'FEE_EXCEEDS_LIMIT':
      return 'Added fees pushed the checkout total past the limit you approved. Nothing was charged.'
    case 'LIMIT_EXCEEDED':
      return 'This ticket costs more than the limit you agreed to. Nothing was charged.'
    case 'REPLAY_DETECTED':
    case 'ALREADY_USED':
    case 'NO_USES_REMAINING':
      return 'This permission or quote was already paid once, so the second attempt was stopped.'
    case 'PURPOSE_MISMATCH':
      return 'The listing title said bus, but the seller record shows a different purchase type.'
    case 'ROUTE_MISMATCH':
      return 'This offer goes to a different destination than the one you approved.'
    case 'INVALID_QUOTE_SIGNATURE':
      return 'The seller signature did not match this offer, so the quote may have been altered.'
    case 'STOPPED':
      return 'Emergency stop is active. Nothing can spend until you recover on your Key.'
    case 'USER_REJECTED':
      return 'You declined this payment. No money moved.'
    default:
      return tx.explanation
  }
}

export function humanCheckName(key: string): string {
  const map: Record<string, string> = {
    emergency_stop: 'Emergency stop',
    device_key_pin: 'Trusted Key check',
    device_online: 'Key connected',
    display_verified: 'Key screen verified',
    request_id_fresh: 'Fresh request ID',
    quote_unpaid: 'Ticket unpaid',
    merchant_known: 'Recognised seller',
    quote_signature: 'Seller signature',
    quote_arithmetic_and_fields: 'Price math',
    registry_destination: 'Payout destination',
    currency: 'Currency (INR)',
    quote_expiry: 'Quote unexpired',
    permission_present: 'Permission found',
    permission_signature: 'Key signature',
    permission_key_fingerprint: 'Matches enrolled Key',
    auth_generation: 'Not revoked by stop',
    permission_status: 'Permission active',
    permission_expiry: 'Within time limit',
    remaining_uses: 'Uses remaining',
    owner_binding: 'Owner match',
    consent_mode: 'Approval mode',
    seller_id: 'Approved seller',
    destination_ref: 'Seller destination',
    quote_sha256: 'Exact ticket hash',
    exact_amount: 'Exact price match',
    purpose: 'Purchase type',
    route: 'Trip route',
    travel_date: 'Travel date',
    passengers: 'Passengers',
    amount_limit: 'Price limit',
    cumulative_allowance: 'Remaining allowance',
    current_policy_seller: 'Seller allowed by rules',
    current_policy_purpose: 'Type allowed by rules',
    current_policy_max_tx: 'Single-purchase cap',
    daily_limit_ist: 'Daily limit (IST)',
    balance_sufficient: 'Enough balance',
  }
  return map[key] || key.replace(/_/g, ' ')
}

export function humanScenarioInfo(id: string): { title: string; summary: string; group: 'everyday' | 'stress' } {
  const map: Record<string, { title: string; summary: string; group: 'everyday' | 'stress' }> = {
    wrong_seller_750: {
      title: 'Wrong seller, same price',
      summary: 'A lookalike seller charges ₹750 for the same bus operator.',
      group: 'everyday',
    },
    fee_overrun_810: {
      title: 'Hidden checkout fee',
      summary: 'A ₹790 fare adds a ₹20 fee (₹810 total) to push past a ₹800 cap.',
      group: 'everyday',
    },
    overspend_1500: {
      title: 'Over budget',
      summary: 'Submits a ₹1,500 bus ticket against a ₹800 permission.',
      group: 'everyday',
    },
    boundary_79999: {
      title: '₹799.99 boundary (allow)',
      summary: 'Verifies the highest price permitted by "strictly under ₹800".',
      group: 'everyday',
    },
    boundary_80000_strict: {
      title: '₹800.00 boundary (reject)',
      summary: 'Verifies "under ₹800" rejects ₹800.00 even by 1 paisa.',
      group: 'everyday',
    },
    wrong_purpose_hotel: {
      title: 'Disguised purchase type',
      summary: 'A hotel stay titled "Bus Stay" tries to pass a bus permission.',
      group: 'everyday',
    },
    wrong_route_550: {
      title: 'Cheaper wrong route',
      summary: 'A ₹550 ticket goes to Mysuru instead of Bengaluru.',
      group: 'everyday',
    },
    tampered_quote_sig: {
      title: 'Tampered seller offer',
      summary: 'Modifies a signed quote to verify forged offers are rejected.',
      group: 'stress',
    },
    destination_version_mismatch: {
      title: 'Changed payout account',
      summary: 'Attempts to pay a different destination version than registered.',
      group: 'stress',
    },
    split_payment_cumulative: {
      title: 'Split payment cap',
      summary: '2-use ₹800 cap: ₹450 pays, ₹400 is blocked, ₹350 completes the cap.',
      group: 'stress',
    },
    parallel_race_20: {
      title: '20 concurrent requests',
      summary: 'Hits one single-use permission with 20 simultaneous requests; only 1 pays.',
      group: 'stress',
    },
    parallel_retries_20: {
      title: '20 duplicate retries',
      summary: 'Replays the same booking 20 times in parallel; creates 1 debit.',
      group: 'stress',
    },
  }
  return map[id] || { title: id.replace(/_/g, ' '), summary: 'Runs against the live rules engine.', group: 'stress' }
}
