#include "link.h"
#include "record.h"
#include <string.h>

namespace sc {

static uint32_t get32(const uint8_t *p) { return p[0] | (p[1] << 8) | (p[2] << 16) | ((uint32_t)p[3] << 24); }
static uint16_t get16(const uint8_t *p) { return (uint16_t)(p[0] | (p[1] << 8)); }
static void put16(uint8_t *p, uint16_t v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); }
static void put32(uint8_t *p, uint32_t v) { for (int i = 0; i < 4; i++) p[i] = (uint8_t)(v >> (8 * i)); }


void Link::begin(SwingStore *store, LinkHost *host) {
  store_ = store;
  host_ = host;
  loadSettings();
}

void Link::loadSettings() {
  Settings s;
  const uint8_t *b = store_->meta().settings;
  if (b[0] || b[1]) decodeSettings(b, sizeof(store_->meta().settings), s);   // stays default if invalid
  settings_ = s;
}

void Link::connected() {
  conn_ = true;
  q_count_ = 0;
  listing_ = false;
  xfer_ = false;
  req_ready_ = false;
  status_dirty_ = true;
}

void Link::disconnected() {
  conn_ = false;
  xfer_ = false;
  listing_ = false;
  q_count_ = 0;
  req_ready_ = false;
}

void Link::controlWrite(const uint8_t *p, uint16_t n) {
  if (n > sizeof(req_)) n = sizeof(req_);
  memcpy(req_, p, n);
  req_n_ = n;
  req_ready_ = true;
}

uint32_t Link::unixNow() {
  if (!unix_base_) return 0;
  return unix_base_ + (host_->millis() - ms_base_) / 1000;
}

uint16_t Link::status(uint8_t *o) {
  memset(o, 0, STATUS_BYTES);
  o[0] = LINK_PROTO;
  o[1] = host_->state();
  o[2] = host_->batteryPct();
  uint8_t fl = host_->flags();
  if (unix_base_) fl |= ST_CLOCK;
  // Would the next swing overwrite an unsent one? True when the oldest unsent entry lies in
  // the space a maximum-size record takes from the write position.
  for (uint16_t i = 0; i < store_->count(); i++) {
    const StoreEntry &e = store_->entry(i);
    if (e.acked) continue;
    uint32_t need = (ENTRY_HEADER + RECORD_MAX + SECTOR - 1) / SECTOR;
    uint32_t h = store_->headSector();
    uint32_t end = h + need;
    uint32_t es = e.sector, ee = e.sector + (ENTRY_HEADER + e.bytes + SECTOR - 1) / SECTOR;
    if (es < end && ee > h) fl |= ST_STORE_FULL;
  }
  o[3] = fl;
  put16(o + 4, host_->batteryMv());
  put16(o + 6, store_->count());
  put16(o + 8, store_->unsent());
  put32(o + 10, store_->newestId());
  put32(o + 14, store_->meta().dropped);
  put16(o + 18, (uint16_t)host_->tempDeci());
  put32(o + 20, host_->millis());
  put32(o + 24, store_->meta().boots);
  return STATUS_BYTES;
}

void Link::queue(const uint8_t *p, uint16_t n) {
  if (q_count_ == QN) return;   // the Mac sends one request at a time, so this can't fill up
  uint8_t i = (uint8_t)((q_head_ + q_count_) % QN);
  memcpy(q_[i], p, n);
  q_len_[i] = n;
  q_count_++;
}

void Link::error(uint8_t op, uint8_t code) {
  uint8_t r[3] = {0xFF, op, code};
  queue(r, 3);
}

void Link::swingStored(uint32_t id) {
  status_dirty_ = true;
  if (!conn_) return;
  int i = store_->find(id);
  if (i < 0) return;
  uint8_t r[9] = {0xA0};
  put32(r + 1, id);
  put32(r + 5, store_->entry((uint16_t)i).bytes);
  queue(r, 9);
}

void Link::handle(const uint8_t *p, uint16_t n) {
  if (n < 1) return;
  requests_++;
  uint8_t op = p[0];
  uint8_t r[LINK_MAX_NOTIFY];
  switch (op) {
    case 0x01:   // LIST
      listing_ = true;
      list_part_ = 0;
      return;
    case 0x02:   // GET
    case 0x03: {  // RESEND
      if (n < (op == 0x02 ? 9 : 8)) return error(op, 2);
      uint32_t id = get32(p + 1);
      uint16_t pay = get16(p + 5);
      int i = store_->find(id);
      if (i < 0) return error(op, 3);
      if (pay < CHUNK_PAYLOAD_MIN || pay > CHUNK_PAYLOAD_DEFAULT || pay + CHUNK_HEADER > host_->maxNotify())
        return error(op, 5);
      xfer_ = true;
      xfer_op_ = op;
      xfer_id_ = id;
      xfer_payload_ = pay;
      xfer_bytes_ = store_->entry((uint16_t)i).bytes;
      xfer_total_ = chunkCount(xfer_bytes_, pay);
      xfer_sent_ = 0;
      resend_n_ = resend_i_ = 0;
      if (op == 0x02) {
        xfer_next_ = get16(p + 7);
      } else {
        uint8_t k = p[7];
        if (k > sizeof(resend_) / 2 || n < 8 + 2 * k) { xfer_ = false; return error(op, 2); }
        for (uint8_t j = 0; j < k; j++) resend_[j] = get16(p + 8 + 2 * j);
        resend_n_ = k;
      }
      return;
    }
    case 0x04: {  // ACK
      if (n < 5) return error(op, 2);
      uint32_t id = get32(p + 1);
      r[0] = 0x84;
      put32(r + 1, id);
      r[5] = store_->find(id) < 0 ? 3 : (store_->ack(id) ? 0 : 4);
      queue(r, 6);
      status_dirty_ = true;
      return;
    }
    case 0x05:   // TIME
      if (n < 5) return error(op, 2);
      unix_base_ = get32(p + 1);
      ms_base_ = host_->millis();
      r[0] = 0x85;
      r[1] = 0;
      queue(r, 2);
      status_dirty_ = true;
      return;
    case 0x06: {  // SET_SETTINGS
      Settings s = settings_;
      SettingsError e = decodeSettings(p + 1, (uint16_t)(n - 1), s);
      uint8_t st = (uint8_t)e;
      if (e == SET_OK) {
        encodeSettings(s, store_->meta().settings);
        if (!store_->saveMeta()) st = 0xFE;   // flash error: in effect until the next restart
        settings_ = s;
        host_->settingsChanged(s);
      }
      r[0] = 0x86;
      r[1] = st;
      encodeSettings(settings_, r + 2);
      queue(r, 2 + SETTINGS_BYTES);
      return;
    }
    case 0x07:
      r[0] = 0x87;
      encodeSettings(settings_, r + 1);
      queue(r, 1 + SETTINGS_BYTES);
      return;
    case 0x08:
    case 0x09:
      r[0] = (uint8_t)(op | 0x80);
      r[1] = (op == 0x08 ? host_->arm() : host_->cancel()) ? 0 : 1;
      queue(r, 2);
      status_dirty_ = true;
      return;
    case 0x0C:
      r[0] = 0x8C;
      r[1] = host_->sleepRequest() ? 0 : 1;
      queue(r, 2);
      return;
    case 0x0A:
      if (n < 5 || memcmp(p + 1, "ERAS", 4) != 0) return error(op, 2);
      xfer_ = false;
      r[0] = 0x8A;
      r[1] = store_->eraseAll() ? 0 : 4;
      queue(r, 2);
      status_dirty_ = true;
      return;
    case 0x0B:
      status_dirty_ = true;
      return;
  }
  error(op, 1);
}

static bool storeReader(void *ctx, uint32_t off, uint8_t *p, uint32_t n) {
  void **c = (void **)ctx;
  return ((SwingStore *)c[0])->read(*(uint32_t *)c[1], off, p, n);
}

bool Link::sendChunk(uint16_t seq) {
  uint8_t c[LINK_MAX_NOTIFY];
  void *ctx[2] = {store_, &xfer_id_};
  uint16_t n = makeChunkFrom(storeReader, ctx, xfer_bytes_, xfer_id_, seq, xfer_payload_, c);
  if (!n) return true;   // seq past the end (or the swing vanished): skip it
  if (!host_->notify(CH_DATA, c, n)) return false;
  xfer_sent_++;
  return true;
}

void Link::pump() {
  while (conn_) {
    if (req_ready_ && !xfer_ && !listing_) {
      req_ready_ = false;
      handle(req_, req_n_);
    }
    while (q_count_) {
      if (!host_->notify(CH_CONTROL, q_[q_head_], q_len_[q_head_])) return;
      q_head_ = (uint8_t)((q_head_ + 1) % QN);
      q_count_--;
    }
    if (status_dirty_) {
      uint8_t s[STATUS_BYTES];
      status(s);
      if (!host_->notify(CH_STATUS, s, STATUS_BYTES)) return;
      status_dirty_ = false;
    }
    if (listing_) {
      uint16_t cnt = store_->count();
      uint16_t per = (uint16_t)((host_->maxNotify() - 4) / 9);   // entries per part
      if (per > 20) per = 20;
      if (per < 1) per = 1;
      uint8_t parts = (uint8_t)(cnt ? (cnt + per - 1) / per : 1);
      while (list_part_ < parts) {
        uint8_t r[4 + 20 * 9];
        uint16_t first = (uint16_t)(list_part_ * per);
        uint8_t k = (uint8_t)(cnt - first < per ? cnt - first : per);
        r[0] = 0x81;
        r[1] = list_part_;
        r[2] = parts;
        r[3] = k;
        for (uint8_t j = 0; j < k; j++) {
          const StoreEntry &e = store_->entry((uint16_t)(first + j));
          put32(r + 4 + 9 * j, e.id);
          put32(r + 8 + 9 * j, e.bytes);
          r[12 + 9 * j] = e.acked ? 1 : 0;
        }
        if (!host_->notify(CH_CONTROL, r, (uint16_t)(4 + 9 * k))) return;
        list_part_++;
      }
      listing_ = false;
    }
    if (xfer_) {
      if (xfer_op_ == 0x02) {
        while (xfer_next_ < xfer_total_) {
          if (!sendChunk(xfer_next_)) return;
          xfer_next_++;
        }
      } else {
        while (resend_i_ < resend_n_) {
          if (!sendChunk(resend_[resend_i_])) return;
          resend_i_++;
        }
      }
      uint8_t r[9];
      r[0] = (uint8_t)(xfer_op_ | 0x80);
      put32(r + 1, xfer_id_);
      put16(r + 5, xfer_total_);
      put16(r + 7, xfer_sent_);
      if (!host_->notify(CH_CONTROL, r, 9)) return;
      xfer_ = false;
    }
    if (!req_ready_) return;   // otherwise: a request came in meanwhile, go round again
  }
}

}  // namespace sc
