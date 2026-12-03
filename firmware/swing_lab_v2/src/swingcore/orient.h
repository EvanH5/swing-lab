// Small vector + quaternion helpers (body-frame gyro integration).
// q maps body (sensor) vectors to the world frame fixed at the start of the
// integration: v_world = q * v_body * conj(q).
#pragma once
#include <math.h>
#include "config.h"

namespace sc {

struct Vec3 {
  real x, y, z;
};
inline Vec3 v3(real x, real y, real z) { Vec3 v = {x, y, z}; return v; }
inline Vec3 operator+(Vec3 a, Vec3 b) { return v3(a.x + b.x, a.y + b.y, a.z + b.z); }
inline Vec3 operator-(Vec3 a, Vec3 b) { return v3(a.x - b.x, a.y - b.y, a.z - b.z); }
inline Vec3 operator*(Vec3 a, real k) { return v3(a.x * k, a.y * k, a.z * k); }
inline real dot(Vec3 a, Vec3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline Vec3 cross(Vec3 a, Vec3 b) {
  return v3(a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x);
}
inline real norm(Vec3 a) { return (real)sqrt(dot(a, a)); }
inline Vec3 unit(Vec3 a) { real n = norm(a); return n > 0 ? a * ((real)1 / n) : a; }

const real DEG = (real)57.29577951308232;   // degrees per radian

// Angle between two vectors, degrees.
inline real angleDeg(Vec3 a, Vec3 b) {
  real c = dot(unit(a), unit(b));
  if (c > 1) c = 1;
  if (c < -1) c = -1;
  return (real)acos(c) * DEG;
}

struct Quat {
  real w, x, y, z;
};
inline Quat qIdentity() { Quat q = {1, 0, 0, 0}; return q; }
inline Quat qMul(Quat a, Quat b) {
  Quat r = {a.w * b.w - a.x * b.x - a.y * b.y - a.z * b.z,
            a.w * b.x + a.x * b.w + a.y * b.z - a.z * b.y,
            a.w * b.y - a.x * b.z + a.y * b.w + a.z * b.x,
            a.w * b.z + a.x * b.y - a.y * b.x + a.z * b.w};
  return r;
}
inline Quat qConj(Quat q) { Quat r = {q.w, -q.x, -q.y, -q.z}; return r; }
inline Quat qNormalize(Quat q) {
  real n = (real)sqrt(q.w * q.w + q.x * q.x + q.y * q.y + q.z * q.z);
  Quat r = {q.w / n, q.x / n, q.y / n, q.z / n};
  return r;
}
// Rotation by rotation vector (axis * angle, radians).
inline Quat qFromRotVec(Vec3 r) {
  real th = norm(r);
  if (th < (real)1e-12) { Quat q = {1, r.x / 2, r.y / 2, r.z / 2}; return qNormalize(q); }
  real s = (real)sin(th / 2) / th;
  Quat q = {(real)cos(th / 2), r.x * s, r.y * s, r.z * s};
  return q;
}
inline Vec3 qRotate(Quat q, Vec3 v) {   // q * v * conj(q)
  Quat p = {0, v.x, v.y, v.z};
  Quat r = qMul(qMul(q, p), qConj(q));
  return v3(r.x, r.y, r.z);
}
// Total rotation angle of q, degrees (0..180).
inline real qAngleDeg(Quat q) {
  real w = q.w < 0 ? -q.w : q.w;
  if (w > 1) w = 1;
  return 2 * (real)acos(w) * DEG;
}
// One body-frame gyro step: w in dps, dt in seconds.
inline Quat qIntegrate(Quat q, Vec3 w_dps, real dt) {
  return qNormalize(qMul(q, qFromRotVec(w_dps * (dt / DEG))));
}

}  // namespace sc
