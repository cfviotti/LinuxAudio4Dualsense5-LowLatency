#define main vdsd_unused_main
#include VDSD_SOURCE
#undef main
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <deque>
static std::deque<bool> sends;
extern "C" ssize_t __real_send(int, const void *, size_t, int);
extern "C" ssize_t __wrap_send(int fd, const void *data, size_t n, int flags) {
  assert(!sends.empty()); bool ok=sends.front(); sends.pop_front();
  if (!ok) { errno=EAGAIN; return -1; }
  return __real_send(fd,data,n,flags);
}
int main(int argc,char **argv) {
  assert(argc == 3); assert(::setenv("VDS_EDGE_QUEUE_TIMING",argv[1],1)==0);
  std::FILE *file=std::fopen(argv[2],"wb"); assert(file);
  int sock[2]; assert(::socketpair(AF_UNIX,SOCK_SEQPACKET|SOCK_NONBLOCK,0,sock)==0);
  vds::Logger log("/work/wire.log"); VirtualPort p; p.path="synthetic";
  vds::BtL2capBackend backend("synthetic",vds::UniqueFd{},vds::UniqueFd(sock[0]));
  for(int i=0;i<5;i++)p.pending_audio_chunks.emplace_back(vds::AudioChunk{});
  for(bool ok : {true,false,true}) {
    p.next_haptics_send_time={}; sends.push_back(ok);
    assert(flush_pending_audio_chunk(p,backend,0,log)==ok);
    if(ok) {
      std::array<std::uint8_t,1024> b{};
      auto n=::recv(sock[1],b.data(),b.size(),MSG_DONTWAIT);assert(n>0);
      assert(std::fwrite(b.data(),1,n,file)==static_cast<std::size_t>(n));
    }
  }
  assert(p.trace_state.stale_audio_haptics_count==1);
  assert(p.trace_state.blocked_audio_haptics_count==1);
  assert(std::fclose(file)==0);::close(sock[1]);
}
