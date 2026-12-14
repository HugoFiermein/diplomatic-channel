#define main dc_slider_fixture_main
#include "native_slider_runtime_harness.cpp"
#undef main
#include <atomic>
#include <mutex>
#include <sstream>
using DWORD=unsigned;
using HWND=void*;
using UINT=unsigned;
using WPARAM=std::uintptr_t;
using LPARAM=std::intptr_t;
using LRESULT=std::intptr_t;
#ifndef CALLBACK
#define CALLBACK
#endif
static constexpr UINT WM_KILLFOCUS=8,WM_ACTIVATEAPP=28,WM_DESTROY=2,WM_KEYDOWN=256,WM_KEYUP=257,WM_SYSKEYDOWN=260,WM_SYSKEYUP=261;
static constexpr WPARAM VK_RETURN=13;
#define DC_ENTER_RETURN_ADDRESS() return_address
static unsigned char chat_box[0x300], node[0x70], wrapper_bytes[0x100];
static std::string chat_text="public dummy message", query_text;
static bool focused=true, clear_failed=false, nested_add=false, mutate_wrapper=false, observe_admission=true;
static unsigned buffer_calls=0,mouse_calls=0,send_calls=0,turn=0;
static bool RawBoxName(void* box,char* output,std::size_t) {if(box!=chat_box)return false;std::strcpy(output,"dc_local_input");return true;}
static long long RawBoxLen(void* box) {return box==chat_box?static_cast<long long>(chat_text.size()):-1;}
static bool ReadBoxUtf8(void* box,std::string& output) {if(box!=chat_box)return false;output=chat_text;return true;}
static bool RawBoxSetText(void* box,const char* text) {if(box!=chat_box || clear_failed)return false;chat_text=text;return true;}
static const char* player_tag="GER";
static const char* RawPlayerTag() {return player_tag;}
static std::string EscapeLine(const std::string& value) {return value;}
static std::recursive_mutex g_ebLock;
struct Tracked {void* box=chat_box;};
static Tracked tracked;
static Tracked* FindBox(const char*) {return &tracked;}
static void Accepted();
static std::string Query(const std::string& text) {query_text=text;if(text.find("dc_local_request_send = yes")!=std::string::npos){++send_calls;if(observe_admission)Accepted();}return "OK ";}
namespace dc_chat_input {
static bool OwnsKeyboardEvent(void* a,void* b,void*) {return focused && a==chat_box+0x80 && b==a;}
static bool Matches(std::uintptr_t,const unsigned char*,std::size_t) {return true;}
}
namespace dc_secret {static void Observe(const std::string&) {}}
#include "native_slider_binding.h"
#include "native_enter_runtime.h"
static const std::string prefix="DC_PROBE|campaign=123456-654321|tag=GER|day=100|target=FRA|revision=7|epoch=1|turn=";
static void Accepted() {dc_enter_runtime::Observe(prefix+std::to_string(++turn)+"|op=send");}
static LRESULT CALLBACK FakeWnd(HWND,UINT msg,WPARAM key,LPARAM bits) {
    if(key==VK_RETURN && msg==WM_KEYDOWN){return_address=g_base+0x2130f63;dc_enter_runtime::Producer(1,1,(bits&(1LL<<24))?0x58:0x28);}return 83;
}
static std::int32_t FakeProducer(std::uint8_t,std::uint8_t down,std::int32_t scan) {
    unsigned char event[0x38]={};*reinterpret_cast<unsigned*>(event)=0x300;*reinterpret_cast<unsigned*>(event+8)=1;
    event[12]=down;*reinterpret_cast<int*>(event+16)=scan;*reinterpret_cast<int*>(event+20)=13;
    return_address=g_base+0x2150b38;return dc_enter_runtime::Enqueue(event);
}
static std::int32_t FakeEnqueue(void* event) {return_address=g_base+0x21425e5;return dc_enter_runtime::Add(event,1,0,0,~0u,0);}
static std::int32_t FakeAtomic(volatile std::int32_t*,std::int32_t) {return 0;}
static std::int32_t FakeAdd(void* events,std::int32_t,std::int32_t,std::uint32_t,std::uint32_t,std::int32_t) {
    if(nested_add){nested_add=false;return_address=nullptr;dc_enter_runtime::Add(events,1,0,0,~0u,0);return 1;}
    std::memcpy(node,events,0x38);return_address=g_base+0x2141d0a;dc_enter_runtime::Atomic(reinterpret_cast<volatile std::int32_t*>(g_base+0x313654c),1);return 1;
}
static std::int32_t FakeRemove(void*) {std::memset(node,0x55,sizeof node);return 1;}
static std::int32_t FakePoll(void*) {return_address=g_base+0x2142152;dc_enter_runtime::Remove(node);return 1;}
static void* FakeWrapper(void* dst,const void* src) {std::memcpy(dst,src,32);if(mutate_wrapper)dc_enter_runtime::Dtor(dst);return dst;}
static void* FakeCopy(void* dst,const void* src,void*,void*) {std::memcpy(dst,src,32);return dst;}
static void FakeDtor(void*) {}
static bool FakeBuffer(void*,void*) {++buffer_calls;return false;}
static void FakeMouse(void*,void*,void*) {++mouse_calls;}
static bool FakeGui(void*,void*,void*,void*,void*) {
    return_address=g_base+0x23f7f25;dc_enter_runtime::Poll(nullptr);
    unsigned char key[32]={};*reinterpret_cast<int*>(key)=13;*reinterpret_cast<int*>(key+4)=0x28;
    return_address=g_base+0x23f83bd;dc_enter_runtime::Wrapper(wrapper_bytes,key);
    return dc_enter_runtime::Buffer(chat_box+0x80,wrapper_bytes);
}
static void Press(bool down,bool repeat=false) {
    dc_enter_runtime::Wnd(reinterpret_cast<HWND>(1),down?WM_KEYDOWN:WM_KEYUP,VK_RETURN,(0x1cLL<<16)|(down?(repeat?(1LL<<30):0):((1LL<<30)|(1LL<<31))));
}
int main(int argc,char** argv) {
    require(argc==2,"case required");const std::string test=argv[1];
    std::vector<unsigned char> image(0x3136700);g_base=image.data();
    *reinterpret_cast<void**>(g_base+0x3136540)=node;*reinterpret_cast<void**>(g_base+0x3136560)=node;
    using namespace dc_enter_runtime;
    o_wnd=&FakeWnd;o_producer=&FakeProducer;o_enqueue=&FakeEnqueue;o_add=&FakeAdd;o_atomic=&FakeAtomic;
    o_remove=&FakeRemove;o_poll=&FakePoll;o_gui=&FakeGui;o_wrapper=&FakeWrapper;o_copy=&FakeCopy;o_dtor=&FakeDtor;o_buffer=&FakeBuffer;o_mouse=&FakeMouse;
    const std::string session(32,'a');auto& p=dc_slider_binding::protocol;
    require(p.Bind(session),"bind failed");p.Observe("DC_LOAD|campaign=123456-654321|tag=GER|day=100",dc_slider_candidate::Snapshot{});
    require(p.Activate("1",session)&&p.CompleteActivation("1",session),"activation failed");
    owner=fixture_thread;if(test!="missing_context")Observe(prefix+"0|op=select");
    if(test=="empty_then_fresh")chat_text.clear();
    if(test=="query_without_observe")observe_admission=false;
    if(test=="missing_player")player_tag=nullptr;
    if(test=="different_player")player_tag="ENG";
    if(test!="unknown")Press(false);
    if(test=="nested" || test=="missing_token")nested_add=true;
    if(test=="destroy")mutate_wrapper=true;
    if(test=="unfocused")focused=false;
    Press(true);Gui(nullptr,nullptr,nullptr,nullptr,nullptr);
    if(test=="mouse")Mouse(nullptr,nullptr,nullptr);
    if(test=="context")Observe("DC_PROBE|campaign=123456-654321|tag=GER|day=100|target=ENG|revision=8|epoch=1|turn=0|op=select");
    Tick();
    const bool rejected=test=="unknown"||test=="nested"||test=="destroy"||test=="unfocused"||test=="mouse"||test=="context"||test=="missing_context"||test=="missing_token"||test=="empty_then_fresh"||test=="missing_player"||test=="different_player";
    require(send_calls==(rejected?0u:1u),"incorrect accepted send count");
    if(test=="missing_player" || test=="different_player") {
        require(chat_text=="public dummy message" && buffer_calls==0,"player rejection changed draft");
        require(Command("bridge.chat.diagnostics").find("player_rejected=1")!=std::string::npos,"player guard bypassed");
        player_tag="GER";Tick();require(send_calls==0,"rejected intent replayed");
    }
    if(test=="missing_context" || test=="missing_token") {
        require(buffer_calls==0 && chat_text=="public dummy message","rejection changed draft or fell through");
        const auto snapshot=Command("bridge.chat.diagnostics");
        require(snapshot.find("queue_rejected=1")!=std::string::npos,"missing rejection diagnostic");
        require(snapshot.find(test=="missing_context"?"context_missing=1":"token_missing=1")!=std::string::npos,"wrong rejection metadata");
        require(snapshot.find(chat_text)==std::string::npos && snapshot.find(session)==std::string::npos,"diagnostic leaked content");
        require(Command("bridge.chat.diagnostics")==snapshot,"diagnostic read mutated state");
    } else if(test=="empty_then_fresh") {
        chat_text="fresh public draft";Press(false);Press(true);Gui(nullptr,nullptr,nullptr,nullptr,nullptr);Tick();
        require(send_calls==1,"fresh Enter after empty draft failed");
    } else if(test=="query_without_observe") {
        require(accepted_context.empty(),"Query fabricated acceptance");
        require(Command("bridge.chat.diagnostics").find("admission_unconfirmed=1")!=std::string::npos,"missing unconfirmed admission diagnostic");
    }
    if(test=="immutable") {
        chat_text="public later draft";
        require(Command("bridge.chat.read "+accepted_context)=="OK public dummy message","late draft replaced snapshot");
        require(Command("bridge.chat.complete "+accepted_context)=="OK completed"&&chat_text=="public later draft","late draft erased");
    } else if(test=="clear_failure") {
        clear_failed=true;require(Command("bridge.chat.complete "+accepted_context).rfind("FAIL",0)==0,"failed clear acknowledged");
    } else if(test=="repeat") {
        Press(true,true);Gui(nullptr,nullptr,nullptr,nullptr,nullptr);Tick();require(send_calls==1,"repeat sent twice");
        Press(false);Press(true);Gui(nullptr,nullptr,nullptr,nullptr,nullptr);Tick();require(send_calls==2,"release did not rearm");
    } else if(test=="release") {
        const auto command="bridge.chat.release "+accepted_context;require(Command(command)=="OK released","release failed");
        require(query_text.find("dc_local_target_revision = 7")!=std::string::npos,"release missing target guard");
        require(Command(command).rfind("FAIL",0)==0,"release repeated");
    }
    require(dc_enter_runtime::physical==nullptr && producer==nullptr && enqueue==nullptr && add==nullptr && poll==nullptr && gui==nullptr,"TLS frame leaked");
    return 0;
}
