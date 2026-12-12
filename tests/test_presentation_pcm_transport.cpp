#include "../cef_custom_html_runtime/src/pcm_transport.h"
#include <cassert>
#include <fstream>

int main(int argc, char** argv) {
  using namespace crs_audio;
  int port = 0;
  assert(ParsePort("65535", port) && port == 65535);
  assert(ParsePort("12345", port) && port == 12345);
  for (const char* invalid : {"", "0", "65536", "-1", "+1", "12x", " 12", "123456"}) {
    assert(!ParsePort(invalid, port) && port == 0);
  }
  assert(!ParsePort(nullptr, port));
  float left[]{0.25f, 0.5f}, right[]{-0.5f, -0.25f};
  const float* channels[]{left, right};
  auto pcm = MakePcm(1, channels, 2, 1234567);
  assert(pcm.payload.size() == 16);
  float actual;
  std::memcpy(&actual, pcm.payload.data(), 4); assert(actual == 0.25f);
  std::memcpy(&actual, pcm.payload.data() + 4, 4); assert(actual == -0.5f);
  assert(MakePcm(1, channels, 2049, 0).type == 0);
  assert(MakePcm(1, nullptr, 2, 0).type == 0);
  PacketQueue queue;
  Packet start; start.type = Start; start.generation = 1;
  queue.Push(start);
  for (int index = 0; index < 40; ++index) queue.Push(pcm);
  assert(queue.Size() == kMaxQueuedPackets);
  assert(queue.Dropped() == 17);
  Packet first; assert(queue.Take(first)); assert(first.type == Start);
  queue.Close(); queue.Push(pcm); assert(queue.Size() == 0);
  assert(!queue.Take(first));
  if (argc == 3) {
    assert(ParsePort(argv[1], port));
    Transport transport(port, argv[2]); transport.Begin();
    transport.Push(start); transport.Push(pcm);
    Packet stop; stop.type = Stop; stop.generation = 1; transport.Push(stop);
    std::cin.get();  // Reader acknowledges before destruction closes the queue.
  }
  return 0;
}
