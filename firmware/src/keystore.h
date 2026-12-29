#pragma once

#include <stdint.h>
#include <Preferences.h>

namespace pg2 {

// Manages persistent Ed25519 keypair and durable Stop latch in ESP32 NVS.
// Never prints or exports the private seed; locks signer on storage error.
class KeyStore {
 public:
  bool begin_and_load(bool* key_ok_out, bool* stopped_out, uint32_t* stop_gen_out, char stop_event_id_out[36]);
  bool persist_stop(bool stopped, uint32_t gen, const char* event_id);

  const uint8_t* private_key() const { return sk_; }
  const uint8_t* public_key() const { return pk_; }
  const char* pubkey_hex() const { return pk_hex_; }
  const char* fingerprint_hex() const { return fp_hex_; }
  bool ready() const { return ready_; }

 private:
  bool generate_and_store_seed();
  bool ready_ = false;
  uint8_t sk_[32] = {0};
  uint8_t pk_[32] = {0};
  char pk_hex_[65] = {0};
  char fp_hex_[65] = {0};
  Preferences prefs_;
};

}  // namespace pg2
