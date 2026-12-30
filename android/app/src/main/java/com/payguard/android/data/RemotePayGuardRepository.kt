package com.payguard.android.data

import com.payguard.android.crypto.Ed25519Crypto
import com.payguard.android.model.AgentOfferReview
import com.payguard.android.model.AgentReviewRequest
import com.payguard.android.model.AuthMeResponse
import com.payguard.android.model.CapIncreaseChallenge
import com.payguard.android.model.CapIncreaseRequest
import com.payguard.android.model.ChallengeCreatedResponse
import com.payguard.android.model.CoolingApproveResponse
import com.payguard.android.model.CoolingListResponse
import com.payguard.android.model.CoolingPeriod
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
import com.payguard.android.model.RecoveryRunResponse
import com.payguard.android.model.RecoveryStatus
import com.payguard.android.model.ResumeResponse
import com.payguard.android.model.RiskRules
import com.payguard.android.model.RiskRulesUpdateRequest
import com.payguard.android.model.RuntimeModeResponse
import com.payguard.android.model.RuntimeModeUpdateRequest
import com.payguard.android.model.SimActionResponse
import com.payguard.android.model.SimulateCrashResponse
import com.payguard.android.model.SimulateHighRiskResponse
import com.payguard.android.model.StopResponse
import com.payguard.android.model.TaskDraft
import com.payguard.android.model.TimeLockStatus
import com.payguard.android.model.TransactionRecord
import com.payguard.android.model.VerifyReport
import java.io.IOException
import java.net.URLEncoder
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener

/**
 * Live client connecting to PayGuard's FastAPI backend over HTTP(S) + WebSocket.
 * Authenticates with Authorization: Bearer <token> (no cookie/CSRF exposure, no query-param tokens).
 */
class RemotePayGuardRepository(
    rawBaseUrl: String,
    private val bearerToken: String,
    private val httpClient: OkHttpClient = defaultClient(),
) : PayGuardRepository {

    override val isSandbox: Boolean = false

    val baseUrl: String = rawBaseUrl.trim().trimEnd('/')

    private val json = Json {
        ignoreUnknownKeys = true
        encodeDefaults = true
        explicitNulls = false
    }

    private val jsonMediaType = "application/json; charset=utf-8".toMediaType()
    @Volatile
    private var activeSocket: WebSocket? = null

    override fun liveEvents(): Flow<String> = callbackFlow {
        if (bearerToken.isBlank()) {
            close()
            return@callbackFlow
        }
        val wsUrl = when {
            baseUrl.startsWith("https://") -> "wss://" + baseUrl.removePrefix("https://") + "/ws/dashboard"
            baseUrl.startsWith("http://") -> "ws://" + baseUrl.removePrefix("http://") + "/ws/dashboard"
            else -> "ws://$baseUrl/ws/dashboard"
        }
        val request = Request.Builder()
            .url(wsUrl)
            .header("Authorization", "Bearer $bearerToken")
            .build()

        val ws = httpClient.newWebSocket(
            request,
            object : WebSocketListener() {
                override fun onMessage(webSocket: WebSocket, text: String) {
                    trySend(text)
                }

                override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                    channel.close()
                }

                override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                    channel.close()
                }
            }
        )
        activeSocket = ws
        awaitClose {
            ws.close(1000, "closed")
            if (activeSocket === ws) activeSocket = null
        }
    }

    override fun close() {
        activeSocket?.close(1000, "repository_closed")
        activeSocket = null
    }

    private suspend inline fun <reified T> requestJson(
        method: String,
        path: String,
        bodyJson: String? = null,
        extraHeaders: Map<String, String> = emptyMap(),
        authenticated: Boolean = true,
    ): T = withContext(Dispatchers.IO) {
        val builder = Request.Builder().url("$baseUrl$path")
        if (authenticated && bearerToken.isNotBlank()) {
            builder.header("Authorization", "Bearer $bearerToken")
        }
        extraHeaders.forEach { (k, v) -> builder.header(k, v) }

        val body = bodyJson?.toRequestBody(jsonMediaType)
        when (method) {
            "GET" -> builder.get()
            "POST" -> builder.post(body ?: "".toRequestBody(jsonMediaType))
            "PATCH" -> builder.patch(body ?: "{}".toRequestBody(jsonMediaType))
            else -> builder.method(method, body)
        }

        val respText: String
        val statusCode: Int
        try {
            httpClient.newCall(builder.build()).execute().use { resp ->
                statusCode = resp.code
                respText = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) {
                    val (code, detail) = parseError(statusCode, respText)
                    throw PayGuardApiException(statusCode, code, detail)
                }
            }
        } catch (e: PayGuardApiException) {
            throw e
        } catch (e: IOException) {
            throw PayGuardApiException(0, "NETWORK_ERROR", e.message ?: "Could not reach PayGuard host at $baseUrl")
        }
        json.decodeFromString<T>(respText)
    }

    private fun parseError(status: Int, body: String): Pair<String, String> {
        return try {
            val obj = json.parseToJsonElement(body).jsonObject
            val rc = obj["reason_code"]?.jsonPrimitive?.content ?: "HTTP_$status"
            val detail = obj["detail"]?.jsonPrimitive?.content ?: "Request failed ($status)"
            rc to detail
        } catch (_: Exception) {
            "HTTP_$status" to (body.ifBlank { "Request failed ($status)" })
        }
    }

    override suspend fun health(): HealthResponse =
        requestJson("GET", "/api/health", authenticated = false)

    override suspend fun me(): AuthMeResponse =
        requestJson("GET", "/api/auth/me")

    override suspend fun snapshot(): DashboardSnapshot =
        requestJson("GET", "/api/dashboard/snapshot")

    override suspend fun createTask(
        prompt: String,
        origin: String?,
        destination: String?,
        travelDate: String?,
        purpose: String?,
        passengers: Int?,
        limitPaise: Long?,
        inclusiveLimit: Boolean?,
        mode: String?,
        sellerId: String?,
        uses: Int?,
    ): TaskDraft {
        val payload = buildJsonObject {
            put("prompt", prompt)
            origin?.let { put("origin", it) }
            destination?.let { put("destination", it) }
            travelDate?.let { put("travel_date", it) }
            purpose?.let { put("purpose", it) }
            passengers?.let { put("passengers", it) }
            limitPaise?.let { put("limit_paise", it) }
            inclusiveLimit?.let { put("inclusive_limit", it) }
            mode?.let { put("mode", it) }
            sellerId?.let { put("seller_id", it) }
            uses?.let { put("uses", it) }
        }
        return requestJson("POST", "/api/tasks", payload.toString())
    }

    override suspend fun createPermission(request: PermissionCreateRequest): ChallengeCreatedResponse =
        requestJson("POST", "/api/permissions", json.encodeToString(request))

    override suspend fun revokePermission(permissionId: String): Permission =
        requestJson("POST", "/api/permissions/${enc(permissionId)}/revoke", "{}")

    override suspend fun revokeTransaction(txId: String): TransactionRecord =
        requestJson("POST", "/api/transactions/${enc(txId)}/revoke", "{}")

    override suspend fun searchTickets(
        origin: String,
        destination: String,
        travelDate: String?,
        passengers: Int,
        refresh: Boolean,
    ): List<Offer> {
        val payload = buildJsonObject {
            put("origin", origin)
            put("destination", destination)
            travelDate?.let { put("travel_date", it) }
            put("passengers", passengers)
            put("refresh", refresh)
        }
        val resp = requestJson<TicketsSearchResponse>("POST", "/api/tickets/search", payload.toString())
        return resp.offers
    }

    override suspend fun submitTransaction(
        quoteId: String,
        taskId: String?,
        permissionId: String?,
        mode: String,
        agentMode: String,
        clientRequestId: String?,
        idempotencyKey: String?,
    ): TransactionRecord {
        val idem = idempotencyKey ?: "pgand_${Ed25519Crypto.randomIdHex().take(16)}"
        val payload = buildJsonObject {
            put("quote_id", quoteId)
            taskId?.let { put("task_id", it) }
            permissionId?.let { put("permission_id", it) }
            put("mode", mode)
            put("agent_mode", agentMode)
            clientRequestId?.let { put("client_request_id", it) }
        }
        return requestJson(
            "POST",
            "/api/transactions",
            payload.toString(),
            extraHeaders = mapOf("Idempotency-Key" to idem),
        )
    }

    override suspend fun simulateOnTx(txId: String, scenario: String): TransactionRecord {
        val payload = buildJsonObject { put("scenario", scenario) }
        return requestJson("POST", "/api/transactions/${enc(txId)}/simulate", payload.toString())
    }

    override suspend fun runScenario(scenarioId: String, amountPaiseOverride: Long?): JsonObject {
        val payload = buildJsonObject {
            put("scenario_id", scenarioId)
            amountPaiseOverride?.let { put("amount_paise_override", it) }
        }
        return requestJson("POST", "/api/scenarios/run", payload.toString())
    }

    override suspend fun stop(reason: String): StopResponse {
        val payload = buildJsonObject { put("reason", reason) }
        return requestJson("POST", "/api/stop", payload.toString())
    }

    override suspend fun resume(): ResumeResponse =
        requestJson("POST", "/api/resume", "{}")

    override suspend fun updatePolicy(request: PolicyUpdateRequest): PolicyState =
        requestJson("PATCH", "/api/policy", json.encodeToString(request))

    override suspend fun pairDevice(expectedFingerprint: String, label: String) {
        val payload = buildJsonObject {
            put("expected_fingerprint", expectedFingerprint)
            put("label", label)
        }
        requestJson<JsonObject>("POST", "/api/device/pair", payload.toString())
    }

    override suspend fun simulatorAction(action: String): SimActionResponse {
        val payload = buildJsonObject { put("action", action) }
        return requestJson("POST", "/api/simulator/action", payload.toString())
    }

    override suspend fun searchTransactions(query: String): List<TransactionRecord> {
        val qs = if (query.isBlank()) "" else "?q=${enc(query)}"
        return requestJson<TransactionsListResponse>("GET", "/api/transactions$qs").transactions
    }

    override suspend fun exportEvidence(txId: String): JsonObject =
        requestJson("GET", "/api/transactions/${enc(txId)}/evidence")

    override suspend fun trustBundle(): JsonObject =
        requestJson("GET", "/api/trust-bundle")

    override suspend fun verifyEvidence(evidence: JsonObject, alterAmountPlusOneRupee: Boolean): VerifyReport {
        val payload = buildJsonObject {
            put("evidence", evidence)
            put("alter_amount_plus_one_rupee", alterAmountPlusOneRupee)
        }
        return requestJson("POST", "/api/verify", payload.toString())
    }

    override suspend fun monitorStatus(): MonitorStatus =
        requestJson("GET", "/api/monitor/status")

    override suspend fun monitorButton(button: String): MonitorStatus {
        val payload = buildJsonObject { put("button", button) }
        val resp = requestJson<MonitorButtonResp>("POST", "/api/monitor/button", payload.toString())
        return resp.state ?: monitorStatus()
    }

    override suspend fun monitorDemo(includeSuspicious: Boolean, seedPermissionIfMissing: Boolean): MonitorDemoResult {
        val payload = buildJsonObject {
            put("include_suspicious", includeSuspicious)
            put("seed_permission_if_missing", seedPermissionIfMissing)
        }
        return requestJson("POST", "/api/monitor/demo", payload.toString())
    }

    override suspend fun hardwarePorts(): HardwarePortsResponse =
        requestJson("GET", "/api/hardware/ports")

    override suspend fun setRuntimeMode(request: RuntimeModeUpdateRequest): RuntimeModeResponse =
        requestJson("POST", "/api/runtime/mode", json.encodeToString(request))

    override suspend fun timelockStatus(): TimeLockStatus =
        requestJson("GET", "/api/timelock/status")

    override suspend fun riskRules(): RiskRules =
        requestJson("GET", "/api/risk-rules")

    override suspend fun updateRiskRules(request: RiskRulesUpdateRequest): RiskRules =
        requestJson("PATCH", "/api/risk-rules", json.encodeToString(request))

    override suspend fun coolingList(): CoolingListResponse =
        requestJson("GET", "/api/cooling")

    override suspend fun cancelCooling(coolingId: String, reason: String): CoolingPeriod {
        val payload = buildJsonObject { put("reason", reason) }
        return requestJson("POST", "/api/cooling/${enc(coolingId)}/cancel", payload.toString())
    }

    override suspend fun approveCooling(coolingId: String, permissionId: String?): CoolingApproveResponse {
        val payload = buildJsonObject { permissionId?.let { put("permission_id", it) } }
        return requestJson("POST", "/api/cooling/${enc(coolingId)}/approve", payload.toString())
    }

    override suspend fun simulateHighRiskCooling(amountPaise: Long): SimulateHighRiskResponse {
        val payload = buildJsonObject { put("amount_paise", amountPaise) }
        return requestJson("POST", "/api/cooling/simulate-high-risk", payload.toString())
    }

    override suspend fun recoveryStatus(): RecoveryStatus =
        requestJson("GET", "/api/recovery/status")

    override suspend fun runRecovery(): RecoveryRunResponse =
        requestJson("POST", "/api/recovery/run", "{}")

    override suspend fun resolveReconciliation(txId: String, note: String): TransactionRecord {
        val payload = buildJsonObject { put("note", note) }
        return requestJson("POST", "/api/recovery/${enc(txId)}/resolve", payload.toString())
    }

    override suspend fun simulateCrash(stage: String, autoRecover: Boolean, amountPaise: Long): SimulateCrashResponse {
        val payload = buildJsonObject {
            put("stage", stage)
            put("auto_recover", autoRecover)
            put("amount_paise", amountPaise)
        }
        return requestJson("POST", "/api/recovery/simulate-crash", payload.toString())
    }

    override suspend fun reviewAgentOffers(request: AgentReviewRequest): AgentOfferReview =
        requestJson("POST", "/api/agent/review", json.encodeToString(request))

    override suspend fun requestCapIncrease(request: CapIncreaseRequest): CapIncreaseChallenge =
        requestJson("POST", "/api/agent/request-cap-increase", json.encodeToString(request))

    private fun enc(raw: String): String = URLEncoder.encode(raw, Charsets.UTF_8.name())

    @Serializable
    private data class TicketsSearchResponse(val offers: List<Offer> = emptyList())

    @Serializable
    private data class TransactionsListResponse(val transactions: List<TransactionRecord> = emptyList())

    @Serializable
    private data class MonitorButtonResp(val ok: Boolean = true, val state: MonitorStatus? = null)

    companion object {
        fun defaultClient(): OkHttpClient = OkHttpClient.Builder()
            .connectTimeout(8, TimeUnit.SECONDS)
            .readTimeout(20, TimeUnit.SECONDS)
            .writeTimeout(15, TimeUnit.SECONDS)
            .pingInterval(20, TimeUnit.SECONDS)
            .build()
    }
}
