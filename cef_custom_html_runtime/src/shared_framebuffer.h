#pragma once

#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <iostream>
#include <limits>
#include <string>

#ifdef _WIN32
#include <windows.h>
#else
#include <fcntl.h>
#include <unistd.h>
#include <sys/mman.h>
#endif

namespace crs_frame {

constexpr uint32_t kMagic = 0x46535243u;  // "CRSF" little-endian.
constexpr uint32_t kVersion = 2;
constexpr uint32_t kFormatBGRA8Premultiplied = 1;
constexpr size_t kHeaderBytes = 64;

struct alignas(64) FrameHeader {
  uint32_t magic;
  uint32_t version;
  uint32_t width;
  uint32_t height;
  uint32_t stride;
  uint32_t format;
  uint64_t sequence;
  uint64_t paint_time_ns;
  uint8_t reserved[24];
};

static_assert(sizeof(FrameHeader) == kHeaderBytes,
              "FrameHeader must remain 64 bytes");
static_assert(std::atomic_ref<uint64_t>::is_always_lock_free,
              "The shared framebuffer requires lock-free 64-bit publication");

inline void Store(uint64_t& value, uint64_t next) {
  std::atomic_ref<uint64_t>(value).store(next, std::memory_order_release);
}

inline uint64_t Load(uint64_t& value,
                     std::memory_order order = std::memory_order_acquire) {
  return std::atomic_ref<uint64_t>(value).load(order);
}

inline uint64_t NowNs() {
  return static_cast<uint64_t>(
      std::chrono::duration_cast<std::chrono::nanoseconds>(
          std::chrono::steady_clock::now().time_since_epoch()).count());
}

class SharedFrameBuffer {
 public:
  SharedFrameBuffer() = default;
  SharedFrameBuffer(const SharedFrameBuffer&) = delete;
  SharedFrameBuffer& operator=(const SharedFrameBuffer&) = delete;
  ~SharedFrameBuffer() { Close(); }

  bool Open(const std::string& path, int width, int height) {
    Close();

    if (width <= 0 || height <= 0 ||
        width > std::numeric_limits<int>::max() / 4 ||
        static_cast<size_t>(height) >
            (std::numeric_limits<size_t>::max() - kHeaderBytes) /
                (static_cast<size_t>(width) * 4)) {
      std::cerr << "[CEF OSR] invalid frame size\n";
      return false;
    }

    width_ = width;
    height_ = height;
    stride_ = width_ * 4;
    bytes_ = kHeaderBytes + static_cast<size_t>(stride_) * height_;

#ifdef _WIN32
    const int length = MultiByteToWideChar(
        CP_UTF8, MB_ERR_INVALID_CHARS, path.c_str(), -1, nullptr, 0);
    if (!length) return false;
    std::wstring wide_path(static_cast<size_t>(length), L'\0');
    if (!MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, path.c_str(), -1,
                             wide_path.data(), length)) return false;
    file_ = CreateFileW(wide_path.c_str(), GENERIC_READ | GENERIC_WRITE,
                        FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                        nullptr, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (file_ == INVALID_HANDLE_VALUE) {
      std::cerr << "[CEF OSR] CreateFileW failed: " << GetLastError() << '\n';
      Close();
      return false;
    }
    LARGE_INTEGER size;
    size.QuadPart = static_cast<LONGLONG>(bytes_);
    if (!SetFilePointerEx(file_, size, nullptr, FILE_BEGIN) || !SetEndOfFile(file_)) {
      Close();
      return false;
    }
    mapping_ = CreateFileMappingW(file_, nullptr, PAGE_READWRITE, 0, 0, nullptr);
    if (!mapping_) {
      Close();
      return false;
    }
    map_ = MapViewOfFile(mapping_, FILE_MAP_WRITE, 0, 0, bytes_);
    if (!map_) {
      Close();
      return false;
    }
#else
    fd_ = ::open(path.c_str(), O_RDWR | O_CREAT | O_TRUNC, 0600);
    if (fd_ < 0) {
      perror("open framebuffer");
      return false;
    }

    if (ftruncate(fd_, static_cast<off_t>(bytes_)) != 0) {
      perror("ftruncate framebuffer");
      Close();
      return false;
    }

    map_ = mmap(nullptr, bytes_, PROT_READ | PROT_WRITE, MAP_SHARED, fd_, 0);
    if (map_ == MAP_FAILED) {
      map_ = nullptr;
      perror("mmap framebuffer");
      Close();
      return false;
    }
#endif

    std::memset(map_, 0, bytes_);
    header_ = reinterpret_cast<FrameHeader*>(map_);
    pixels_ = reinterpret_cast<uint8_t*>(map_) + kHeaderBytes;

    header_->magic = kMagic;
    header_->version = kVersion;
    header_->width = static_cast<uint32_t>(width_);
    header_->height = static_cast<uint32_t>(height_);
    header_->stride = static_cast<uint32_t>(stride_);
    header_->format = kFormatBGRA8Premultiplied;
    Store(header_->sequence, 0);
    Store(header_->paint_time_ns, 0);

    return true;
  }

  void Write(const void* buffer, int width, int height) {
    if (!map_ || !header_ || !pixels_) {
      return;
    }
    if (width != width_ || height != height_) {
      return;
    }

    // Seqlock-style publication:
    //   odd sequence  = producer is writing
    //   even sequence = complete frame ready for readers
    //
    // This prevents Qt from accepting a buffer while CEF is halfway through
    // writing the next OSR frame.
    uint64_t current = Load(header_->sequence, std::memory_order_relaxed);
    if (current & 1ull) {
      ++current;
    }

    const uint64_t writing_sequence = current + 1ull;
    const uint64_t ready_sequence = current + 2ull;

    Store(header_->sequence, writing_sequence);

    const size_t pixel_bytes = static_cast<size_t>(stride_) * height_;
    std::memcpy(pixels_, buffer, pixel_bytes);

    Store(header_->paint_time_ns, NowNs());
    Store(header_->sequence, ready_sequence);
  }

  uint64_t sequence() const {
    return header_ ? Load(header_->sequence) : 0ull;
  }

  void Close() {
    header_ = nullptr;
    pixels_ = nullptr;

#ifdef _WIN32
    if (map_) {
      UnmapViewOfFile(map_);
      map_ = nullptr;
    }
    if (mapping_) {
      CloseHandle(mapping_);
      mapping_ = nullptr;
    }
    if (file_ != INVALID_HANDLE_VALUE) {
      CloseHandle(file_);
      file_ = INVALID_HANDLE_VALUE;
    }
#else
    if (map_) {
      munmap(map_, bytes_);
      map_ = nullptr;
    }
    if (fd_ >= 0) {
      close(fd_);
      fd_ = -1;
    }
#endif

    bytes_ = 0;
    width_ = 0;
    height_ = 0;
    stride_ = 0;
  }

 private:
#ifdef _WIN32
  HANDLE file_ = INVALID_HANDLE_VALUE;
  HANDLE mapping_ = nullptr;
#else
  int fd_ = -1;
#endif
  void* map_ = nullptr;
  size_t bytes_ = 0;
  int width_ = 0;
  int height_ = 0;
  int stride_ = 0;
  FrameHeader* header_ = nullptr;
  uint8_t* pixels_ = nullptr;
};

}  // namespace crs_frame
