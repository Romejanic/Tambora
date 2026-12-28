#include "core/mp4.h"
#include "core/gpu.h"
#ifdef _WIN32
#include "core/win_paths.h"
#endif
#include <algorithm>
#include <cstring>
#include <initializer_list>
namespace tb {
namespace {
constexpr uint32_t kMovieScale = 90000, kAacFrame = 1024, kAacDelay = 1024; // the encoder Blender uses puts one empty packet in front: an edit list skips it
std::FILE* openFile(const std::string& p, bool write) {
#ifdef _WIN32
    return _wfopen(win::wide(p).c_str(), write ? L"wb" : L"rb");
#else
    return std::fopen(p.c_str(), write ? "wb" : "rb");
#endif
}
struct Out : std::vector<uint8_t> { // big endian numbers and nested boxes
    Out& n(uint64_t v, int bytes) { while (bytes--) push_back(uint8_t(v >> (8 * bytes))); return *this; }
    Out& u32(std::initializer_list<uint32_t> v) { for (uint32_t x : v) n(x, 4); return *this; }
    Out& u16(std::initializer_list<uint32_t> v) { for (uint32_t x : v) n(x, 2); return *this; }
    Out& u8(std::initializer_list<uint32_t> v) { for (uint32_t x : v) push_back((uint8_t)x); return *this; }
    Out& str(const char* s) { insert(end(), s, s + std::strlen(s)); return *this; }
    Out& add(const std::vector<uint8_t>& v) { insert(end(), v.begin(), v.end()); return *this; }
    template <class F> Out& box(const char* type, F&& f) { const size_t at = size(); n(0, 4).str(type); f(); const uint32_t s = uint32_t(size() - at); for (int i = 0; i < 4; i++) (*this)[at + i] = uint8_t(s >> (24 - 8 * i)); return *this; }
    template <class F> Out& full(const char* type, uint32_t versionFlags, F&& f) { return box(type, [&] { n(versionFlags, 4); f(); }); }
    Out& matrix() { return u32({65536, 0, 0, 0, 65536, 0, 0, 0, 1u << 30}); }
};
} // namespace

std::vector<std::pair<const uint8_t*, size_t>> nalUnits(const uint8_t* p, size_t n) {
    std::vector<std::pair<const uint8_t*, size_t>> r; const uint8_t *e = p + n, *start = nullptr;
    const auto close = [&](const uint8_t* to) { if (!start) return; while (to > start && !to[-1]) to--; if (to > start) r.push_back({start, size_t(to - start)}); };
    for (const uint8_t* q = p; q + 3 <= e;) { q = (const uint8_t*)std::memchr(q, 1, size_t(e - q)); if (!q) break; if (q - p >= 2 && !q[-1] && !q[-2]) { close(q - 2); start = q + 1; } q++; }
    close(e); return r;
}

void Mp4::put(const void* p, size_t n) { if (n && std::fwrite(p, 1, n, f_) != n) throw Error(Err::Generic, "cannot write the video file: is the disk full?"); pos_ += n; }

Mp4::Mp4(const std::string& path, uint32_t w, uint32_t h, uint32_t num, uint32_t den, std::vector<uint8_t> sps, std::vector<uint8_t> pps, const std::string& sound)
    : w_(w), h_(h), num_(num), den_(den), sps_(std::move(sps)), pps_(std::move(pps)) {
    if (sps_.size() < 4 || pps_.empty() || !num || !den) throw Error(Err::BadArgument, "the video has no parameter sets or no frame rate");
    if (!sound.empty()) {
        std::FILE* s = openFile(sound, false); if (!s) throw Error(Err::Generic, "cannot read the sound file " + sound);
        uint8_t part[65536]; for (size_t n; (n = std::fread(part, 1, sizeof part, s)) > 0;) adts_.insert(adts_.end(), part, part + n); std::fclose(s);
        static const uint32_t rates[13] = {96000, 88200, 64000, 48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000, 7350};
        if (adts_.size() >= 7 && adts_[0] == 255 && (adts_[1] & 0xf6) == 0xf0) {
            const uint32_t profile = (adts_[2] >> 6) + 1, r = adts_[2] >> 2 & 15; channels_ = (adts_[2] & 1) << 2 | adts_[3] >> 6; if (r < 13) rate_ = rates[r]; config_ = uint16_t(profile << 11 | r << 7 | channels_ << 3);
        }
        if (!rate_ || !channels_) throw Error(Err::BadArgument, "the sound file is not AAC in ADTS frames");
        if (channels_ == 7) channels_ = 8;
    }
    f_ = openFile(path, true); if (!f_) throw Error(Err::Generic, "cannot write the video file " + path);
    Out o; o.box("ftyp", [&] { o.str("isom").u32({512}).str("isomiso2avc1mp41"); }); mdat_ = o.size(); o.u32({1}).str("mdat").n(0, 8); // its size is filled in at the end
    try { put(o.data(), o.size()); } catch (...) { std::fclose(f_); f_ = nullptr; throw; }
}
Mp4::~Mp4() { try { finish(); } catch (const std::exception& e) { logf("video file: %s", e.what()); } if (f_) std::fclose(f_); }

void Mp4::sound(bool all) { // the packets that belong to the pictures written so far, as one chunk
    if (!rate_) return;
    const uint64_t until = (uint64_t(frames()) * den_ * rate_ / num_ + kAacDelay + (all ? kAacFrame - 1 : 0)) / kAacFrame; uint32_t n = 0; const uint64_t at = pos_;
    while (audio_.sizes.size() < until && adtsPos_ + 7 <= adts_.size() && adts_[adtsPos_] == 255) {
        const uint8_t* a = &adts_[adtsPos_]; const size_t len = (a[3] & 3u) << 11 | a[4] << 3 | a[5] >> 5, head = a[1] & 1 ? 7 : 9; if (len <= head || adtsPos_ + len > adts_.size()) break;
        put(a + head, len - head); audio_.sizes.push_back(uint32_t(len - head)); adtsPos_ += len; n++;
    }
    if (n) { audio_.at.push_back(at); audio_.count.push_back(n); newChunk_ = true; }
}

void Mp4::frame(const uint8_t* p, size_t bytes, bool key) {
    if (!f_) throw Error(Err::BadArgument, "the video file is closed");
    if (key && frames()) sound(false); // about once a second
    nal_.clear();
    for (auto [q, n] : nalUnits(p, bytes)) { const int t = q[0] & 31; if (t < 1 || t > 5) continue; for (int i = 3; i >= 0; i--) nal_.push_back(uint8_t(n >> (8 * i))); nal_.insert(nal_.end(), q, q + n); } // the parameter sets are in the header
    if (nal_.empty()) throw Error(Err::Generic, "the video encoder returned an empty picture");
    if (newChunk_ || key) { video_.at.push_back(pos_); video_.count.push_back(0); newChunk_ = false; }
    put(nal_.data(), nal_.size()); video_.sizes.push_back((uint32_t)nal_.size()); video_.count.back()++; if (key) video_.keys.push_back(frames());
}

void Mp4::finish() {
    if (!f_) return;
    struct Close { std::FILE*& f; ~Close() { if (f) std::fclose(f); f = nullptr; } } close{f_};
    if (frames()) sound(true);
    const uint64_t end = pos_; const uint32_t n = frames(), an = (uint32_t)audio_.sizes.size(); const auto movie = [&](uint64_t v, uint64_t scale) { return uint32_t(v * kMovieScale / scale); };
    const uint32_t vd = movie(uint64_t(n) * den_, num_), ad = rate_ && an ? std::min(vd, movie(uint64_t(an) * kAacFrame - std::min<uint64_t>(kAacDelay, uint64_t(an) * kAacFrame), rate_)) : 0; Out o;
    const auto track = [&](uint32_t id, const Track& t, uint32_t scale, uint32_t delta, uint32_t shown, uint32_t skip, bool video, auto&& entry) {
        const uint32_t count = (uint32_t)t.sizes.size();
        o.box("trak", [&] {
            o.full("tkhd", 3, [&] { o.u32({0, 0, id, 0, shown, 0, 0}).u16({0, 0, video ? 0u : 256u, 0}).matrix().u32({video ? w_ << 16 : 0, video ? h_ << 16 : 0}); });
            if (skip) o.box("edts", [&] { o.full("elst", 0, [&] { o.u32({1, shown, skip, 65536}); }); });
            o.box("mdia", [&] {
                o.full("mdhd", 0, [&] { o.u32({0, 0, scale, count * delta}).u16({0x55c4, 0}); });
                o.full("hdlr", 0, [&] { o.u32({0}).str(video ? "vide" : "soun").u32({0, 0, 0}).str("Tambora").u8({0}); });
                o.box("minf", [&] {
                    if (video) o.full("vmhd", 1, [&] { o.u32({0, 0}); }); else o.full("smhd", 0, [&] { o.u32({0}); });
                    o.box("dinf", [&] { o.full("dref", 0, [&] { o.u32({1}).full("url ", 1, [] {}); }); });
                    o.box("stbl", [&] {
                        o.full("stsd", 0, [&] { o.u32({1}); entry(); });
                        o.full("stts", 0, [&] { o.u32({1, count, delta}); });
                        if (video) o.full("stss", 0, [&] { o.u32({(uint32_t)t.keys.size()}); for (uint32_t k : t.keys) o.u32({k}); });
                        o.full("stsc", 0, [&] { o.u32({(uint32_t)t.at.size()}); for (uint32_t i = 0; i < t.at.size(); i++) o.u32({i + 1, t.count[i], 1}); });
                        o.full("stsz", 0, [&] { o.u32({0, count}); for (uint32_t s : t.sizes) o.u32({s}); });
                        o.full("co64", 0, [&] { o.u32({(uint32_t)t.at.size()}); for (uint64_t a : t.at) o.n(a, 8); });
                    });
                });
            });
        });
    };
    o.box("moov", [&] {
        o.full("mvhd", 0, [&] { o.u32({0, 0, kMovieScale, vd, 65536}).u16({256, 0}).u32({0, 0}).matrix().u32({0, 0, 0, 0, 0, 0, 3}); });
        if (n) track(1, video_, num_, den_, vd, 0, true, [&] {
            o.box("avc1", [&] {
                o.u16({0, 0, 0, 1}).u32({0, 0, 0, 0}).u16({w_, h_}).u32({72u << 16, 72u << 16, 0}).u16({1}); o.insert(o.end(), 32, 0); o.u16({24, 0xffff});
                o.box("avcC", [&] { o.u8({1, sps_[1], sps_[2], sps_[3], 0xff, 0xe1}).u16({(uint32_t)sps_.size()}).add(sps_).u8({1}).u16({(uint32_t)pps_.size()}).add(pps_).u8({0xfd, 0xf8, 0xf8, 0}); });
                o.box("colr", [&] { o.str("nclx").u16({1, 1, 1}).u8({0}); }); // BT.709, limited range
            });
        });
        if (an) track(2, audio_, rate_, kAacFrame, ad, kAacDelay, false, [&] {
            o.box("mp4a", [&] {
                o.u16({0, 0, 0, 1}).u32({0, 0}).u16({channels_, 16, 0, 0}).u32({rate_ << 16});
                o.full("esds", 0, [&] { o.u8({3, 25}).u16({2}).u8({0, 4, 17, 0x40, 0x15, 0, 0, 0}).u32({0, 0}).u8({5, 2}).u16({config_}).u8({6, 1, 2}); });
            });
        });
    });
    put(o.data(), o.size()); Out s; s.n(end - mdat_, 8);
    if (std::fseek(f_, long(mdat_ + 8), SEEK_SET) || std::fwrite(s.data(), 1, 8, f_) != 8 || std::fflush(f_)) throw Error(Err::Generic, "cannot finish the video file: is the disk full?");
}
} // namespace tb
