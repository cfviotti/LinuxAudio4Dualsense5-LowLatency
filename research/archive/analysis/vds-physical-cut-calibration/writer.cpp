// Uninstalled Edge headset playback component. Uses vDS extractor/builder;
// not the vDS daemon, virtual USB, or a controller input/microphone reader.
#include "vds_protocol.hh"
#include <linux/hidraw.h>
#include <linux/input.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <unistd.h>
#include <array>
#include <cerrno>
#include <chrono>
#include <cctype>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

static volatile sig_atomic_t stopping = 0;
static void stop_handler(int) { stopping = 1; }

static bool valid_crc(const vds::BtReport& r) {
  std::uint32_t crc=0xffffffffu;
  auto add=[&](std::uint8_t b) {
    crc ^= b;
    for (int j=0;j<8;++j) crc=(crc>>1) ^ (0xedb88320u & (0u-(crc&1u)));
  };
  add(0xa2);
  for (std::size_t i=0;i<r.size()-4;++i) add(r[i]);
  crc=~crc;
  for (std::size_t i=0;i<4;++i) if (r[r.size()-4+i] != ((crc>>(8*i))&0xff)) return false;
  return true;
}

static bool packet_allowed(const vds::BtReport& r) {
  if (r.size() != 398 || r[0] != 0x36 || r[2] != 0x91 || r[3] != 7 || r[4] != 0xfe ||
      r[11] != 0x90 || r[12] != 63 || r[76] != 0x92 || r[77] != 64 ||
      r[142] != 0x96 || r[143] != 200) return false;
  for (int i=5; i<10; ++i) if (r[i] != 64) return false;
  for (int i=13; i<76; ++i) if (r[i] != 0) return false;
  for (int i=78; i<142; ++i) if (r[i] != 0) return false;
  return valid_crc(r);
}

static bool valid_address(const std::string& s) {
  if (s.size()!=17) return false;
  for (std::size_t i=0;i<s.size();++i) {
    if (i%3==2) { if (s[i]!=':') return false; }
    else if (!std::isxdigit(static_cast<unsigned char>(s[i]))) return false;
  }
  return true;
}

static std::string private_address() {
  const char* value = std::getenv("EDGE_PRIVATE_ADDRESS_FD");
  if (!value || !*value) throw std::runtime_error("private identity unavailable");
  char* end = nullptr;
  long n = std::strtol(value, &end, 10);
  if (*end || n < 3 || n > 65535) throw std::runtime_error("invalid identity descriptor");
  std::array<char,19> bytes{};
  std::size_t count=0;
  auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(5);
  while (count < bytes.size()) {
    if (stopping || std::chrono::steady_clock::now()>=deadline) throw std::runtime_error("identity timeout");
    pollfd input{static_cast<int>(n),POLLIN|POLLHUP,0};
    int ready=::poll(&input,1,200);
    if (ready<0) { if (errno==EINTR) continue; throw std::runtime_error("identity poll failed"); }
    if (!ready) continue;
    auto got = ::read(static_cast<int>(n), bytes.data()+count, bytes.size()-count);
    if (got > 0) count += static_cast<std::size_t>(got);
    else if (got == 0) break;
    else if (errno != EINTR) throw std::runtime_error("identity read failed");
  }
  ::close(static_cast<int>(n));
  if (count != 18 || bytes[17] != '\n') throw std::runtime_error("identity framing invalid");
  std::string result(bytes.data(),17);
  if (!valid_address(result)) throw std::runtime_error("identity syntax invalid");
  return result;
}

static bool wait_start() {
  const char* value=std::getenv("EDGE_PRIVATE_START_FD");
  if (!value || !*value) return false;
  char* end=nullptr;
  long fd=std::strtol(value,&end,10);
  if (*end || fd<3 || fd>65535) return false;
  auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(8);
  while (!stopping && std::chrono::steady_clock::now()<deadline) {
    pollfd input{static_cast<int>(fd),POLLIN|POLLHUP,0};
    int ready=::poll(&input,1,200);
    if (ready<0) { if (errno==EINTR) continue; return false; }
    if (!ready) continue;
    char byte=0;
    auto got=::read(static_cast<int>(fd),&byte,1);
    ::close(static_cast<int>(fd));
    return got==1 && byte=='G';
  }
  ::close(static_cast<int>(fd));
  return false;
}

static bool matching_device(int fd, const std::string& address) {
  struct stat info{};
  hidraw_devinfo raw{};
  std::array<char,256> unique{};
  if (::fstat(fd,&info) || !S_ISCHR(info.st_mode) || ::ioctl(fd,HIDIOCGRAWINFO,&raw) ||
      raw.bustype!=BUS_BLUETOOTH || raw.vendor!=0x054c || raw.product!=0x0df2) return false;
  int got=::ioctl(fd,HIDIOCGRAWUNIQ(unique.size()),unique.data());
  if (got<=0 || static_cast<std::size_t>(got)>unique.size() ||
      !std::memchr(unique.data(),'\0',static_cast<std::size_t>(got))) return false;
  return ::strcasecmp(unique.data(),address.c_str())==0;
}

static bool allowed_device_path(const std::string& path) {
  constexpr char prefix[]="/dev/hidraw";
  if (path.rfind(prefix,0)!=0 || path.size()==sizeof(prefix)-1) return false;
  for (std::size_t i=sizeof(prefix)-1;i<path.size();++i)
    if (!std::isdigit(static_cast<unsigned char>(path[i]))) return false;
  return true;
}

static int self_test() {
  vds::PcmAudioExtractor extractor;
  vds::HapticsPacketBuilder builder;
  const vds::DsState state{};
  std::array<std::uint8_t,512*8> input{};
  for (std::size_t i=0;i<512;++i) { input[8*i+1]=0x10; input[8*i+3]=0xe0; }
  auto chunks=extractor.push_usb_audio(input);
  if (chunks.size()!=1 || chunks[0].has_haptics_signal) return 1;
  auto packet=builder.build_packet(chunks[0].haptics,chunks[0].speaker,state,false,true);
  if (!packet_allowed(packet)) return 2;
  packet[13]=1; if (packet_allowed(packet)) return 3;
  packet[13]=0; packet[4]=0xff; if (packet_allowed(packet)) return 4;
  packet[4]=0xfe; packet[142]=0x95; if (packet_allowed(packet)) return 5;
  if (!allowed_device_path("/dev/hidraw4") || allowed_device_path("/dev/hidraw4/other") ||
      !valid_address("01:23:45:67:89:AB") || valid_address("01:23:45")) return 6;
  std::cout << "PASS generated-only vDS component shape and identity syntax\n";
  return 0;
}

int main(int argc,char** argv) {
  if (argc==2 && std::string(argv[1])=="--self-test") return self_test();
  if (argc!=3 || std::string(argv[1])!="--live-playback-component" || !allowed_device_path(argv[2])) return 2;
  signal(SIGTERM,stop_handler); signal(SIGINT,stop_handler); signal(SIGPIPE,SIG_IGN);
  try {
    const auto address=private_address();
    int fd=::open(argv[2],O_WRONLY|O_NONBLOCK|O_CLOEXEC|O_NOFOLLOW);
    if (fd<0 || !matching_device(fd,address)) { if (fd>=0) ::close(fd); return 3; }
    std::cerr << "identity_verified_waiting_for_release\n" << std::flush;
    if (!wait_start()) { ::close(fd); return 11; }
    vds::PcmAudioExtractor extractor;
    vds::HapticsPacketBuilder builder;
    const vds::DsState state{};
    std::array<std::uint8_t,512*4> stereo{};
    std::array<std::uint8_t,512*8> four{};
    std::size_t have=0, sent=0, blocked=0, frames=0;
    struct Mark { int ms; std::vector<int> samples; };
    std::vector<Mark> marks;
    const std::array<std::size_t,3> starts{650*512+128,1050*512+128,1450*512+128};
    const std::array<int,3> widths{1,5,20};
    auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(40);
    auto next=std::chrono::steady_clock::time_point{};
    auto next_identity=std::chrono::steady_clock::time_point{};
    while (!stopping && std::chrono::steady_clock::now()<deadline && sent+blocked<3800) {
      if (std::chrono::steady_clock::now()>=next_identity) {
        if (!matching_device(fd,address)) { ::close(fd); return 12; }
        next_identity=std::chrono::steady_clock::now()+std::chrono::seconds(1);
      }
      pollfd input{STDIN_FILENO,POLLIN,0};
      int ready=::poll(&input,1,200);
      if (ready<0) { if (errno==EINTR) continue; ::close(fd); return 4; }
      if (ready==0) continue;
      auto got=::read(STDIN_FILENO,stereo.data()+have,stereo.size()-have);
      if (got==0) { if (have) { ::close(fd); return 13; } break; }
      if (got<0) { if (errno==EINTR || errno==EAGAIN) continue; ::close(fd); return 5; }
      have+=static_cast<std::size_t>(got);
      if (have!=stereo.size()) continue;
      for (std::size_t k=0;k<starts.size();++k) {
        if (frames+128==starts[k]) {
          Mark m{widths[k],{}};
          for (std::size_t i=0;i<128;++i) {
            unsigned u=static_cast<unsigned>(stereo[4*i])|(static_cast<unsigned>(stereo[4*i+1])<<8);
            m.samples.push_back(u>=32768 ? static_cast<int>(u)-65536 : static_cast<int>(u));
          }
          marks.push_back(std::move(m));
        }
      }
      for (std::size_t i=0;i<512;++i) {
        bool muted=false;
        for (std::size_t k=0;k<starts.size();++k)
          if (frames+i>=starts[k] && frames+i<starts[k]+widths[k]*48) muted=true;
        for (std::size_t b=0;b<4;++b) four[8*i+b]=muted ? 0 : stereo[4*i+b];
      }
      frames+=512;
      auto chunks=extractor.push_usb_audio(four);
      if (chunks.size()!=1 || chunks[0].has_haptics_signal) { ::close(fd); return 6; }
      auto report=builder.build_packet(chunks[0].haptics,chunks[0].speaker,state,false,true);
      if (!packet_allowed(report)) { ::close(fd); return 7; }
      if (next!=std::chrono::steady_clock::time_point{}) std::this_thread::sleep_until(next);
      if (stopping || std::chrono::steady_clock::now()>=deadline) break;
      ssize_t written=::write(fd,report.data(),report.size());
      if (written==static_cast<ssize_t>(report.size())) ++sent;
      else if (written<0 && (errno==EAGAIN || errno==EWOULDBLOCK)) ++blocked;
      else { ::close(fd); return 8; }
      next=std::chrono::steady_clock::now()+std::chrono::microseconds(written>0?10667:2000);
      have=0;
    }
    ::close(fd);
    std::cout << "{\"sent\":" << sent << ",\"blocked\":" << blocked
              << ",\"stopped\":" << (stopping?"true":"false") << ",\"marks\":[";
    for (std::size_t i=0;i<marks.size();++i) {
      if (i) std::cout << ',';
      std::cout << "{\"ms\":" << marks[i].ms << ",\"samples\":[";
      for (std::size_t j=0;j<marks[i].samples.size();++j) { if (j) std::cout << ','; std::cout << marks[i].samples[j]; }
      std::cout << "]}";
    }
    std::cout << "]}\n";
    return sent>0 ? 0 : 9;
  } catch (const std::exception&) { return 10; }
}
