package com.payguard.android

import com.payguard.android.crypto.Pg2Protocol
import com.payguard.android.data.LocalSandboxRepository
import com.payguard.android.model.PermissionCreateRequest
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AdvancedSecurityControlsTest {

    @Test
    fun timeLockEnforcesStrictFiveMinuteWindowAndBlocksExpiredPermissions() = runTest {
        var now = 1_760_000_000L
        val repo = LocalSandboxRepository(clockFn = { now })
        val tomorrow = Pg2Protocol.tomorrowIst().first

        // Requesting 900s must still be capped at strict 300s (5 minutes)
        repo.createPermission(
            PermissionCreateRequest(
                travelDate = tomorrow,
                amountPaise = 79_999L,
                uses = 1,
                ttlSeconds = 900,
            )
        )
        assertTrue(repo.simulatorAction("details").ok)
        assertTrue(repo.simulatorAction("details").ok)
        assertTrue(repo.simulatorAction("approve").ok)

        val tl = repo.timelockStatus()
        assertEquals(300, tl.strictMaxSeconds)
        assertEquals(1, tl.activeCount)
        assertEquals(300, tl.primaryActive!!.remainingSeconds)
        assertFalse(tl.aiCanModifyTimer)

        // Advance 299s -> still active
        now += 299L
        assertEquals(1, repo.timelockStatus().primaryActive!!.remainingSeconds)

        // Advance 1s -> expired & blocked
        now += 1L
        val after = repo.timelockStatus()
        assertEquals(0, after.activeCount)
        assertEquals("EXPIRED", after.recentExpired.first().status)

        val freshOffer = repo.searchTickets(refresh = true).first { it.sellerId == "redbus_demo" }
        val tx = repo.submitTransaction(freshOffer.quoteId, permissionId = after.recentExpired.first().permissionId)
        assertEquals("BLOCKED", tx.status)
        assertEquals("EXPIRED", tx.reasonCode)
        assertEquals(0L, tx.debitedPaise)
    }

    @Test
    fun coolingPeriodIndependentTimersCancelAndRequireFreshPermission() = runTest {
        var now = 1_760_000_000L
        val repo = LocalSandboxRepository(clockFn = { now })

        // Trigger high-risk ₹1,500 booking -> activates 15-min cooling with 5-min permission
        val hr = repo.simulateHighRiskCooling(150_000L)
        assertEquals("COOLING", hr.transaction.status)
        assertEquals("HIGH_RISK_COOLING", hr.transaction.reasonCode)
        val coolId = hr.transaction.coolingId!!

        // At +300s (5m): permission EXPIRED, cooling still ACTIVE (600s left)
        now += 300L
        val mid = repo.coolingList().coolingPeriods.first { it.coolingId == coolId }
        assertEquals("ACTIVE", mid.status)
        assertTrue(mid.permissionExpired)
        assertEquals(600, mid.remainingSeconds)

        // At +900s (15m): cooling COMPLETED (never auto-executed)
        now += 600L
        val done = repo.coolingList().coolingPeriods.first { it.coolingId == coolId }
        assertEquals("COMPLETED", done.status)
        assertTrue(done.permissionExpired)
        assertEquals(1_000_000L, repo.snapshot().policy.balancePaise)

        // Trying to approve with expired 5-min permission stays BLOCKED
        val blocked = repo.approveCooling(coolId, hr.permission.permissionId)
        assertEquals("BLOCKED", blocked.transaction.status)
        assertEquals("EXPIRED", blocked.transaction.reasonCode)
        assertEquals("BLOCKED_EXPIRED", blocked.cooling.status)
        assertEquals(1_000_000L, repo.snapshot().policy.balancePaise)

        // Immediate cancel works during active cooling
        val hr2 = repo.simulateHighRiskCooling(150_000L)
        val cancelled = repo.cancelCooling(hr2.transaction.coolingId!!, "User rejected")
        assertEquals("CANCELLED", cancelled.status)
        assertEquals(1_000_000L, repo.snapshot().policy.balancePaise)
    }

    @Test
    fun recoveryHandlesAfterDebitBeforeDebitAndUncertainWithoutDuplicateDebit() = runTest {
        var now = 1_760_000_000L
        val repo = LocalSandboxRepository(clockFn = { now })

        val afterDebit = repo.simulateCrash(stage = "after_debit", autoRecover = true, amountPaise = 45_000L)
        assertEquals(1, afterDebit.recovery!!.restoredSuccessCount)
        assertEquals("DEBIT_CONFIRMED", afterDebit.recovery!!.logs.first().ledgerStatus)
        assertEquals("SUCCESS_RESTORED", afterDebit.recovery!!.logs.first().recoveredStatus)
        assertEquals(955_000L, afterDebit.invariant.endingBalancePaise)
        assertEquals(1, afterDebit.invariant.ledgerDebitCount)
        assertTrue(afterDebit.invariant.balanceInvariantOk)

        // Running recovery again must NOT debit a second time
        val rerun = repo.runRecovery()
        assertEquals(0, rerun.inspectedCount)
        assertEquals(955_000L, repo.snapshot().policy.balancePaise)
        assertEquals(1, repo.snapshot().invariant.ledgerDebitCount)

        val beforeDebit = repo.simulateCrash(stage = "before_debit", autoRecover = true, amountPaise = 30_000L)
        assertEquals(1, beforeDebit.recovery!!.pendingReconciliationCount)
        assertEquals("NO_DEBIT", beforeDebit.recovery!!.logs.first().ledgerStatus)
        assertEquals(955_000L, beforeDebit.invariant.endingBalancePaise)
        val resolved = repo.resolveReconciliation(beforeDebit.txId)
        assertEquals("CANCELLED", resolved.status)

        val uncertain = repo.simulateCrash(stage = "uncertain", autoRecover = true, amountPaise = 25_000L)
        assertEquals(1, uncertain.recovery!!.uncertainCount)
        assertEquals("UNCERTAIN_DO_NOT_RETRY", uncertain.recovery!!.logs.first().recoveredStatus)
        assertEquals(955_000L, uncertain.invariant.endingBalancePaise)
    }
}
