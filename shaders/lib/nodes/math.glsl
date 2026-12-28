// Math, colour and mapping nodes. Ported to GLSL from Blender 5.3.1 Cycles: kernel/svm/{math_util,color_util,ramp,mapping_util,map_range,vector_rotate}.h,
// util/{math_float,math_float3,color}.h. Copyright 2011-2022 Blender Foundation, Apache-2.0 (docs/THIRD_PARTY.md). Changed: GLSL, vectorised, merged.
#ifndef TB_NODES_MATH
#define TB_NODES_MATH
const float FLT_EPS = 1.1920929e-7, FLT_BIG = 3.402823466e38;
float nzdiv(float a, float b) { return b != 0.0 ? a / b : 0.0; }
vec3 nzdiv3(vec3 a, vec3 b) { return vec3(nzdiv(a.x, b.x), nzdiv(a.y, b.y), nzdiv(a.z, b.z)); }
float cfmod(float a, float b) { return a - b * trunc(a / b); } // C fmod
vec4 cfmod4(vec4 a, float b) { return a - b * trunc(a / b); }
// pow() with the C rules for negative bases; the GLSL one is undefined there
float cpow(float a, float b) {
    if (b == 0.0) return 1.0;
    if (a == 0.0) return b > 0.0 ? 0.0 : uintBitsToFloat(0x7f800000u);
    if (a < 0.0) { if (b != floor(b)) return 0.0; float r = pow(-a, b); return cfmod(abs(b), 2.0) == 1.0 ? -r : r; }
    return pow(a, b);
}
float safePow(float a, float b) { return (a < 0.0 && b != floor(b)) ? 0.0 : cpow(a, b); }
float smoothMin(float a, float b, float k) { if (k != 0.0) { float h = max(k - abs(a - b), 0.0) / k; return min(a, b) - h * h * h * k * (1.0 / 6.0); } return min(a, b); }
float wrapF(float v, float mx, float mn) { float r = mx - mn; return r != 0.0 ? v - r * floor((v - mn) / r) : mn; }
float modFloor(float a, float b) { return b != 0.0 ? a - floor(a / b) * b : 0.0; }
float pingpongF(float a, float b) { return b != 0.0 ? abs(fract((a - b) / (b * 2.0)) * b * 2.0 - b) : 0.0; }
float atan2c(float y, float x) { return (x == 0.0 && y == 0.0) ? 0.0 : atan(y, x); }
// operation numbers: order of MATH_OPS in addon/tambora/vm.py
float nmath(uint op, float a, float b, float c) {
    [[branch]] switch (op) {
    case 0u: return a + b;
    case 1u: return a - b;
    case 2u: return a * b;
    case 3u: return nzdiv(a, b);
    case 4u: return safePow(a, b);
    case 5u: return (a <= 0.0 || b <= 0.0) ? 0.0 : nzdiv(log(a), log(b));
    case 6u: return sqrt(max(a, 0.0));
    case 7u: return a > 0.0 ? inversesqrt(a) : 0.0;
    case 8u: return abs(a);
    case 9u: return a * (PI / 180.0);
    case 10u: return a * (180.0 / PI);
    case 11u: return min(a, b);
    case 12u: return max(a, b);
    case 13u: return a < b ? 1.0 : 0.0;
    case 14u: return a > b ? 1.0 : 0.0;
    case 15u: return floor(a + 0.5);
    case 16u: return floor(a);
    case 17u: return ceil(a);
    case 18u: return a - floor(a);
    case 19u: return b != 0.0 ? cfmod(a, b) : 0.0;
    case 20u: return modFloor(a, b);
    case 21u: return trunc(a);
    case 22u: return floor(nzdiv(a, b)) * b;
    case 23u: return wrapF(a, b, c);
    case 24u: return pingpongF(a, b);
    case 25u: return sin(a);
    case 26u: return cos(a);
    case 27u: return tan(a);
    case 28u: return sinh(a);
    case 29u: return cosh(a);
    case 30u: return abs(a) > 20.0 ? sign(a) : tanh(a);
    case 31u: return asin(clamp(a, -1.0, 1.0));
    case 32u: return acos(clamp(a, -1.0, 1.0));
    case 33u: return atan(a);
    case 34u: return atan2c(a, b);
    case 35u: return sign(a);
    case 36u: return exp(a);
    case 37u: return (a == b || abs(a - b) <= max(c, FLT_EPS)) ? 1.0 : 0.0;
    case 38u: return a * b + c;
    case 39u: return smoothMin(a, b, c);
    case 40u: return -smoothMin(-a, -b, c);
    // boolean math (inputs are 0/1 floats, > 0 is true)
    case 64u: return (a > 0.0 && b > 0.0) ? 1.0 : 0.0;
    case 65u: return (a > 0.0 || b > 0.0) ? 1.0 : 0.0;
    case 66u: return a > 0.0 ? 0.0 : 1.0;
    case 67u: return (a > 0.0 && b > 0.0) ? 0.0 : 1.0;
    case 68u: return (a > 0.0 || b > 0.0) ? 0.0 : 1.0;
    case 69u: return ((a > 0.0) == (b > 0.0)) ? 1.0 : 0.0;
    case 70u: return ((a > 0.0) != (b > 0.0)) ? 1.0 : 0.0;
    case 71u: return (a <= 0.0 || b > 0.0) ? 1.0 : 0.0;
    case 72u: return (a > 0.0 && b <= 0.0) ? 1.0 : 0.0;
    }
    return 0.0;
}
vec3 nsafeNorm(vec3 v) { float l = length(v); return l != 0.0 ? v / l : v; }
// integer math on rounded values; exact up to 2^24, which is all a float register can hold
// operation numbers: order of INT_OPS in addon/tambora/vm.py
float nimath(uint op, int a, int b, int c) {
    int q; [[branch]] switch (op) {
    case 0u: return float(a + b);
    case 1u: return float(a - b);
    case 2u: return float(a * b);
    case 3u: return b == 0 ? 0.0 : float(a / b);
    case 4u: return float(a * b + c);
    case 5u: return float(abs(a));
    case 6u: return float(-a);
    case 7u: { if (b < 0) return a == 1 ? 1.0 : a == -1 ? ((b & 1) != 0 ? -1.0 : 1.0) : 0.0; q = 1; for (int i = 0; i < min(b, 31); i++) q *= a; return float(q); }
    case 8u: return float(min(a, b));
    case 9u: return float(max(a, b));
    case 10u: return float(sign(a));
    case 11u: { if (b == 0) return 0.0; q = a / b; if (a % b != 0 && ((a < 0) != (b < 0))) q--; return float(q); }
    case 12u: { if (b == 0) return 0.0; q = a / b; if (a % b != 0 && ((a < 0) == (b < 0))) q++; return float(q); }
    case 13u: { if (b == 0) return 0.0; q = (2 * abs(a) + abs(b)) / (2 * abs(b)); return float(((a < 0) != (b < 0)) ? -q : q); }
    case 14u: return b == 0 ? 0.0 : float(a - (a / b) * b);
    case 15u: { if (b == 0) return 0.0; q = a - (a / b) * b; if (q != 0 && ((q < 0) != (b < 0))) q += b; return float(q); }
    case 16u: { a = abs(a); b = abs(b); for (int i = 0; i < 48 && b != 0; i++) { q = a % b; a = b; b = q; } return float(a); }
    case 17u: { int x = abs(a), y = abs(b); if (x == 0 || y == 0) return 0.0; for (int i = 0; i < 48 && y != 0; i++) { q = x % y; x = y; y = q; } return float(abs(a) / x * abs(b)); }
    }
    return 0.0;
}
// mode = vector math operation; scalar results come back in .x
vec3 nvmath(uint op, vec3 a, vec3 b, vec3 c, float s) {
    [[branch]] switch (op) {
    case 0u: return a + b;
    case 1u: return a - b;
    case 2u: return a * b;
    case 3u: return nzdiv3(a, b);
    case 4u: return cross(a, b);
    case 5u: { float l = dot(b, b); return l != 0.0 ? dot(a, b) / l * b : vec3(0); }
    case 6u: { vec3 n = nsafeNorm(b); return a - 2.0 * n * dot(a, n); }
    case 7u: return vec3(dot(a, b));
    case 8u: return vec3(distance(a, b));
    case 9u: return vec3(length(a));
    case 10u: return a * s;
    case 11u: return nsafeNorm(a);
    case 12u: return floor(nzdiv3(a, b)) * b;
    case 13u: return floor(a);
    case 14u: return ceil(a);
    case 15u: return vec3(b.x != 0.0 ? cfmod(a.x, b.x) : 0.0, b.y != 0.0 ? cfmod(a.y, b.y) : 0.0, b.z != 0.0 ? cfmod(a.z, b.z) : 0.0);
    case 16u: return a - floor(a);
    case 17u: return abs(a);
    case 18u: return min(a, b);
    case 19u: return max(a, b);
    case 20u: return vec3(wrapF(a.x, b.x, c.x), wrapF(a.y, b.y, c.y), wrapF(a.z, b.z, c.z));
    case 21u: return sin(a);
    case 22u: return cos(a);
    case 23u: return tan(a);
    case 24u: { vec3 n = nsafeNorm(b); float d = dot(n, a), k = 1.0 - s * s * (1.0 - d * d); return k < 0.0 ? vec3(0) : s * a - (s * d + sqrt(k)) * n; }
    case 25u: return dot(c, b) < 0.0 ? a : -a;
    case 26u: return a * b + c;
    case 27u: return vec3(safePow(a.x, b.x), safePow(a.y, b.y), safePow(a.z, b.z));
    case 28u: return sign(a);
    case 29u: return floor(a + 0.5);
    }
    return vec3(0);
}
// ---- colour ----
vec3 rgb2hsv(vec3 c) {
    float mx = maxc(c), mn = minc(c), d = mx - mn, h = 0.0, s = mx != 0.0 ? d / mx : 0.0;
    if (s != 0.0) {
        vec3 k = (vec3(mx) - c) / d;
        h = c.x == mx ? k.z - k.y : c.y == mx ? 2.0 + k.x - k.z : 4.0 + k.y - k.x;
        h /= 6.0; if (h < 0.0) h += 1.0;
    }
    return vec3(h, s, mx);
}
vec3 hsv2rgb(vec3 c) {
    if (c.y == 0.0) return vec3(c.z);
    float h = c.x == 1.0 ? 0.0 : c.x * 6.0, i = floor(h), f = h - i, v = c.z, p = v * (1.0 - c.y), q = v * (1.0 - c.y * f), t = v * (1.0 - c.y * (1.0 - f));
    return i == 0.0 ? vec3(v, t, p) : i == 1.0 ? vec3(q, v, p) : i == 2.0 ? vec3(p, v, t) : i == 3.0 ? vec3(p, q, v) : i == 4.0 ? vec3(t, p, v) : vec3(v, p, q);
}
vec3 rgb2hsl(vec3 c) {
    float mx = maxc(c), mn = minc(c), l = min(1.0, (mx + mn) / 2.0), h = 0.0, s = 0.0, d = mx - mn;
    if (mx != mn) {
        s = l > 0.5 ? d / (2.0 - mx - mn) : d / (mx + mn);
        h = mx == c.x ? (c.y - c.z) / d + (c.y < c.z ? 6.0 : 0.0) : mx == c.y ? (c.z - c.x) / d + 2.0 : (c.x - c.y) / d + 4.0;
    }
    return vec3(h / 6.0, s, l);
}
vec3 hsl2rgb(vec3 c) {
    vec3 n = clamp(vec3(abs(c.x * 6.0 - 3.0) - 1.0, 2.0 - abs(c.x * 6.0 - 2.0), 2.0 - abs(c.x * 6.0 - 4.0)), vec3(0), vec3(1));
    return (n - 0.5) * ((1.0 - abs(2.0 * c.z - 1.0)) * c.y) + c.z;
}
float mixOverlay1(float t, float a, float b) { return a < 0.5 ? a * (1.0 - t + 2.0 * t * b) : 1.0 - (1.0 - t + 2.0 * t * (1.0 - b)) * (1.0 - a); }
float mixDodge1(float t, float a, float b) { if (a == 0.0) return a; float k = 1.0 - t * b; return k <= 0.0 ? 1.0 : min(a / k, 1.0); }
float mixBurn1(float t, float a, float b) { float k = 1.0 - t + t * b; return k <= 0.0 ? 0.0 : clamp(1.0 - (1.0 - a) / k, 0.0, 1.0); }
vec3 nmix(uint type, float t, vec3 a, vec3 b) { // t already clamped by the caller where Cycles does
    float tm = 1.0 - t; vec3 h, k;
    [[branch]] switch (type) {
    case 0u: return tm * a + t * b;
    case 1u: return a + t * b;
    case 2u: return a * (tm + t * b);
    case 3u: return a - t * b;
    case 4u: return 1.0 - (tm + t * (1.0 - b)) * (1.0 - a);
    case 5u: return vec3(b.x != 0.0 ? tm * a.x + t * a.x / b.x : a.x, b.y != 0.0 ? tm * a.y + t * a.y / b.y : a.y, b.z != 0.0 ? tm * a.z + t * a.z / b.z : a.z);
    case 6u: return mix(a, abs(a - b), t);
    case 7u: return mix(a, min(a, b), t);
    case 8u: return mix(a, max(a, b), t);
    case 9u: return vec3(mixOverlay1(t, a.x, b.x), mixOverlay1(t, a.y, b.y), mixOverlay1(t, a.z, b.z));
    case 10u: return vec3(mixDodge1(t, a.x, b.x), mixDodge1(t, a.y, b.y), mixDodge1(t, a.z, b.z));
    case 11u: return vec3(mixBurn1(t, a.x, b.x), mixBurn1(t, a.y, b.y), mixBurn1(t, a.z, b.z));
    case 12u: h = rgb2hsv(b); if (h.y == 0.0) return a; k = rgb2hsv(a); return mix(a, hsv2rgb(vec3(h.x, k.yz)), t);
    case 13u: k = rgb2hsv(a); if (k.y == 0.0) return a; h = rgb2hsv(b); k.y = tm * k.y + t * h.y; return hsv2rgb(k);
    case 14u: k = rgb2hsv(a); h = rgb2hsv(b); k.z = tm * k.z + t * h.z; return hsv2rgb(k);
    case 15u: h = rgb2hsv(b); if (h.y == 0.0) return a; k = rgb2hsv(a); return mix(a, hsv2rgb(vec3(h.xy, k.z)), t);
    case 16u: h = 1.0 - (1.0 - b) * (1.0 - a); return tm * a + t * ((1.0 - a) * b * a + a * h);
    case 17u: return a + t * (2.0 * b - 1.0);
    case 18u: return max(mix(a, a + b - 2.0 * a * b, t), vec3(0));
    }
    return a;
}
vec3 nhsv(vec3 c, float hue, float sat, float val, float fac) {
    vec3 h = rgb2hsv(c); h.x = fract(h.x + hue + 0.5); h.y = clamp(h.y * sat, 0.0, 1.0); h.z *= val;
    h = hsv2rgb(h); return max(fac * h + (1.0 - fac) * c, vec3(0));
}
vec3 ngamma(vec3 c, float g) { if (g == 0.0) return vec3(1); return vec3(c.x > 0.0 ? pow(c.x, g) : c.x, c.y > 0.0 ? pow(c.y, g) : c.y, c.z > 0.0 ? pow(c.z, g) : c.z); }
// ---- mapping ----
mat3 eulerXYZ(vec3 e) { // rows as in util/transform.h euler_to_transform; returned so that M * v rotates v
    vec3 c = cos(e), s = sin(e);
    return mat3(c.y * c.z, c.y * s.z, -s.y,
                s.x * s.y * c.z - c.x * s.z, s.x * s.y * s.z + c.x * c.z, s.x * c.y,
                c.x * s.y * c.z + s.x * s.z, c.x * s.y * s.z - s.x * c.z, c.x * c.y);
}
vec3 nmapping(uint type, vec3 v, vec3 loc, vec3 rot, vec3 scl) {
    mat3 m = all(equal(rot, vec3(0))) ? mat3(1) : eulerXYZ(rot);
    if (type == 0u) return m * (v * scl) + loc;
    if (type == 1u) return nzdiv3((v - loc) * m, scl);
    if (type == 2u) return m * (v * scl);
    return nsafeNorm(m * nzdiv3(v, scl));
}
vec3 rotAxis(vec3 p, vec3 ax, float a) { float c = cos(a), s = sin(a); return p * c + cross(ax, p) * s + ax * dot(ax, p) * (1.0 - c); }
vec3 nvrotate(uint type, bool inv, vec3 v, vec3 ctr, vec3 axis, float angle, vec3 eul) {
    if (type == 4u) { mat3 m = eulerXYZ(eul); return (inv ? (v - ctr) * m : m * (v - ctr)) + ctr; }
    vec3 ax = type == 1u ? vec3(1, 0, 0) : type == 2u ? vec3(0, 1, 0) : type == 3u ? vec3(0, 0, 1) : axis;
    float l = length(ax); if (l == 0.0) return v;
    return rotAxis(v - ctr, ax / l, inv ? -angle : angle) + ctr;
}
float smooth01(float x) { x = clamp(x, 0.0, 1.0); return x * x * (3.0 - 2.0 * x); }
float smoother01(float x) { x = clamp(x, 0.0, 1.0); return x * x * x * (x * (x * 6.0 - 15.0) + 10.0); }
float edgeT(float a, float b, float v) { return a != b ? (v - a) / (b - a) : 0.0; }
float nmapRange1(uint type, float v, float a, float b, float c, float d, float steps) { // scalar node
    if (a == b) return 0.0;
    float f = (v - a) / (b - a);
    if (type == 1u) f = steps > 0.0 ? floor(f * (steps + 1.0)) / steps : 0.0;
    else if (type == 2u) f = a > b ? 1.0 - smooth01(edgeT(b, a, v)) : smooth01(edgeT(a, b, v));
    else if (type == 3u) f = a > b ? 1.0 - smoother01(edgeT(b, a, v)) : smoother01(edgeT(a, b, v));
    return c + f * (d - c);
}
float nmapRange3(uint type, float v, float a, float b, float c, float d, float steps) { // vector node, per component
    float f = nzdiv(v - a, b - a);
    if (type == 1u) f = steps > 0.0 ? floor(f * (steps + 1.0)) / steps : 0.0; else if (type == 2u) f = smooth01(f); else if (type == 3u) f = smoother01(f);
    return c + f * (d - c);
}
#endif
