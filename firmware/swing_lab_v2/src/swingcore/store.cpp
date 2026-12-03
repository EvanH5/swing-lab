#include "store.h"
#include "record.h"
#include <string.h>

namespace sc {

static uint32_t get32(const uint8_t *p) { return p[0] | (p[1] << 8) | (p[2] << 16) | ((uint32_t)p[3] << 24); }
static void put32(uint8_t *p, uint32_t v) { for (int i = 0; i < 4; i++) p[i] = (uint8_t)(v >> (8 * i)); }

static const uint16_t META_HEADER = 12;   // magic, seq, len, version

bool SwingStore::begin(Flash *f) {
  f_ = f;
  n_ = 0;
  writing_ = false;
  ready_ = 0;
  uint32_t total = f->size() / SECTOR;
  uint16_t need = sectorsFor(RECORD_MAX);
  if (total < (uint32_t)need * 2 + 2 || total > 65535) return false;
  log_sectors_ = (uint16_t)(total - 2);
  meta_sector_ = log_sectors_;
  loadMeta();
  uint8_t h[ENTRY_HEADER];
  for (uint32_t s = 0; s < log_sectors_;) {
    if (!f_->read(s * SECTOR, h, sizeof(h))) return false;
    uint32_t bytes = get32(h + 8);
    if (memcmp(h, "GPSL", 4) == 0 && crc32(h, 12) == get32(h + 12) && bytes <= RECORD_MAX &&
        s + sectorsFor(bytes) <= log_sectors_) {
      if (h[16] == 0x00) {
        StoreEntry e = {get32(h + 4), bytes, (uint16_t)s, h[17] == 0x00};
        // insert sorted by id (oldest first); keep the newest MAX_ENTRIES
        uint16_t i = n_;
        if (n_ == MAX_ENTRIES) {
          if (e.id < e_[0].id) { s += sectorsFor(bytes); continue; }
          removeAt(0);
          i = n_;
        }
        while (i > 0 && e_[i - 1].id > e.id) { e_[i] = e_[i - 1]; i--; }
        e_[i] = e;
        n_++;
      }
      s += sectorsFor(bytes);
    } else {
      s++;
    }
  }
  if (n_) {
    const StoreEntry &e = e_[n_ - 1];
    head_ = (uint16_t)(e.sector + sectorsFor(e.bytes));
    if (e.id > meta_.last_id) meta_.last_id = e.id;
  } else {
    head_ = 0;
  }
  if (head_ + sectorsFor(RECORD_MAX) > log_sectors_) head_ = 0;
  return true;
}

int SwingStore::find(uint32_t id) const {
  for (uint16_t i = 0; i < n_; i++)
    if (e_[i].id == id) return i;
  return -1;
}

uint16_t SwingStore::unsent() const {
  uint16_t k = 0;
  for (uint16_t i = 0; i < n_; i++) k += !e_[i].acked;
  return k;
}

void SwingStore::removeAt(uint16_t i) {
  for (; i + 1 < n_; i++) e_[i] = e_[i + 1];
  n_--;
}

void SwingStore::evictCovering(uint16_t s) {
  bool lost = false;
  for (uint16_t i = 0; i < n_;) {
    const StoreEntry &e = e_[i];
    if (s >= e.sector && s < e.sector + sectorsFor(e.bytes)) {
      if (!e.acked) { meta_.dropped++; lost = true; }
      removeAt(i);
    } else {
      i++;
    }
  }
  if (lost) saveMeta();
}

bool SwingStore::sectorErased(uint16_t s) {
  uint8_t b[256];
  for (uint32_t off = 0; off < SECTOR; off += sizeof(b)) {
    if (!f_->read(s * SECTOR + off, b, sizeof(b))) return false;
    for (uint32_t i = 0; i < sizeof(b); i++)
      if (b[i] != 0xFF) return false;
  }
  return true;
}

bool SwingStore::clearSector(uint16_t s) {
  evictCovering(s);
  if (sectorErased(s)) return true;
  erases_++;
  return f_->eraseSector(s * SECTOR);
}

bool SwingStore::maintain() {
  if (!f_ || writing_) return false;
  uint16_t need = sectorsFor(RECORD_MAX);
  if (ready_ >= need) return false;
  if (!clearSector((uint16_t)(head_ + ready_))) return false;
  ready_++;
  return ready_ < need;
}

uint32_t SwingStore::beginRecord(uint32_t bytes) {
  if (!f_ || writing_ || bytes > RECORD_MAX || bytes < 68) return 0;
  uint16_t need = sectorsFor(bytes);
  for (uint16_t k = ready_; k < need; k++)
    if (!clearSector((uint16_t)(head_ + k))) return 0;
  uint32_t id = (meta_.last_id > newestId() ? meta_.last_id : newestId()) + 1;
  uint8_t h[16];
  memcpy(h, "GPSL", 4);
  put32(h + 4, id);
  put32(h + 8, bytes);
  put32(h + 12, crc32(h, 12));
  if (!f_->program(head_ * SECTOR, h, sizeof(h))) return 0;
  meta_.last_id = id;
  writing_ = true;
  w_id_ = id;
  w_bytes_ = bytes;
  w_off_ = 0;
  w_sector_ = head_;
  ready_ = 0;
  head_ = (uint16_t)(head_ + need);
  if (head_ + sectorsFor(RECORD_MAX) > log_sectors_) head_ = 0;
  return id;
}

bool SwingStore::append(const uint8_t *p, uint32_t n) {
  if (!writing_ || w_off_ + n > w_bytes_) return false;
  if (!f_->program(w_sector_ * SECTOR + ENTRY_HEADER + w_off_, p, n)) return false;
  w_off_ += n;
  return true;
}

bool SwingStore::commit() {
  if (!writing_ || w_off_ != w_bytes_) return false;
  uint8_t z = 0;
  if (!f_->program(w_sector_ * SECTOR + 16, &z, 1)) return false;
  writing_ = false;
  if (n_ == MAX_ENTRIES) {
    bool lost = !e_[0].acked;
    removeAt(0);
    if (lost) { meta_.dropped++; saveMeta(); }
  }
  e_[n_++] = {w_id_, w_bytes_, w_sector_, false};
  return true;
}

bool SwingStore::read(uint32_t id, uint32_t off, uint8_t *p, uint32_t n) {
  int i = find(id);
  if (i < 0 || off + n > e_[i].bytes) return false;
  return f_->read(e_[i].sector * SECTOR + ENTRY_HEADER + off, p, n);
}

bool SwingStore::ack(uint32_t id) {
  int i = find(id);
  if (i < 0) return false;
  if (e_[i].acked) return true;
  uint8_t z = 0;
  if (!f_->program(e_[i].sector * SECTOR + 17, &z, 1)) return false;
  e_[i].acked = true;
  return true;
}

bool SwingStore::eraseAll() {
  if (writing_) return false;
  if (newestId() > meta_.last_id) meta_.last_id = newestId();
  if (!saveMeta()) return false;
  // Erasing each entry's first sector removes its header; the rest is erased when the
  // log comes round to it.
  for (uint16_t i = 0; i < n_; i++) {
    erases_++;
    if (!f_->eraseSector(e_[i].sector * SECTOR)) return false;
  }
  n_ = 0;
  head_ = 0;
  ready_ = 0;
  return true;
}

bool SwingStore::loadMeta() {
  uint8_t buf[META_HEADER + sizeof(DeviceMeta) + 4];
  bool found = false;
  for (uint8_t slot = 0; slot < 2; slot++) {
    if (!f_->read((meta_sector_ + slot) * SECTOR, buf, sizeof(buf))) continue;
    uint32_t seq = get32(buf + 4);
    uint16_t len = (uint16_t)(buf[8] | (buf[9] << 8));
    if (get32(buf) != META_MAGIC || len != sizeof(DeviceMeta)) continue;
    if (crc32(buf, META_HEADER + len) != get32(buf + META_HEADER + len)) continue;
    if (found && seq <= meta_seq_) continue;
    memcpy(&meta_, buf + META_HEADER, sizeof(DeviceMeta));
    meta_seq_ = seq;
    meta_slot_ = slot;
    found = true;
  }
  if (!found) {
    meta_ = DeviceMeta();
    meta_seq_ = 0;
    meta_slot_ = 1;   // first save goes to slot 0
  }
  return found;
}

bool SwingStore::saveMeta() {
  uint8_t buf[META_HEADER + sizeof(DeviceMeta) + 4];
  uint8_t slot = meta_slot_ ^ 1;
  put32(buf, META_MAGIC);
  put32(buf + 4, meta_seq_ + 1);
  buf[8] = (uint8_t)sizeof(DeviceMeta);
  buf[9] = (uint8_t)(sizeof(DeviceMeta) >> 8);
  buf[10] = 1;   // meta version
  buf[11] = 0;
  memcpy(buf + META_HEADER, &meta_, sizeof(DeviceMeta));
  put32(buf + META_HEADER + sizeof(DeviceMeta), crc32(buf, META_HEADER + sizeof(DeviceMeta)));
  erases_++;
  if (!f_->eraseSector((meta_sector_ + slot) * SECTOR)) return false;
  if (!f_->program((meta_sector_ + slot) * SECTOR, buf, sizeof(buf))) return false;
  meta_seq_++;
  meta_slot_ = slot;
  return true;
}

}  // namespace sc
