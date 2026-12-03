// LSM6DSV320X registers used by swing_lab_v2.
// Checked 2026-11-23 against the datasheet DS14623 Rev 3 :
// every address, bit and code below matches it (first taken from ST's lsm6dsv320x-pid driver).
#pragma once
#include <stdint.h>

namespace lsm {

// --- identity / control
const uint8_t PIN_CTRL        = 0x02;  // io_pad_strength [1:0] (00 for VDDIO >= 3 V), ibhr_por_en bit 5 (default 1); kept over a SW reset
const uint8_t IF_CFG          = 0x03;  // i2c_i3c_disable bit 0 (SPI only); kept over a SW reset
const uint8_t WHO_AM_I        = 0x0F;
const uint8_t WHO_AM_I_VALUE  = 0x73;
const uint8_t CTRL1           = 0x10;  // low-g accel: odr_xl [3:0], op_mode_xl [6:4] (0 = high-performance)
const uint8_t CTRL2           = 0x11;  // gyro: odr_g [3:0], op_mode_g [6:4] (0 = high-performance)
const uint8_t CTRL3           = 0x12;  // BDU bit 6, IF_INC bit 2, SW_RESET bit 0 (reset value 0x44)
const uint8_t CTRL4           = 0x13;
const uint8_t CTRL5           = 0x14;
const uint8_t CTRL6           = 0x15;  // gyro full scale fs_g [2:0]; bit 3 must be 1 (reset value 0x08); lpf1_g_bw [6:4]
const uint8_t CTRL7           = 0x16;  // int1_drdy_xl_hg bit 7, int2_drdy_xl_hg bit 6
const uint8_t CTRL8           = 0x17;  // low-g full scale fs_xl [1:0]
const uint8_t CTRL9           = 0x18;
const uint8_t CTRL10          = 0x19;  // st_xl [1:0], st_g [3:2] (01 = positive self-test)
const uint8_t INT1_CTRL       = 0x0D;  // drdy_xl 0, drdy_g 1, fifo_th 3, fifo_ovr 4, fifo_full 5, cnt_bdr 6
const uint8_t INT2_CTRL       = 0x0E;
const uint8_t FUNCTIONS_ENABLE = 0x50; // timestamp_en bit 6, interrupts_enable bit 7

// --- FIFO
const uint8_t FIFO_CTRL1      = 0x07;  // watermark [7:0] (words of tag + 6 bytes). FIFO = 1.5 KB uncompressed = ~219 words
const uint8_t FIFO_CTRL2      = 0x08;
const uint8_t FIFO_CTRL3      = 0x09;  // bdr_xl [3:0], bdr_gy [7:4]
const uint8_t FIFO_CTRL4      = 0x0A;  // fifo_mode [2:0], odr_t_batch [5:4], dec_ts_batch [7:6]
const uint8_t COUNTER_BDR_REG1 = 0x0B; // xl_hg_batch_en bit 3
const uint8_t FIFO_STATUS1    = 0x1B;  // diff_fifo [7:0]
const uint8_t FIFO_STATUS2    = 0x1C;  // diff_fifo bit 8 = bit 0, ovr_latched bit 3 (cleared on read), ovr_ia bit 6, wtm_ia bit 7
const uint8_t FIFO_DATA_OUT_TAG = 0x78; // tag_sensor [7:3], tag_cnt [2:1]; data 0x79..0x7E

// --- outputs
const uint8_t OUT_TEMP_L      = 0x20;  // temp = raw / 256 + 25 C
const uint8_t OUTX_L_G        = 0x22;  // gyro 0x22..0x27
const uint8_t OUTX_L_A        = 0x28;  // low-g accel 0x28..0x2D
const uint8_t UI_OUTX_L_A_OIS_HG = 0x34; // high-g output 0x34..0x39 when xl_hg_regout_en
const uint8_t TIMESTAMP0      = 0x40;  // 0x40..0x43, 1/46080 s = 21.7 us per count (typ.; see INTERNAL_FREQ_FINE)
const uint8_t INTERNAL_FREQ_FINE = 0x4F; // int8, 0.13 % steps: actual tick = 1 / (46080 * (1 + 0.0013 * f)) s
const uint8_t STATUS_REG      = 0x1E;  // xlda bit 0, gda bit 1, xlhgda bit 3
const uint8_t STATUS_XLDA = 0x01, STATUS_GDA = 0x02, STATUS_XLHGDA = 0x08;

// --- high-g
const uint8_t HG_WAKE_UP_SRC  = 0x4C;  // hg_wu_ia bit 3, hg_shock_state bit 5, hg_shock_change_ia bit 6
const uint8_t CTRL2_XL_HG     = 0x4D;
const uint8_t CTRL1_XL_HG     = 0x4E;  // fs_xl_hg [2:0], odr_xl_hg [5:3], hg_usr_off_on_out bit 6, xl_hg_regout_en bit 7
const uint8_t HG_FUNCTIONS_ENABLE = 0x52; // hg_shock_dur [3:0], int1_hg_wu 4, int2_hg_wu 5, hg_wu_change_int_sel 6, hg_interrupts_enable 7
const uint8_t HG_WAKE_UP_THS  = 0x53;  // 1 g per count up to +/-256 g, 1.25 g per count at +/-320 g

// --- enum values
// ODR codes (CTRL1/CTRL2 odr fields, and FIFO BDR fields)
enum Odr : uint8_t {
  ODR_OFF = 0x0, ODR_7_5 = 0x2, ODR_15 = 0x3, ODR_30 = 0x4, ODR_60 = 0x5, ODR_120 = 0x6,
  ODR_240 = 0x7, ODR_480 = 0x8, ODR_960 = 0x9, ODR_1920 = 0xA, ODR_3840 = 0xB, ODR_7680 = 0xC,
};
// high-g ODR (CTRL1_XL_HG odr_xl_hg)
enum HgOdr : uint8_t { HG_OFF = 0x0, HG_480 = 0x3, HG_960 = 0x4, HG_1920 = 0x5, HG_3840 = 0x6, HG_7680 = 0x7 };
enum GyroFs : uint8_t { G_250 = 0x1, G_500 = 0x2, G_1000 = 0x3, G_2000 = 0x4, G_4000 = 0x5 };
const uint8_t CTRL6_MUST_BE_1 = 0x08;   // CTRL6 bit 3: "must be set to 1 for the correct operation of the device"
enum XlFs : uint8_t { XL_2 = 0x0, XL_4 = 0x1, XL_8 = 0x2, XL_16 = 0x3 };
enum HgFs : uint8_t { HG_32 = 0x0, HG_64 = 0x1, HG_128 = 0x2, HG_256 = 0x3, HG_320 = 0x4 };
const uint8_t FIFO_MODE_BYPASS = 0x0, FIFO_MODE_CONTINUOUS = 0x6;
const uint8_t DEC_TS_1 = 0x1;   // one timestamp per batch

// FIFO tags (tag_sensor)
enum Tag : uint8_t {
  TAG_EMPTY = 0x00, TAG_GY = 0x01, TAG_XL = 0x02, TAG_TEMP = 0x03, TAG_TS = 0x04, TAG_CFG = 0x05,
  TAG_SFLP_GAME = 0x13, TAG_SFLP_GBIAS = 0x16, TAG_SFLP_GRAVITY = 0x17, TAG_HG_PEAK = 0x18,
  TAG_XL_HG = 0x1D,
};

// Sensitivities (datasheet Table 3; gyro sensitivity tolerance +/-0.3 %)
const float GYRO_MDPS_PER_LSB_4000 = 140.0f;
const float XL_MG_PER_LSB_16 = 0.488f;
const float HG_MG_PER_LSB_320 = 10.417f;
const float TS_US_PER_LSB = 21.7f;

// Self-test (datasheet Table 3 + notes 11-15, procedures from AN6119 section 11): the
// settings each test runs at, and the pass range of |output(self-test on) - output(off)|.
const float XL_MG_PER_LSB_4 = 0.122f;    // low-g +/-4 g
const float HG_MG_PER_LSB_32 = 0.976f;   // high-g +/-32 g
const float ST_XL_MIN_MG = 50.0f,  ST_XL_MAX_MG = 1700.0f;    // full-scale independent
const float ST_HG_MIN_MG = 150.0f, ST_HG_MAX_MG = 2500.0f;
const float ST_G_MIN_DPS = 150.0f, ST_G_MAX_DPS = 700.0f;     // at +/-4000 dps

}  // namespace lsm
