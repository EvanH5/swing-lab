#include "record.h"
#include <string.h>

namespace sc {

uint32_t crc32(const uint8_t *p, uint32_t n, uint32_t crc) {
  crc = ~crc;
  for (uint32_t i = 0; i < n; i++) {
    crc ^= p[i];
    for (int k = 0; k < 8; k++) crc = (crc >> 1) ^ (0xEDB88320u & (0u - (crc & 1u)));
  }
  return ~crc;
}

static void put16(uint8_t *p, uint16_t v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); }
static void put32(uint8_t *p, uint32_t v) { for (int i = 0; i < 4; i++) p[i] = (uint8_t)(v >> (8 * i)); }
static void putf(uint8_t *p, float f) { uint32_t v; memcpy(&v, &f, 4); put32(p, v); }

uint32_t recordSize(uint32_t rows, uint32_t summary_len) { return RECORD_HEADER + summary_len + 20 * rows + 4; }

// Collects bytes into a 256-byte block, keeps the running CRC, hands full blocks to the sink.
struct Streamer {
  ByteSink sink;
  void *ctx;
  uint8_t blk[256];
  uint32_t fill = 0, total = 0, crc = 0;
  bool ok = true;
  void put(const uint8_t *p, uint32_t n) {
    crc = crc32(p, n, crc);
    total += n;
    while (n && ok) {
      uint32_t k = sizeof(blk) - fill < n ? sizeof(blk) - fill : n;
      memcpy(blk + fill, p, k);
      fill += k; p += k; n -= k;
      if (fill == sizeof(blk)) flush();
    }
  }
  void flush() {
    if (fill && ok) ok = sink(ctx, blk, fill);
    fill = 0;
  }
};

uint32_t streamRecord(ByteSink sink, void *sink_ctx, const RecordInfo &in, const char *summary, uint32_t slen,
                      RowSource src, void *ctx, uint32_t rows) {
  Streamer s;
  s.sink = sink;
  s.ctx = sink_ctx;
  uint8_t h[RECORD_HEADER];
  memset(h, 0, sizeof(h));
  memcpy(h, "GPS2", 4);
  put16(h + 4, RECORD_FORMAT);
  put16(h + 6, RECORD_HEADER);
  put32(h + 8, in.swing_id);
  put32(h + 12, in.unix_time);
  put32(h + 16, rows);
  put32(h + 20, slen);
  putf(h + 24, (float)in.odr_hz);
  putf(h + 28, (float)in.gyro_mdps);
  putf(h + 32, (float)in.xl_mg);
  putf(h + 36, (float)in.hg_mg);
  put16(h + 40, (uint16_t)in.temp_raw);
  put16(h + 42, in.flags);
  put32(h + 44, in.uptime_ms);
  put32(h + 48, in.boot_id);
  s.put(h, sizeof(h));
  s.put((const uint8_t *)summary, slen);
  uint32_t last = 0;
  uint8_t p[20];
  for (uint32_t i = 0; i < rows && s.ok; i++) {
    V2Row r = src(ctx, i);
    uint32_t d = i ? r.t_us - last : 0;
    last = r.t_us;
    put16(p, (uint16_t)(d > 65535 ? 65535 : d));
    for (int k = 0; k < 3; k++) {
      put16(p + 2 + 2 * k, (uint16_t)r.g[k]);
      put16(p + 8 + 2 * k, (uint16_t)r.a[k]);
      put16(p + 14 + 2 * k, (uint16_t)r.h[k]);
    }
    s.put(p, 20);
  }
  uint8_t c[4];
  put32(c, s.crc);
  uint32_t n = s.total;
  s.put(c, 4);
  s.flush();
  return s.ok ? n + 4 : 0;
}

static bool memSink(void *ctx, const uint8_t *p, uint32_t n) {
  uint8_t **o = (uint8_t **)ctx;
  memcpy(*o, p, n);
  *o += n;
  return true;
}

uint32_t writeRecord(uint8_t *o, const RecordInfo &in, const char *summary, uint32_t slen, RowSource src, void *ctx,
                     uint32_t rows) {
  uint8_t *cur = o;
  return streamRecord(memSink, &cur, in, summary, slen, src, ctx, rows);
}

uint16_t chunkCount(uint32_t bytes, uint16_t payload) { return (uint16_t)((bytes + payload - 1) / payload); }

uint16_t makeChunk(const uint8_t *rec, uint32_t bytes, uint32_t id, uint16_t seq, uint8_t *o) {
  uint16_t total = chunkCount(bytes);
  o[0] = 1;
  o[1] = PROTO_VERSION;
  put32(o + 2, id);
  put16(o + 6, seq);
  put16(o + 8, total);
  uint32_t off = (uint32_t)seq * CHUNK_PAYLOAD;
  uint32_t n = bytes - off < CHUNK_PAYLOAD ? bytes - off : CHUNK_PAYLOAD;
  memcpy(o + CHUNK_HEADER, rec + off, n);
  return (uint16_t)(CHUNK_HEADER + n);
}

uint16_t makeChunkFrom(ByteReader rd, void *rd_ctx, uint32_t bytes, uint32_t id, uint16_t seq, uint16_t payload,
                       uint8_t *o) {
  uint16_t total = chunkCount(bytes, payload);
  if (seq >= total) return 0;
  o[0] = 1;
  o[1] = PROTO_VERSION;
  put32(o + 2, id);
  put16(o + 6, seq);
  put16(o + 8, total);
  uint32_t off = (uint32_t)seq * payload;
  uint32_t n = bytes - off < payload ? bytes - off : payload;
  if (!rd(rd_ctx, off, o + CHUNK_HEADER, n)) return 0;
  return (uint16_t)(CHUNK_HEADER + n);
}

}  // namespace sc
