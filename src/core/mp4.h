// A small MP4 writer: one H.264 track, optionally one AAC track, written while the pictures come in. Written for this project after ISO/IEC 14496-12, -14 and -15; no code copied.
#pragma once
#include <cstdint>
#include <cstdio>
#include <string>
#include <vector>
namespace tb {
class Mp4 {
public:
    // sps, pps: NAL units without start codes. sound: path of an ADTS file (AAC), or empty. Throws Error if a file cannot be opened or the disk is full.
    Mp4(const std::string& path, uint32_t w, uint32_t h, uint32_t fpsNum, uint32_t fpsDen, std::vector<uint8_t> sps, std::vector<uint8_t> pps, const std::string& sound);
    ~Mp4(); // finishes the file if nobody did
    Mp4(const Mp4&) = delete; Mp4& operator=(const Mp4&) = delete;
    void frame(const uint8_t* annexB, size_t bytes, bool key);
    void finish(); // a playable file, whatever number of frames there is
    uint32_t frames() const { return (uint32_t)video_.sizes.size(); }
private:
    struct Track { std::vector<uint32_t> sizes, keys; std::vector<uint64_t> at; std::vector<uint32_t> count; }; // at, count: file offset and samples of each chunk
    void put(const void* p, size_t n); void sound(bool all);
    std::FILE* f_ = nullptr; uint64_t pos_ = 0, mdat_ = 0; uint32_t w_, h_, num_, den_; std::vector<uint8_t> sps_, pps_, adts_, nal_; size_t adtsPos_ = 0; uint32_t rate_ = 0, channels_ = 0; uint16_t config_ = 0;
    Track video_, audio_; bool newChunk_ = true;
};
std::vector<std::pair<const uint8_t*, size_t>> nalUnits(const uint8_t* p, size_t n); // of an Annex B stream, without start codes
} // namespace tb
