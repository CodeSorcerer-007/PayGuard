import { describe, expect, it } from 'vitest'
import { formatInr } from './format'
import {
  humanCheckName,
  humanCity,
  humanReasonBody,
  humanReasonHeadline,
  humanScenarioInfo,
  humanSeller,
} from './humanize'
import type { TransactionRecord } from './types'

const baseTx: TransactionRecord = {
  tx_id: 'tx_1',
  caller_id: 'agent',
  client_request_id: 'req_1',
  idempotency_key: 'idem_1',
  task_id: null,
  permission_id: null,
  challenge_id: null,
  quote_id: null,
  mode: 'LIMIT',
  agent_mode: 'COMPROMISED_SIM',
  status: 'BLOCKED',
  reason_code: 'SELLER_NOT_ALLOWED',
  explanation: 'Seller mismatch.',
  first_mismatch_field: 'seller_id',
  requested_seller_id: 'other_demo',
  requested_amount_paise: 75000,
  debited_paise: 0,
  balance_before_paise: 1000000,
  balance_after_paise: 1000000,
  ledger_ref: null,
  decision_trace: [],
  evaluated: {},
  skipped_checks: [],
  policy_snapshot: {},
  untrusted_excerpt: null,
  receipt_id: null,
  event_seq: null,
  issued_at: 1,
  decided_at: 1,
}

describe('formatInr', () => {
  it('formats paise with Indian grouping and rupee glyph', () => {
    expect(formatInr(79999)).toBe('₹799.99')
    expect(formatInr(1000000)).toBe('₹10,000.00')
    expect(formatInr(1000000, true)).toBe('₹10,000')
    expect(formatInr(925000, true)).toBe('₹9,250')
    expect(formatInr(123456789)).toBe('₹12,34,567.89')
  })
})

describe('humanize', () => {
  it('translates internal IDs and reason codes into plain English', () => {
    expect(humanSeller('redbus_demo')).toBe('RedBus')
    expect(humanSeller('other_demo')).toBe('Other Seller')
    expect(humanCity('CHE')).toBe('Chennai')
    expect(humanCity('BLR')).toBe('Bengaluru')
    expect(humanReasonHeadline(baseTx)).toBe('Blocked: unapproved seller')
    expect(humanReasonBody(baseTx)).toContain('Other Seller')
    expect(humanReasonHeadline({ ...baseTx, status: 'PAID', reason_code: 'PAID', debited_paise: 75000 })).toBe(
      'Booked safely with your permission',
    )
    expect(humanCheckName('seller_id')).toBe('Approved seller')
    expect(humanScenarioInfo('parallel_race_20').group).toBe('stress')
    expect(humanScenarioInfo('wrong_seller_750').group).toBe('everyday')
  })
})
