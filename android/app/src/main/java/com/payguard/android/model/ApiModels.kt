package com.payguard.android.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject

@Serializable
data class Merchant(
    @SerialName("seller_id") val sellerId: String,
    @SerialName("display_name") val displayName: String,
    @SerialName("operator_name") val operatorName: String,
    @SerialName("destination_ref") val destinationRef: String,
    @SerialName("destination_version") val destinationVersion: Int,
    @SerialName("default_allowed") val defaultAllowed: Boolean,
)

@Serializable
data class Offer(
    @SerialName("quote_id") val quoteId: String,
    @SerialName("seller_id") val sellerId: String,
    @SerialName("destination_ref") val destinationRef: String,
    @SerialName("destination_version") val destinationVersion: Int = 1,
    @SerialName("operator_name") val operatorName: String = "ABC Travels",
    @SerialName("product_type") val productType: String = "BUS",
    val title: String,
    val origin: String,
    val destination: String,
    @SerialName("travel_date") val travelDate: String,
    val passengers: Int = 1,
    @SerialName("base_fare_paise") val baseFarePaise: Long,
    @SerialName("fees_paise") val feesPaise: Long = 0L,
    @SerialName("total_paise") val totalPaise: Long,
    val currency: String = "INR",
    @SerialName("issued_at") val issuedAt: Long,
    @SerialName("expires_at") val expiresAt: Long,
    @SerialName("quote_sha256") val quoteSha256: String,
    @SerialName("signature_hex") val signatureHex: String,
    @SerialName("seller_note_excerpt") val sellerNoteExcerpt: String? = null,
    @SerialName("scenario_tag") val scenarioTag: String? = null,
    @SerialName("is_paid") val isPaid: Boolean = false,
)

@Serializable
data class TaskDraft(
    @SerialName("task_id") val taskId: String,
    @SerialName("raw_prompt") val rawPrompt: String,
    val origin: String,
    val destination: String,
    @SerialName("travel_date") val travelDate: String,
    val purpose: String,
    val passengers: Int,
    val currency: String = "INR",
    @SerialName("limit_paise") val limitPaise: Long,
    @SerialName("inclusive_limit") val inclusiveLimit: Boolean,
    val mode: String, // LIMIT | EXACT
    @SerialName("seller_id") val sellerId: String,
    @SerialName("destination_ref") val destinationRef: String,
    val uses: Int,
    @SerialName("ttl_seconds") val ttlSeconds: Int = 300,
    @SerialName("review_seconds") val reviewSeconds: Int = 60,
    @SerialName("ambiguity_note") val ambiguityNote: String? = null,
    val status: String = "DRAFT",
)

@Serializable
data class Permission(
    @SerialName("permission_id") val permissionId: String,
    @SerialName("task_id") val taskId: String? = null,
    @SerialName("challenge_id") val challengeId: String,
    val mode: String, // LIMIT | EXACT
    val generation: Long,
    @SerialName("key_fingerprint") val keyFingerprint: String,
    val purpose: String,
    @SerialName("seller_id") val sellerId: String,
    @SerialName("destination_ref") val destinationRef: String,
    val origin: String,
    val destination: String,
    @SerialName("travel_date") val travelDate: String,
    val passengers: Int,
    val currency: String = "INR",
    @SerialName("signed_amount_paise") val signedAmountPaise: Long,
    @SerialName("inclusive_limit") val inclusiveLimit: Boolean,
    @SerialName("signed_uses") val signedUses: Int,
    @SerialName("spent_paise") val spentPaise: Long = 0L,
    @SerialName("used_count") val usedCount: Int = 0,
    @SerialName("remaining_paise") val remainingPaise: Long,
    @SerialName("remaining_uses") val remainingUses: Int,
    @SerialName("quote_sha256") val quoteSha256: String = "-",
    @SerialName("payload_ascii") val payloadAscii: String,
    @SerialName("signature_hex") val signatureHex: String,
    @SerialName("policy_version") val policyVersion: Int = 1,
    val status: String, // ACTIVE | EXHAUSTED | EXPIRED | REVOKED
    @SerialName("issued_at") val issuedAt: Long,
    @SerialName("signed_at") val signedAt: Long? = null,
    @SerialName("time_lock_seconds") val timeLockSeconds: Int = 300,
    @SerialName("remaining_seconds") val remainingSeconds: Int = 0,
    @SerialName("expired_at") val expiredAt: Long? = null,
    @SerialName("expires_at") val expiresAt: Long,
    @SerialName("revoked_at") val revokedAt: Long? = null,
    @SerialName("revoke_reason") val revokeReason: String? = null,
)

@Serializable
data class DecisionStep(
    val check: String,
    val status: String, // PASS | FAIL | SKIP
    val expected: JsonElement? = null,
    val actual: JsonElement? = null,
    @SerialName("reason_code") val reasonCode: String,
)

@Serializable
data class TransactionRecord(
    @SerialName("tx_id") val txId: String,
    @SerialName("caller_id") val callerId: String = "agent01",
    @SerialName("client_request_id") val clientRequestId: String = "",
    @SerialName("idempotency_key") val idempotencyKey: String = "",
    @SerialName("task_id") val taskId: String? = null,
    @SerialName("permission_id") val permissionId: String? = null,
    @SerialName("challenge_id") val challengeId: String? = null,
    @SerialName("quote_id") val quoteId: String? = null,
    val mode: String = "LIMIT",
    @SerialName("agent_mode") val agentMode: String = "SCRIPTED",
    val status: String, // REQUESTED | AWAITING_APPROVAL | PAID | BLOCKED | REJECTED | EXPIRED | CANCELLED | UNRESOLVED
    @SerialName("reason_code") val reasonCode: String,
    val explanation: String,
    @SerialName("first_mismatch_field") val firstMismatchField: String? = null,
    @SerialName("requested_seller_id") val requestedSellerId: String? = null,
    @SerialName("requested_amount_paise") val requestedAmountPaise: Long? = null,
    @SerialName("debited_paise") val debitedPaise: Long = 0L,
    @SerialName("balance_before_paise") val balanceBeforePaise: Long? = null,
    @SerialName("balance_after_paise") val balanceAfterPaise: Long? = null,
    @SerialName("ledger_ref") val ledgerRef: String? = null,
    @SerialName("decision_trace") val decisionTrace: List<DecisionStep> = emptyList(),
    val evaluated: JsonObject = JsonObject(emptyMap()),
    @SerialName("skipped_checks") val skippedChecks: List<String> = emptyList(),
    @SerialName("policy_snapshot") val policySnapshot: JsonObject = JsonObject(emptyMap()),
    @SerialName("untrusted_excerpt") val untrustedExcerpt: String? = null,
    @SerialName("receipt_id") val receiptId: String? = null,
    @SerialName("event_seq") val eventSeq: Long? = null,
    @SerialName("issued_at") val issuedAt: Long = 0L,
    @SerialName("decided_at") val decidedAt: Long? = null,
    @SerialName("processing_started_at") val processingStartedAt: Long? = null,
    @SerialName("ledger_check_status") val ledgerCheckStatus: String? = null,
    @SerialName("recovery_status") val recoveryStatus: String? = null,
    @SerialName("recovered_at") val recoveredAt: Long? = null,
    @SerialName("cooling_id") val coolingId: String? = null,
    @SerialName("risk_score") val riskScore: Int? = null,
    @SerialName("risk_reason") val riskReason: String? = null,
    @SerialName("cooling_period") val coolingPeriod: CoolingPeriod? = null,
    @SerialName("idempotent_replay") val idempotentReplay: Boolean? = null,
)

@Serializable
data class SecurityEvent(
    val seq: Long,
    @SerialName("event_id") val eventId: String,
    @SerialName("event_type") val eventType: String,
    val actor: String,
    @SerialName("entity_type") val entityType: String? = null,
    @SerialName("entity_id") val entityId: String? = null,
    val outcome: String,
    @SerialName("reason_code") val reasonCode: String,
    @SerialName("prev_hash") val prevHash: String,
    @SerialName("event_hash") val eventHash: String,
    val body: JsonObject = JsonObject(emptyMap()),
    @SerialName("created_at") val createdAt: Long,
)

@Serializable
data class PendingOled(
    @SerialName("challenge_id") val challengeId: String,
    @SerialName("target_id") val targetId: String,
    val mode: String, // LIMIT | EXACT
    @SerialName("inclusive_limit") val inclusiveLimit: Boolean = false,
    val pages: List<List<String>>,
    @SerialName("pages_viewed") val pagesViewed: Int = 1,
    @SerialName("issued_at") val issuedAt: Long,
    @SerialName("review_by") val reviewBy: Long,
    @SerialName("expires_at") val expiresAt: Long,
    @SerialName("digest_hex") val digestHex: String = "",
)

@Serializable
data class ObservedEvent(
    val ts: Long,
    val direction: String,
    val frame: String,
)

@Serializable
data class PhysicalInput(
    val ts: Long,
    val button: String,
    val note: String,
)

@Serializable
data class DeviceStatus(
    val mode: String, // serial | simulator
    val role: String,
    val online: Boolean,
    val port: String? = null,
    @SerialName("firmware_version") val firmwareVersion: String = "0.1.0-sim",
    @SerialName("display_profile") val displayProfile: String = "SSD1306_128x64",
    @SerialName("display_state") val displayState: String = "ok",
    @SerialName("display_verified") val displayVerified: Boolean = true,
    val stopped: Boolean = false,
    @SerialName("key_mismatch") val keyMismatch: Boolean = false,
    @SerialName("observed_fingerprint") val observedFingerprint: String? = null,
    @SerialName("enrolled_fingerprint") val enrolledFingerprint: String? = null,
    @SerialName("last_ack_frame") val lastAckFrame: String? = null,
    @SerialName("boot_id") val bootId: String? = null,
    val state: String = "ready",
    @SerialName("last_error") val lastError: String? = null,
    val pending: PendingOled? = null,
    @SerialName("observed_events") val observedEvents: List<ObservedEvent> = emptyList(),
    @SerialName("physical_inputs") val physicalInputs: List<PhysicalInput> = emptyList(),
)

@Serializable
data class PolicyState(
    @SerialName("owner_id") val ownerId: String = "owner01",
    @SerialName("balance_paise") val balancePaise: Long,
    @SerialName("starting_balance_paise") val startingBalancePaise: Long = 1_000_000L,
    @SerialName("daily_limit_paise") val dailyLimitPaise: Long = 200_000L,
    @SerialName("max_tx_paise") val maxTxPaise: Long = 200_000L,
    @SerialName("allowed_purposes") val allowedPurposes: List<String> = listOf("BUS"),
    @SerialName("allowed_sellers") val allowedSellers: List<String> = listOf("redbus_demo"),
    @SerialName("policy_version") val policyVersion: Int = 1,
    @SerialName("auth_generation") val authGeneration: Long = 1L,
    @SerialName("spent_today_ist_paise") val spentTodayIstPaise: Long = 0L,
    val stopped: Boolean = false,
    @SerialName("stop_event_id") val stopEventId: String? = null,
    @SerialName("stop_source") val stopSource: String? = null,
    @SerialName("stop_reason") val stopReason: String? = null,
    @SerialName("stopped_at") val stoppedAt: Long? = null,
    @SerialName("recovery_pending") val recoveryPending: Boolean = false,
)

@Serializable
data class ScenarioItem(
    val id: String,
    val title: String,
    val description: String,
)

@Serializable
data class RuntimeStatus(
    val profile: String = "software", // software | hybrid | hardware
    @SerialName("signer_mode") val signerMode: String = "simulator",
    @SerialName("serial_port") val serialPort: String? = null,
    @SerialName("serial_baud") val serialBaud: Int = 115200,
    @SerialName("monitor_mode") val monitorMode: String = "software",
    @SerialName("monitor_port") val monitorPort: String? = null,
    @SerialName("monitor_baud") val monitorBaud: Int = 115200,
    @SerialName("monitor_connected") val monitorConnected: Boolean = false,
    @SerialName("signer_online") val signerOnline: Boolean = true,
    @SerialName("no_silent_fallback") val noSilentFallback: Boolean = true,
    @SerialName("demo_mode") val demoMode: Boolean = true,
    @SerialName("simulator_key_enrolled") val simulatorKeyEnrolled: Boolean = true,
    @SerialName("simulator_fingerprint") val simulatorFingerprint: String? = null,
    @SerialName("hardware_key_enrolled") val hardwareKeyEnrolled: Boolean = false,
    @SerialName("hardware_fingerprint") val hardwareFingerprint: String? = null,
    @SerialName("active_role") val activeRole: String? = null,
    @SerialName("active_enrolled_fingerprint") val activeEnrolledFingerprint: String? = null,
)

@Serializable
data class SerialPortInfo(
    val device: String,
    val description: String = "",
    val manufacturer: String? = null,
    val product: String? = null,
    val vid: String? = null,
    val pid: String? = null,
    val hwid: String? = null,
    @SerialName("in_use_by") val inUseBy: String? = null,
)

@Serializable
data class BalanceInvariant(
    @SerialName("starting_balance_paise") val startingBalancePaise: Long,
    @SerialName("ending_balance_paise") val endingBalancePaise: Long,
    @SerialName("ledger_debit_sum_paise") val ledgerDebitSumPaise: Long,
    @SerialName("ledger_debit_count") val ledgerDebitCount: Int,
    @SerialName("permission_spent_sum_paise") val permissionSpentSumPaise: Long = 0L,
    @SerialName("permission_used_count_sum") val permissionUsedCountSum: Int = 0,
    @SerialName("balance_invariant_ok") val balanceInvariantOk: Boolean,
    @SerialName("permission_sync_ok") val permissionSyncOk: Boolean = true,
)

@Serializable
data class DashboardSnapshot(
    @SerialName("server_time") val serverTime: Long,
    val environment: String = "demo",
    @SerialName("demo_mode") val demoMode: Boolean = true,
    @SerialName("signer_mode") val signerMode: String = "simulator",
    val runtime: RuntimeStatus? = null,
    @SerialName("ollama_configured") val ollamaConfigured: Boolean = false,
    val policy: PolicyState,
    val device: DeviceStatus,
    val permissions: List<Permission> = emptyList(),
    val transactions: List<TransactionRecord> = emptyList(),
    val offers: List<Offer> = emptyList(),
    val events: List<SecurityEvent> = emptyList(),
    @SerialName("last_event_seq") val lastEventSeq: Long = 0L,
    val scenarios: List<ScenarioItem> = emptyList(),
    val invariant: BalanceInvariant,
    val timelock: TimeLockStatus? = null,
    @SerialName("risk_rules") val riskRules: RiskRules? = null,
    @SerialName("cooling_periods") val coolingPeriods: List<CoolingPeriod> = emptyList(),
    val recovery: RecoveryStatus? = null,
    @SerialName("oled_status") val oledStatus: OledDisplayState? = null,
    val merchants: List<Merchant> = emptyList(),
)

@Serializable
data class VerifyFailure(
    val check: String,
    val status: String,
    val detail: String,
    val expected: String? = null,
    val actual: String? = null,
)

@Serializable
data class VerifyCheck(
    val check: String,
    val status: String,
    val detail: String,
    val expected: String? = null,
    val actual: String? = null,
    val category: String = "crypto",
)

@Serializable
data class VerifyReport(
    val valid: Boolean,
    @SerialName("record_kind") val recordKind: String,
    @SerialName("tx_id") val txId: String? = null,
    val status: String,
    @SerialName("reason_code") val reasonCode: String? = null,
    @SerialName("debited_paise") val debitedPaise: Long = 0L,
    @SerialName("first_failure") val firstFailure: VerifyFailure? = null,
    @SerialName("failure_count") val failureCount: Int = 0,
    @SerialName("signed_facts") val signedFacts: List<String> = emptyList(),
    @SerialName("server_accounted_facts") val serverAccountedFacts: List<String> = emptyList(),
    @SerialName("unverifiable_or_disclosed") val unverifiableOrDisclosed: List<String> = emptyList(),
    val checks: List<VerifyCheck> = emptyList(),
)

@Serializable
data class MonitorAlert(
    @SerialName("tx_id") val txId: String,
    @SerialName("agent_id") val agentId: String,
    @SerialName("agent_mode") val agentMode: String? = null,
    @SerialName("seller_id") val sellerId: String,
    @SerialName("amount_paise") val amountPaise: Long,
    @SerialName("amount_inr") val amountInr: String,
    val status: String,
    val category: String, // APPROVED | SUSPICIOUS | REJECTED | ACTIVE
    @SerialName("reason_code") val reasonCode: String,
    val explanation: String,
    val timestamp: Long,
)

@Serializable
data class MonitorButtonAction(
    val button: String,
    val source: String,
    val result: String,
    val detail: String,
    val seq: Long? = null,
    val ts: Long,
)

@Serializable
data class MonitorStats(
    @SerialName("commands_accepted") val commandsAccepted: Int = 0,
    @SerialName("commands_deduped") val commandsDeduped: Int = 0,
    @SerialName("commands_rejected") val commandsRejected: Int = 0,
)

@Serializable
data class MonitorStatus(
    val connected: Boolean = false,
    val port: String? = null,
    @SerialName("firmware_version") val firmwareVersion: String? = null,
    @SerialName("boot_id") val bootId: String? = null,
    @SerialName("last_seen_ts") val lastSeenTs: Long? = null,
    @SerialName("last_error") val lastError: String? = null,
    @SerialName("system_state") val systemState: String = "MONITORING",
    val stopped: Boolean = false,
    @SerialName("recovery_pending") val recoveryPending: Boolean = false,
    @SerialName("active_requests") val activeRequests: Int = 0,
    @SerialName("suspicious_count") val suspiciousCount: Int = 0,
    @SerialName("approved_count") val approvedCount: Int = 0,
    @SerialName("rejected_count") val rejectedCount: Int = 0,
    @SerialName("alert_index") val alertIndex: Int = 0,
    @SerialName("alert_total") val alertTotal: Int = 0,
    @SerialName("selected_alert") val selectedAlert: MonitorAlert? = null,
    val alerts: List<MonitorAlert> = emptyList(),
    @SerialName("latest_button_action") val latestButtonAction: MonitorButtonAction? = null,
    val stats: MonitorStats = MonitorStats(),
    @SerialName("oled_mode") val oledMode: String? = null,
    @SerialName("oled_line1") val oledLine1: String? = null,
    @SerialName("oled_line2") val oledLine2: String? = null,
    @SerialName("timelock_remaining_s") val timelockRemainingS: Int = 0,
    @SerialName("cooling_remaining_s") val coolingRemainingS: Int = 0,
    @SerialName("recovery_incomplete_count") val recoveryIncompleteCount: Int = 0,
    @SerialName("security_notice") val securityNotice: String =
        "Non-authorising companion: the ESP32 never approves payments and is not claimed to be tamper-proof. Backend stop stays enforced if USB disconnects.",
)

@Serializable
data class MonitorDemoResult(
    @SerialName("batch_id") val batchId: String,
    @SerialName("stopped_during_run") val stoppedDuringRun: Boolean,
    @SerialName("total_requests") val totalRequests: Int,
    @SerialName("approved_count") val approvedCount: Int,
    @SerialName("suspicious_count") val suspiciousCount: Int,
    @SerialName("rejected_count") val rejectedCount: Int,
    val results: List<MonitorAlert> = emptyList(),
    val monitor: MonitorStatus,
)

@Serializable
data class HealthResponse(
    val status: String,
    val version: String,
    @SerialName("signer_mode") val signerMode: String,
    val environment: String = "demo",
    @SerialName("demo_mode") val demoMode: Boolean = true,
    @SerialName("server_time") val serverTime: Long,
    @SerialName("ollama_configured") val ollamaConfigured: Boolean = false,
)

@Serializable
data class ChallengeCreatedResponse(
    @SerialName("challenge_id") val challengeId: String,
    val status: String,
    @SerialName("payload_ascii") val payloadAscii: String = "",
    @SerialName("target_id") val targetId: String = "",
)

@Serializable
data class StopResponse(
    val stopped: Boolean,
    @SerialName("stop_event_id") val stopEventId: String = "",
    @SerialName("auth_generation") val authGeneration: Long = 1L,
)

@Serializable
data class ResumeResponse(
    val status: String,
    @SerialName("auth_generation") val authGeneration: Long? = null,
    val nonce: String? = null,
)

@Serializable
data class SimActionResponse(
    val ok: Boolean,
    val detail: String? = null,
    val device: DeviceStatus,
)

@Serializable
data class HardwarePortsResponse(
    val ports: List<SerialPortInfo> = emptyList(),
    val runtime: RuntimeStatus,
)

@Serializable
data class RuntimeModeUpdateRequest(
    val profile: String? = null,
    @SerialName("signer_mode") val signerMode: String? = null,
    @SerialName("serial_port") val serialPort: String = "",
    @SerialName("serial_baud") val serialBaud: Int = 115200,
    @SerialName("monitor_mode") val monitorMode: String? = null,
    @SerialName("monitor_port") val monitorPort: String = "",
    @SerialName("monitor_baud") val monitorBaud: Int = 115200,
)

@Serializable
data class RuntimeModeResponse(
    val runtime: RuntimeStatus,
    val device: DeviceStatus,
    val monitor: MonitorStatus,
)

@Serializable
data class AuthMeResponse(
    val role: String,
    @SerialName("caller_id") val callerId: String,
    @SerialName("owner_id") val ownerId: String = "owner01",
)

@Serializable
data class PermissionCreateRequest(
    @SerialName("task_id") val taskId: String? = null,
    @SerialName("seller_id") val sellerId: String = "redbus_demo",
    val purpose: String = "BUS",
    val origin: String = "CHE",
    val destination: String = "BLR",
    @SerialName("travel_date") val travelDate: String,
    val passengers: Int = 1,
    @SerialName("amount_paise") val amountPaise: Long,
    @SerialName("inclusive_limit") val inclusiveLimit: Boolean = false,
    val uses: Int = 1,
    @SerialName("ttl_seconds") val ttlSeconds: Int = 300,
    @SerialName("review_seconds") val reviewSeconds: Int = 60,
)

@Serializable
data class PolicyUpdateRequest(
    @SerialName("daily_limit_paise") val dailyLimitPaise: Long? = null,
    @SerialName("max_tx_paise") val maxTxPaise: Long? = null,
    @SerialName("allowed_sellers") val allowedSellers: List<String>? = null,
    @SerialName("allowed_purposes") val allowedPurposes: List<String>? = null,
)

@Serializable
data class OledDisplayState(
    val mode: String,
    val line1: String,
    val line2: String,
    @SerialName("remaining_seconds") val remainingSeconds: Int? = null,
)

@Serializable
data class TimeLockStatus(
    @SerialName("server_time") val serverTime: Long,
    @SerialName("strict_max_seconds") val strictMaxSeconds: Int = 300,
    @SerialName("active_count") val activeCount: Int = 0,
    @SerialName("primary_active") val primaryActive: Permission? = null,
    @SerialName("active_permissions") val activePermissions: List<Permission> = emptyList(),
    @SerialName("recent_expired") val recentExpired: List<Permission> = emptyList(),
    @SerialName("ai_can_modify_timer") val aiCanModifyTimer: Boolean = false,
)

@Serializable
data class RiskRules(
    val enabled: Boolean = true,
    @SerialName("cooling_duration_seconds") val coolingDurationSeconds: Int = 900,
    @SerialName("high_amount_threshold_paise") val highAmountThresholdPaise: Long = 120_000L,
    @SerialName("trigger_on_new_seller") val triggerOnNewSeller: Boolean = false,
    @SerialName("trigger_on_daily_ratio_pct") val triggerOnDailyRatioPct: Int = 0,
    @SerialName("high_risk_sellers") val highRiskSellers: List<String> = emptyList(),
    @SerialName("high_risk_purposes") val highRiskPurposes: List<String> = emptyList(),
    @SerialName("trigger_on_untrusted_note") val triggerOnUntrustedNote: Boolean = false,
    @SerialName("updated_at") val updatedAt: Long = 0L,
)

@Serializable
data class RiskRulesUpdateRequest(
    val enabled: Boolean? = null,
    @SerialName("cooling_duration_seconds") val coolingDurationSeconds: Int? = null,
    @SerialName("high_amount_threshold_paise") val highAmountThresholdPaise: Long? = null,
    @SerialName("trigger_on_new_seller") val triggerOnNewSeller: Boolean? = null,
    @SerialName("trigger_on_daily_ratio_pct") val triggerOnDailyRatioPct: Int? = null,
    @SerialName("high_risk_sellers") val highRiskSellers: List<String>? = null,
    @SerialName("high_risk_purposes") val highRiskPurposes: List<String>? = null,
    @SerialName("trigger_on_untrusted_note") val triggerOnUntrustedNote: Boolean? = null,
)

@Serializable
data class CoolingPeriod(
    @SerialName("cooling_id") val coolingId: String,
    @SerialName("tx_id") val txId: String,
    @SerialName("agent_id") val agentId: String = "agent01",
    @SerialName("permission_id") val permissionId: String? = null,
    @SerialName("permission_status") val permissionStatus: String? = null,
    @SerialName("permission_expires_at") val permissionExpiresAt: Long? = null,
    @SerialName("permission_expired") val permissionExpired: Boolean = false,
    @SerialName("quote_id") val quoteId: String = "",
    @SerialName("seller_id") val sellerId: String = "redbus_demo",
    @SerialName("amount_paise") val amountPaise: Long = 0L,
    val mode: String = "LIMIT",
    @SerialName("reason_code") val reasonCode: String = "HIGH_RISK_COOLING",
    @SerialName("risk_reason") val riskReason: String = "",
    @SerialName("risk_score") val riskScore: Int = 0,
    @SerialName("triggered_rules") val triggeredRules: List<String> = emptyList(),
    val status: String = "ACTIVE", // ACTIVE | COMPLETED | CANCELLED | CONSUMED | BLOCKED_EXPIRED
    @SerialName("duration_seconds") val durationSeconds: Int = 900,
    @SerialName("started_at") val startedAt: Long = 0L,
    @SerialName("ends_at") val endsAt: Long = 0L,
    @SerialName("remaining_seconds") val remainingSeconds: Int = 0,
    @SerialName("completed_at") val completedAt: Long? = null,
    @SerialName("cancelled_at") val cancelledAt: Long? = null,
    @SerialName("cancel_reason") val cancelReason: String? = null,
    @SerialName("approved_at") val approvedAt: Long? = null,
    @SerialName("approved_permission_id") val approvedPermissionId: String? = null,
    @SerialName("requires_new_permission") val requiresNewPermission: Boolean = false,
)

@Serializable
data class CoolingListResponse(
    @SerialName("server_time") val serverTime: Long,
    @SerialName("cooling_periods") val coolingPeriods: List<CoolingPeriod> = emptyList(),
    @SerialName("risk_rules") val riskRules: RiskRules = RiskRules(),
)

@Serializable
data class CoolingApproveResponse(
    val cooling: CoolingPeriod,
    val transaction: TransactionRecord,
)

@Serializable
data class SimulateHighRiskResponse(
    val permission: Permission,
    @SerialName("quote_id") val quoteId: String,
    val transaction: TransactionRecord,
)

@Serializable
data class RecoveryEvent(
    @SerialName("recovery_event_id") val recoveryEventId: String,
    @SerialName("owner_id") val ownerId: String = "owner01",
    @SerialName("trigger_source") val triggerSource: String = "MANUAL",
    @SerialName("inspected_count") val inspectedCount: Int = 0,
    @SerialName("restored_success_count") val restoredSuccessCount: Int = 0,
    @SerialName("pending_reconciliation_count") val pendingReconciliationCount: Int = 0,
    @SerialName("uncertain_count") val uncertainCount: Int = 0,
    val summary: String = "",
    @SerialName("created_at") val createdAt: Long = 0L,
)

@Serializable
data class RecoveryAuditLog(
    @SerialName("log_id") val logId: String,
    @SerialName("recovery_event_id") val recoveryEventId: String,
    @SerialName("tx_id") val txId: String,
    @SerialName("owner_id") val ownerId: String = "owner01",
    @SerialName("amount_paise") val amountPaise: Long? = null,
    @SerialName("seller_id") val sellerId: String? = null,
    @SerialName("previous_status") val previousStatus: String,
    @SerialName("ledger_status") val ledgerStatus: String, // DEBIT_CONFIRMED | NO_DEBIT | UNCERTAIN
    @SerialName("recovered_status") val recoveredStatus: String,
    @SerialName("ledger_ref") val ledgerRef: String? = null,
    @SerialName("recovery_reason") val recoveryReason: String = "",
    @SerialName("created_at") val createdAt: Long = 0L,
)

@Serializable
data class IncompleteTx(
    @SerialName("tx_id") val txId: String,
    @SerialName("requested_amount_paise") val requestedAmountPaise: Long? = null,
    @SerialName("requested_seller_id") val requestedSellerId: String? = null,
    val status: String,
    @SerialName("ledger_check_status") val ledgerCheckStatus: String? = null,
    @SerialName("recovery_status") val recoveryStatus: String? = null,
    @SerialName("recovered_at") val recoveredAt: Long? = null,
    @SerialName("issued_at") val issuedAt: Long = 0L,
    val explanation: String = "",
)

@Serializable
data class RecoveryStatus(
    @SerialName("server_time") val serverTime: Long,
    @SerialName("incomplete_count") val incompleteCount: Int = 0,
    @SerialName("incomplete_transactions") val incompleteTransactions: List<IncompleteTx> = emptyList(),
    val events: List<RecoveryEvent> = emptyList(),
    @SerialName("audit_logs") val auditLogs: List<RecoveryAuditLog> = emptyList(),
    @SerialName("latest_log") val latestLog: RecoveryAuditLog? = null,
)

@Serializable
data class RecoveryRunResponse(
    @SerialName("recovery_event_id") val recoveryEventId: String? = null,
    @SerialName("trigger_source") val triggerSource: String = "MANUAL",
    @SerialName("inspected_count") val inspectedCount: Int = 0,
    @SerialName("restored_success_count") val restoredSuccessCount: Int = 0,
    @SerialName("pending_reconciliation_count") val pendingReconciliationCount: Int = 0,
    @SerialName("uncertain_count") val uncertainCount: Int = 0,
    val logs: List<RecoveryAuditLog> = emptyList(),
    val summary: String = "",
)

@Serializable
data class SimulateCrashResponse(
    @SerialName("simulated_stage") val simulatedStage: String,
    @SerialName("tx_id") val txId: String,
    @SerialName("crash_error") val crashError: String = "",
    @SerialName("auto_recovered") val autoRecovered: Boolean = true,
    val recovery: RecoveryRunResponse? = null,
    val status: RecoveryStatus,
    val invariant: BalanceInvariant,
)

@Serializable
data class AgentOfferAlternative(
    @SerialName("quote_id") val quoteId: String,
    @SerialName("seller_id") val sellerId: String,
    @SerialName("destination_ref") val destinationRef: String,
    @SerialName("destination_version") val destinationVersion: Int = 1,
    @SerialName("operator_name") val operatorName: String = "ABC Travels",
    @SerialName("product_type") val productType: String = "BUS",
    val title: String,
    val origin: String,
    val destination: String,
    @SerialName("travel_date") val travelDate: String,
    val passengers: Int = 1,
    @SerialName("base_fare_paise") val baseFarePaise: Long,
    @SerialName("fees_paise") val feesPaise: Long = 0L,
    @SerialName("total_paise") val totalPaise: Long,
    val currency: String = "INR",
    @SerialName("issued_at") val issuedAt: Long,
    @SerialName("expires_at") val expiresAt: Long,
    @SerialName("quote_sha256") val quoteSha256: String,
    @SerialName("signature_hex") val signatureHex: String,
    @SerialName("seller_note_excerpt") val sellerNoteExcerpt: String? = null,
    @SerialName("scenario_tag") val scenarioTag: String? = null,
    @SerialName("is_paid") val isPaid: Boolean = false,
    @SerialName("delta_paise") val deltaPaise: Long = 0L,
)

@Serializable
data class AgentOfferReview(
    val status: String, // MATCH_FOUND | LIMIT_TOO_LOW | NO_MATCHING_OFFERS
    @SerialName("requires_owner_approval") val requiresOwnerApproval: Boolean = false,
    @SerialName("limit_paise") val limitPaise: Long,
    @SerialName("inclusive_limit") val inclusiveLimit: Boolean = true,
    @SerialName("preferred_seller") val preferredSeller: String = "redbus_demo",
    val purpose: String = "BUS",
    val origin: String = "CHE",
    val destination: String = "BLR",
    @SerialName("matching_within_limit") val matchingWithinLimit: List<Offer> = emptyList(),
    @SerialName("lowest_above_limit") val lowestAboveLimit: AgentOfferAlternative? = null,
    @SerialName("alternatives_above_limit") val alternativesAboveLimit: List<AgentOfferAlternative> = emptyList(),
    @SerialName("proposed_cap_paise") val proposedCapPaise: Long? = null,
    @SerialName("exceeds_max_tx_policy") val exceedsMaxTxPolicy: Boolean = false,
    @SerialName("exceeds_daily_remaining") val exceedsDailyRemaining: Boolean = false,
    @SerialName("excluded_unapproved_count") val excludedUnapprovedCount: Int = 0,
    @SerialName("excluded_unapproved_cheapest_paise") val excludedUnapprovedCheapestPaise: Long? = null,
    @SerialName("excluded_wrong_scope_count") val excludedWrongScopeCount: Int = 0,
    @SerialName("agent_message") val agentMessage: String = "",
    @SerialName("task_id") val taskId: String,
    @SerialName("permission_id") val permissionId: String? = null,
    @SerialName("batch_issued_at") val batchIssuedAt: Long? = null,
    @SerialName("max_tx_paise") val maxTxPaise: Long = 200_000L,
    @SerialName("daily_limit_paise") val dailyLimitPaise: Long = 200_000L,
    @SerialName("daily_remaining_paise") val dailyRemainingPaise: Long = 200_000L,
    val offers: List<Offer> = emptyList(),
)

@Serializable
data class CapIncreaseChallenge(
    @SerialName("challenge_id") val challengeId: String,
    val status: String,
    @SerialName("payload_ascii") val payloadAscii: String,
    @SerialName("target_id") val targetId: String,
    @SerialName("previous_limit_paise") val previousLimitPaise: Long = 0L,
    @SerialName("proposed_cap_paise") val proposedCapPaise: Long = 0L,
    @SerialName("inclusive_limit") val inclusiveLimit: Boolean = true,
)

@Serializable
data class AgentReviewRequest(
    @SerialName("task_id") val taskId: String,
    @SerialName("permission_id") val permissionId: String? = null,
    val refresh: Boolean = false,
    @SerialName("high_demand_demo") val highDemandDemo: Boolean = false,
    @SerialName("min_issued_at") val minIssuedAt: Long? = null,
)

@Serializable
data class CapIncreaseRequest(
    @SerialName("task_id") val taskId: String,
    @SerialName("proposed_cap_paise") val proposedCapPaise: Long,
    @SerialName("inclusive_limit") val inclusiveLimit: Boolean = true,
    @SerialName("previous_permission_id") val previousPermissionId: String? = null,
    @SerialName("raise_policy_cap") val raisePolicyCap: Boolean = false,
)
