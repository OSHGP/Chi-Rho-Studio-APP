#pragma once
#include <algorithm>
#include <atomic>
#include <bit>
#include <charconv>
#include <condition_variable>
#include <cstdint>
#include <cstring>
#include <deque>
#include <iostream>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#ifdef _WIN32
#include <winsock2.h>
#include <ws2tcpip.h>
using AudioSocket = SOCKET;
constexpr AudioSocket kInvalidAudioSocket = INVALID_SOCKET;
#else
#include <arpa/inet.h>
#include <sys/socket.h>
#include <unistd.h>
using AudioSocket = int;
constexpr AudioSocket kInvalidAudioSocket = -1;
#endif

namespace crs_audio {
static_assert(std::endian::native == std::endian::little,
              "Prototype PCM float format requires little endian");
constexpr size_t kMaxFrames = 2048;
constexpr size_t kMaxQueuedPackets = 24;
enum PacketType : uint16_t { Start = 1, Pcm = 2, Stop = 3, Error = 4 };

inline bool ParsePort(const char* text, int& port) {
  port = 0;
  if (!text) return false;
  const size_t length = std::strlen(text);
  if (length < 1 || length > 5) return false;
  int parsed = 0;
  const auto result = std::from_chars(text, text + length, parsed);
  if (result.ec != std::errc{} || result.ptr != text + length ||
      parsed < 1 || parsed > 65535) return false;
  port = parsed;
  return true;
}

struct Packet {
  uint16_t type = 0;
  uint32_t generation = 0;
  uint32_t frames = 0;
  uint64_t sequence = 0;
  uint64_t pts = 0;
  std::vector<uint8_t> payload;
};

inline Packet MakePcm(uint32_t generation, const float** data, int frames,
                      int64_t pts) {
  Packet p;
  p.type = Pcm;
  p.generation = generation;
  p.frames = static_cast<uint32_t>(frames);
  p.pts = static_cast<uint64_t>(pts);
  if (!data || !data[0] || !data[1] || frames <= 0 ||
      frames > static_cast<int>(kMaxFrames)) return {};
  p.payload.resize(static_cast<size_t>(frames) * 2 * sizeof(float));
  for (int frame = 0; frame < frames; ++frame) {
    std::memcpy(p.payload.data() + static_cast<size_t>(frame) * 8,
                &data[0][frame], 4);
    std::memcpy(p.payload.data() + static_cast<size_t>(frame) * 8 + 4,
                &data[1][frame], 4);
  }
  return p;
}

inline std::vector<uint8_t> Encode(const Packet& p, uint64_t dropped) {
  std::vector<uint8_t> bytes(56 + p.payload.size(), 0);
  std::memcpy(bytes.data(), "CRSA", 4);
  auto put = [&](size_t at, const auto value) {
    std::memcpy(bytes.data() + at, &value, sizeof(value));
  };
  put(4, uint16_t{1}); put(6, p.type);
  put(8, uint32_t{48000}); put(12, uint32_t{2});
  put(16, p.frames); put(20, static_cast<uint32_t>(p.payload.size()));
  put(24, p.generation); put(32, p.sequence); put(40, p.pts);
  put(48, dropped);
  std::copy(p.payload.begin(), p.payload.end(), bytes.begin() + 56);
  return bytes;
}

class PacketQueue {
 public:
  void Push(Packet packet) {
    if (!packet.type) return;
    std::lock_guard<std::mutex> lock(mutex_);
    if (closed_) return;
    packet.sequence = ++sequence_;
    if (queue_.size() >= kMaxQueuedPackets) {
      auto old = std::find_if(queue_.begin(), queue_.end(),
                             [](const Packet& p) { return p.type == Pcm; });
      if (old != queue_.end()) queue_.erase(old);
      else { ++dropped_; return; }
      ++dropped_;
    }
    queue_.push_back(std::move(packet));
    ready_.notify_one();
  }
  bool Take(Packet& packet) {
    std::unique_lock<std::mutex> lock(mutex_);
    ready_.wait(lock, [&] { return closed_ || !queue_.empty(); });
    if (closed_) return false;
    packet = std::move(queue_.front()); queue_.pop_front(); return true;
  }
  uint64_t Dropped() const {
    std::lock_guard<std::mutex> lock(mutex_); return dropped_;
  }
  size_t Size() const {
    std::lock_guard<std::mutex> lock(mutex_); return queue_.size();
  }
  void Close() {
    std::lock_guard<std::mutex> lock(mutex_); closed_ = true;
    queue_.clear(); ready_.notify_all();
  }
 private:
  mutable std::mutex mutex_;
  std::condition_variable ready_;
  std::deque<Packet> queue_;
  uint64_t sequence_ = 0, dropped_ = 0;
  bool closed_ = false;
};

// Only this worker performs socket I/O. CEF's audio callback copies a bounded
// packet into the queue; it never waits on the receiving process or the disk.
class Transport {
 public:
  Transport(int port, std::string token)
      : port_(port), token_(std::move(token)) {}
  ~Transport() {
    queue_.Close();
    AudioSocket socket = socket_.load();
    if (socket != kInvalidAudioSocket) {
#ifdef _WIN32
      shutdown(socket, SD_BOTH);
#else
      shutdown(socket, SHUT_RDWR);
#endif
    }
    if (thread_.joinable()) thread_.join();
  }
  void Begin() { thread_ = std::thread([this] { Run(); }); }
  void Push(Packet packet) { queue_.Push(std::move(packet)); }
 private:
  bool SendAll(const uint8_t* bytes, size_t count) {
    while (count) {
#ifdef _WIN32
      int sent = send(socket_.load(), reinterpret_cast<const char*>(bytes),
                      static_cast<int>(count), 0);
#else
      ssize_t sent = send(socket_.load(), bytes, count, MSG_NOSIGNAL);
#endif
      if (sent <= 0) return false;
      bytes += sent; count -= static_cast<size_t>(sent);
    }
    return true;
  }
  void Run() {
#ifdef _WIN32
    WSADATA wsa;
    if (WSAStartup(MAKEWORD(2, 2), &wsa)) return;
#endif
    AudioSocket socket = ::socket(AF_INET, SOCK_STREAM, 0);
    socket_.store(socket);
    bool ok = socket != kInvalidAudioSocket;
    if (ok) {
#ifdef _WIN32
      DWORD timeout = 200;
      setsockopt(socket, SOL_SOCKET, SO_SNDTIMEO,
                 reinterpret_cast<const char*>(&timeout), sizeof(timeout));
#else
      timeval timeout{0, 200000};
      setsockopt(socket, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof(timeout));
#endif
      sockaddr_in address{};
      address.sin_family = AF_INET;
      address.sin_port = htons(static_cast<uint16_t>(port_));
      address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
      ok = connect(socket, reinterpret_cast<sockaddr*>(&address), sizeof(address)) == 0;
    }
    if (ok) ok = SendAll(reinterpret_cast<const uint8_t*>(token_.data()), token_.size());
    if (ok) std::cout << "[CEF Audio] CAPTURE_CONNECTED" << std::endl;
    Packet packet;
    while (ok && queue_.Take(packet)) {
      auto bytes = Encode(packet, queue_.Dropped());
      ok = SendAll(bytes.data(), bytes.size());
    }
    if (!ok) std::cerr << "[CEF Audio] CAPTURE_DISCONNECTED; no direct-audio fallback" << std::endl;
    queue_.Close();
    socket_.store(kInvalidAudioSocket);
    if (socket != kInvalidAudioSocket) {
#ifdef _WIN32
      closesocket(socket);
#else
      close(socket);
#endif
    }
#ifdef _WIN32
    WSACleanup();
#endif
  }
  int port_;
  std::string token_;
  PacketQueue queue_;
  std::atomic<AudioSocket> socket_{kInvalidAudioSocket};
  std::thread thread_;
};
}  // namespace crs_audio
