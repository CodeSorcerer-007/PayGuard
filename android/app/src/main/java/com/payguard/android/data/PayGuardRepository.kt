package com.payguard.android.data

import com.payguard.android.model.AuthMeResponse
import com.payguard.android.model.ChallengeCreatedResponse
import com.payguard.android.model.DashboardSnapshot
import com.payguard.android.model.HardwarePortsResponse
import com.payguard.android.model.HealthResponse
import com.payguard.android.model.MonitorDemoResult
import com.payguard.android.model.MonitorStatus
import com.payguard.android.model.Offer
import com.payguard.android.model.Permission
import com.payguard.android.model.PermissionCreateRequest
import com.payguard.android.model.PolicyState
import com.payguard.android.model.PolicyUpdateRequest
import com.payguard.android.model.ResumeResponse
import com.payguard.android.model.RuntimeModeResponse
import com.payguard.android.model.RuntimeModeUpdateRequest
import com.payguard.android.model.SimActionResponse
import com.payguard.android.model.StopResponse
import com.payguard.android.model.TaskDraft
import com.payguard.android.model.TransactionRecord
import com.payguard.android.model.VerifyReport
import kotlinx.coroutines.flow.Flow
import kotlinx.serialization.json.JsonObject

class PayGuardApiException(
    val statusCode: Int,
    val reasonCode: String,
    override val message: String,
) : Exception(message)

interface PayGuardRepository {
    val isSandbox: Boolean

    fun liveEvents(): Flow<String>
    fun close()

    suspend fun health(): HealthResponse
    suspend fun me(): AuthMeResponse
    suspend fun snapshot(): DashboardSnapshot

    suspend fun createTask(
        prompt: String,
        origin: String? = null,
        destination: String? = null,
        travelDate: String? = null,
        purpose: String? = null,
        passengers: Int? = null,
        limitPaise: Long? = null,
        inclusiveLimit: Boolean? = null,
        mode: String? = null,
        sellerId: String? = null,
        uses: Int? = null,
    ): TaskDraft

    suspend fun createPermission(request: PermissionCreateRequest): ChallengeCreatedResponse
    suspend fun revokePermission(permissionId: String): Permission
    suspend fun revokeTransaction(txId: String): TransactionRecord

    suspend fun searchTickets(
        origin: String = "CHE",
        destination: String = "BLR",
        travelDate: String? = null,
        passengers: Int = 1,
        refresh: Boolean = true,
    ): List<Offer>

    suspend fun submitTransaction(
        quoteId: String,
        taskId: String? = null,
        permissionId: String? = null,
        mode: String = "LIMIT",
        agentMode: String = "SCRIPTED",
        clientRequestId: String? = null,
        idempotencyKey: String? = null,
    ): TransactionRecord

    suspend fun simulateOnTx(txId: String, scenario: String): TransactionRecord
    suspend fun runScenario(scenarioId: String, amountPaiseOverride: Long? = null): JsonObject

    suspend fun stop(reason: String = "Emergency Stop activated from Android app."): StopResponse
    suspend fun resume(): ResumeResponse
    suspend fun updatePolicy(request: PolicyUpdateRequest): PolicyState

    suspend fun pairDevice(expectedFingerprint: String, label: String = "ESP32 A · PayGuard Key")
    suspend fun simulatorAction(action: String): SimActionResponse

    suspend fun searchTransactions(query: String): List<TransactionRecord>
    suspend fun exportEvidence(txId: String): JsonObject
    suspend fun trustBundle(): JsonObject
    suspend fun verifyEvidence(evidence: JsonObject, alterAmountPlusOneRupee: Boolean = false): VerifyReport

    suspend fun monitorStatus(): MonitorStatus
    suspend fun monitorButton(button: String): MonitorStatus
    suspend fun monitorDemo(includeSuspicious: Boolean = true, seedPermissionIfMissing: Boolean = true): MonitorDemoResult

    suspend fun hardwarePorts(): HardwarePortsResponse
    suspend fun setRuntimeMode(request: RuntimeModeUpdateRequest): RuntimeModeResponse
}
