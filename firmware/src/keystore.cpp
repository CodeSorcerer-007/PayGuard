#include "keystore.h"

#include <Ed25519.h>
#include <SHA256.h>
#include <esp_system.h>
#include <bootloader_random.h>
#include <string.h>

#include "pg2_protocol.h"

namespace pg2 {

static constexpr const char* kNamespace = "payguard_pg2";
static constexpr const char* kKeySeed = "ed25519_seed";
static constexpr const char* kKeyStopped = "stopped";
static constexpr const char* kKeyStopGen = "stop_gen";
static constexpr const char* kKeyStopId = "stop_ev_id";

bool KeyStore::generate_and_store_seed() {
  // Radio-off build: enable Espressif hardware RNG entropy source explicitly before seed gen.
  bootloader_random_enable();
  esp_fill_random(sk_, sizeof(sk_));
  bootloader_random_disable();

  // Verify seed is not all zero.
  uint8_t acc = 0;
  for (size_t i = 0; i < sizeof(sk_); ++i) acc |= sk_[i];
  if (acc == 0) return false;

  size_t written = prefs_.putBytes(kKeySeed, sk_, sizeof(sk_));
  return written == sizeof(sk_);
}

bool KeyStore::begin_and_load(bool* key_ok_out, bool* stopped_out, uint32_t* stop_gen_out, char stop_event_id_out[36]) {
  ready_ = false;
  *key_ok_out = false;
  *stopped_out = true;  // fail safe to stopped if NVS unavailable
  *stop_gen_out = 0;
  stop_event_id_out[0] = '\0';

  if (!prefs_.begin(kNamespace, false)) {
    return false;
  }

  size_t existing_len = prefs_.getBytesLength(kKeySeed);
  if (existing_len == sizeof(sk_)) {
    size_t read_len = prefs_.getBytes(kKeySeed, sk_, sizeof(sk_));
    if (read_len != sizeof(sk_)) return false;
  } else if (existing_len == 0) {
    // First-boot provisioning only. Never silently overwrite an existing key!
    if (!generate_and_store_seed()) return false;
  } else {
    // Corrupt stored seed length -> lock signer instead of silently regenerating.
    return false;
  }

  Ed25519::derivePublicKey(pk_, sk_);
  bytes_to_lower_hex(pk_, sizeof(pk_), pk_hex_);

  SHA256 sha;
  uint8_t digest[32];
  sha.reset();
  sha.update(pk_, sizeof(pk_));
  sha.finalize(digest, sizeof(digest));
  bytes_to_lower_hex(digest, sizeof(digest), fp_hex_);

  *stopped_out = prefs_.getBool(kKeyStopped, false);
  *stop_gen_out = prefs_.getUInt(kKeyStopGen, 0);
  String ev = prefs_.getString(kKeyStopId, "");
  strncpy(stop_event_id_out, ev.c_str(), 35);
  stop_event_id_out[35] = '\0';

  ready_ = true;
  *key_ok_out = true;
  return true;
}

bool KeyStore::persist_stop(bool stopped, uint32_t gen, const char* event_id) {
  if (!ready_) return false;
  prefs_.putBool(kKeyStopped, stopped);
  prefs_.putUInt(kKeyStopGen, gen);
  prefs_.putString(kKeyStopId, event_id ? event_id : "");
  return prefs_.getBool(kKeyStopped, !stopped) == stopped;
}

}  // namespace pg2
