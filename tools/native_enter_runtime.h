#pragma once
#include "native_enter_state.h"
#include <map>
#ifndef DC_ENTER_RETURN_ADDRESS
#include <intrin.h>
#define DC_ENTER_RETURN_ADDRESS() _ReturnAddress()
#endif

namespace dc_enter_runtime {
using namespace dc_enter_state;
static State state;
static std::atomic<DWORD> owner{0};
static std::uint64_t panel_generation = 1;
static void* message_box = nullptr;
static Context game_context;
static std::string game_epoch, accepted_context, accepted_draft;
static std::string admission_draft;
static bool admitting = false, released = false, admission_observed = false;
static void* accepted_box = nullptr;
static std::uint64_t accepted_generation = 0;
struct Diagnostics {
    unsigned physical_down=0, physical_granted=0, wrapper_granted=0, buffer_enter=0, ownership_rejected=0, raw_rejected=0;
    unsigned queue_rejected=0, token_missing=0, context_missing=0, draft_unreadable=0;
    unsigned queued=0, focus_rejected=0, player_rejected=0, epoch_missing=0;
    unsigned admission=0, admission_observed=0, admission_unconfirmed=0;
};
static Diagnostics diagnostics;
static void Count(unsigned& value) { if(value<1000000) ++value; }
static std::string DiagnosticSnapshot() {
    return "OK physical_down="+std::to_string(diagnostics.physical_down)+
        " physical_granted="+std::to_string(diagnostics.physical_granted)+
        " wrapper_granted="+std::to_string(diagnostics.wrapper_granted)+
        " buffer_enter="+std::to_string(diagnostics.buffer_enter)+
        " ownership_rejected="+std::to_string(diagnostics.ownership_rejected)+
        " raw_rejected="+std::to_string(diagnostics.raw_rejected)+
        " queue_rejected="+std::to_string(diagnostics.queue_rejected)+
        " token_missing="+std::to_string(diagnostics.token_missing)+
        " context_missing="+std::to_string(diagnostics.context_missing)+
        " draft_unreadable="+std::to_string(diagnostics.draft_unreadable)+
        " queued="+std::to_string(diagnostics.queued)+
        " focus_rejected="+std::to_string(diagnostics.focus_rejected)+
        " player_rejected="+std::to_string(diagnostics.player_rejected)+
        " epoch_missing="+std::to_string(diagnostics.epoch_missing)+
        " admission="+std::to_string(diagnostics.admission)+
        " admission_observed="+std::to_string(diagnostics.admission_observed)+
        " admission_unconfirmed="+std::to_string(diagnostics.admission_unconfirmed);
}
struct Event { std::uint32_t type=0, window=0; std::uint8_t down=0, repeat=0; std::int32_t scan=0, symbol=0; std::uint16_t mods=0; };
static bool RawEvent(void* p, Event* out) {
    __try {
        if (!p) return false;
        auto* b = static_cast<std::uint8_t*>(p);
        out->type = *reinterpret_cast<std::uint32_t*>(b); out->window = *reinterpret_cast<std::uint32_t*>(b+8);
        out->down=b[12]; out->repeat=b[13]; out->scan=*reinterpret_cast<std::int32_t*>(b+16);
        out->symbol=*reinterpret_cast<std::int32_t*>(b+20); out->mods=*reinterpret_cast<std::uint16_t*>(b+24);
        return true;
    } __except(EXCEPTION_EXECUTE_HANDLER) { return false; }
}
static bool Enter(const Event& e) { return e.type==0x300 && e.window && e.down==1 && !e.repeat &&
    (e.scan==0x28 || e.scan==0x58) && (e.symbol==13 || e.symbol==0x40000058); }
static bool Same(const Event& a, const Event& b) { return a.type==b.type && a.window==b.window && a.down==b.down &&
    a.repeat==b.repeat && a.scan==b.scan && a.symbol==b.symbol && a.mods==b.mods; }
static bool RawKey(void* p, Event* out) {
    __try {
        if (!p) return false;
        auto* b=static_cast<std::uint8_t*>(p);
        out->symbol=*reinterpret_cast<std::int32_t*>(b); out->scan=*reinterpret_cast<std::int32_t*>(b+4);
        out->mods=static_cast<std::uint16_t>(*reinterpret_cast<std::uint32_t*>(b+8));
        return out->symbol==13 && (out->scan==0x28 || out->scan==0x58) && !*reinterpret_cast<std::uint32_t*>(b+8) &&
            *reinterpret_cast<std::int32_t*>(b+28)==0;
    } __except(EXCEPTION_EXECUTE_HANDLER) { return false; }
}
static bool OnThread() { return owner.load()==GetCurrentThreadId(); }
static Context Current() {
    auto current=game_context;
    current.session=dc_slider_binding::protocol.ChatSession();
    current.panel_generation=panel_generation;
    return current;
}
static bool Focused(void* box) {
    if (!box || !OnThread()) return false;
    auto* buffer=static_cast<std::uint8_t*>(box)+0x80;
    return dc_chat_input::OwnsKeyboardEvent(buffer, buffer, buffer);
}
static bool RawEnterAllowed(void* box) {
    __try { return !(static_cast<std::uint8_t*>(box)[0x282]&1) &&
        !*reinterpret_cast<void**>(static_cast<std::uint8_t*>(box)+0xe0); }
    __except(EXCEPTION_EXECUTE_HANDLER) { return false; }
}
static void Destroyed(void* box) {
    if (OnThread() && (box==message_box || box==accepted_box)) {
        message_box=accepted_box=nullptr;
        ++panel_generation; state.Invalidate(); accepted_context.clear(); accepted_draft.clear();
    }
}
template<class T> struct Scope {
    T*& slot; T* parent; bool done=false;
    Scope(T*& target,T* value):slot(target),parent(target) {slot=value;}
    ~Scope() { slot=parent; if(!done) state.Invalidate(); }
};
struct PhysicalFrame { Token token{}; int scan=0; };
struct ProducerFrame { Token token{}; int scan=0; };
struct EnqueueFrame { Token token{}; Event event{}; };
struct AddFrame { Token token{}; Event event{}; };
struct PollFrame { Token token{}; Event event{}; };
struct GuiFrame { Token iteration{}; Event event{}; };
static thread_local PhysicalFrame* physical=nullptr;
static thread_local ProducerFrame* producer=nullptr;
static thread_local EnqueueFrame* enqueue=nullptr;
static thread_local AddFrame* add=nullptr;
static thread_local PollFrame* poll=nullptr;
static thread_local GuiFrame* gui=nullptr;
using WndFn=LRESULT(CALLBACK*)(HWND,UINT,WPARAM,LPARAM);
using ProducerFn=std::int32_t(__fastcall*)(std::uint8_t,std::uint8_t,std::int32_t);
using EnqueueFn=std::int32_t(__fastcall*)(void*);
using AddFn=std::int32_t(__fastcall*)(void*,std::int32_t,std::int32_t,std::uint32_t,std::uint32_t,std::int32_t);
using AtomicFn=std::int32_t(__fastcall*)(volatile std::int32_t*,std::int32_t);
using RemoveFn=std::int32_t(__fastcall*)(void*);
using GuiFn=bool(__fastcall*)(void*,void*,void*,void*,void*);
using WrapperFn=void*(__fastcall*)(void*,const void*);
using CopyFn=void*(__fastcall*)(void*,const void*,void*,void*);
using DtorFn=void(__fastcall*)(void*);
using BufferFn=bool(__fastcall*)(void*,void*);
using MouseFn=void(__fastcall*)(void*,void*,void*);
static WndFn o_wnd=nullptr; static ProducerFn o_producer=nullptr;
static EnqueueFn o_enqueue=nullptr,o_poll=nullptr; static AddFn o_add=nullptr;
static AtomicFn o_atomic=nullptr; static RemoveFn o_remove=nullptr; static GuiFn o_gui=nullptr;
static WrapperFn o_wrapper=nullptr; static CopyFn o_copy=nullptr; static DtorFn o_dtor=nullptr;
static BufferFn o_buffer=nullptr; static MouseFn o_mouse=nullptr;
static LRESULT CALLBACK Wnd(HWND hwnd,UINT msg,WPARAM key,LPARAM bits) {
    DWORD empty=0; owner.compare_exchange_strong(empty,GetCurrentThreadId());
    PhysicalFrame frame;
    if(OnThread()) {
        state.Attach(reinterpret_cast<std::uintptr_t>(hwnd));
        if(msg==WM_KILLFOCUS || (msg==WM_ACTIVATEAPP && !key) || msg==WM_DESTROY) state.Invalidate();
        if(key==VK_RETURN && ((static_cast<std::uintptr_t>(bits)>>16)&255)==0x1c &&
           (msg==WM_KEYDOWN || msg==WM_SYSKEYDOWN || msg==WM_KEYUP || msg==WM_SYSKEYUP)) {
            const bool keypad=(bits&(1LL<<24))!=0;
            frame.scan=keypad?0x58:0x28;
            frame.token=state.Physical(reinterpret_cast<std::uintptr_t>(hwnd),keypad,
                msg==WM_KEYDOWN || msg==WM_SYSKEYDOWN,(bits&(1LL<<30))!=0,(bits&(1LL<<31))!=0);
            if(msg==WM_KEYDOWN || msg==WM_SYSKEYDOWN) Count(diagnostics.physical_down);
            if(frame.token.serial) Count(diagnostics.physical_granted);
        }
    }
    Scope<PhysicalFrame> scope(physical,&frame);
    const auto result=o_wnd(hwnd,msg,key,bits); scope.done=true; return result;
}
static std::int32_t __fastcall Producer(std::uint8_t source,std::uint8_t down,std::int32_t scan) {
    ProducerFrame frame;
    if(OnThread() && physical && down==1 && physical->scan==scan && DC_ENTER_RETURN_ADDRESS()==g_base+0x2130f63)
        frame={physical->token,scan};
    Scope<ProducerFrame> scope(producer,&frame);
    const auto result=o_producer(source,down,scan); scope.done=true; return result;
}
static std::int32_t __fastcall Enqueue(void* event) {
    EnqueueFrame frame;
    if(OnThread() && producer && producer->token.serial && DC_ENTER_RETURN_ADDRESS()==g_base+0x2150b38 &&
       RawEvent(event,&frame.event) && Enter(frame.event) && frame.event.scan==producer->scan) frame.token=producer->token;
    Scope<EnqueueFrame> scope(enqueue,&frame);
    const auto result=o_enqueue(event); scope.done=true; return result;
}
static std::int32_t __fastcall Add(void* events,std::int32_t count,std::int32_t action,std::uint32_t min,std::uint32_t max,std::int32_t flag) {
    AddFrame frame; Event copied;
    if(OnThread() && enqueue && enqueue->token.serial && count==1 && action==0 &&
       DC_ENTER_RETURN_ADDRESS()==g_base+0x21425e5 && RawEvent(events,&copied) && Same(copied,enqueue->event))
        frame={enqueue->token,copied};
    Scope<AddFrame> scope(add,&frame);
    const auto result=o_add(events,count,action,min,max,flag); scope.done=true; return result;
}
static void* RawTail() {
    __try { return *reinterpret_cast<void**>(g_base+0x3136540)?*reinterpret_cast<void**>(g_base+0x3136560):nullptr; }
    __except(EXCEPTION_EXECUTE_HANDLER) { return nullptr; }
}
static std::int32_t __fastcall Atomic(volatile std::int32_t* counter,std::int32_t delta) {
    if(OnThread() && add && counter==reinterpret_cast<volatile std::int32_t*>(g_base+0x313654c) && delta==1 &&
       DC_ENTER_RETURN_ADDRESS()==g_base+0x2141d0a) {
        void* tail=RawTail(); Event copied;
        const auto token=add->token.serial && RawEvent(tail,&copied) && Same(copied,add->event)?add->token:Token{};
        state.Complete(state.Begin(Kind::Node,reinterpret_cast<std::uintptr_t>(tail),token));
    }
    return o_atomic(counter,delta);
}
static std::int32_t __fastcall Remove(void* node) {
    const auto token=state.Take(Kind::Node,reinterpret_cast<std::uintptr_t>(node));
    if(OnThread() && poll && DC_ENTER_RETURN_ADDRESS()==g_base+0x2142152) {
        Event copied;
        if(token.serial && RawEvent(node,&copied) && Enter(copied)) {poll->token=token;poll->event=copied;}
    }
    return o_remove(node);
}
static std::int32_t __fastcall Poll(void* output) {
    const auto caller=DC_ENTER_RETURN_ADDRESS();
    if(gui) gui->iteration={};
    PollFrame frame; Scope<PollFrame> scope(poll,&frame);
    const auto result=o_poll(output); scope.done=true;
    if(OnThread() && gui && result==1 && (caller==g_base+0x23f7f25 || caller==g_base+0x23f8c06)) {
        gui->iteration=frame.token; gui->event=frame.event;
    }
    return result;
}
static bool __fastcall Gui(void* self,void* sink,void* a3,void* a4,void* a5) {
    GuiFrame frame; Scope<GuiFrame> scope(gui,&frame);
    const auto result=o_gui(self,sink,a3,a4,a5); scope.done=true; return result;
}
static void* __fastcall Wrapper(void* destination,const void* source) {
    Token token; Event key;
    const auto caller=DC_ENTER_RETURN_ADDRESS();
    if(OnThread() && gui && (caller==g_base+0x23f83bd || caller==g_base+0x23f83de) &&
       RawKey(const_cast<void*>(source),&key) && gui->event.scan==key.scan) token=gui->iteration;
    if(OnThread() && token.serial) Count(diagnostics.wrapper_granted);
    const auto ticket=state.Begin(Kind::Wrapper,reinterpret_cast<std::uintptr_t>(destination),token);
    void* result=o_wrapper(destination,source);
    if(result==destination) state.Complete(ticket);
    return result;
}
static void* __fastcall Copy(void* destination,const void* source,void* a3,void* a4) {
    const auto token=state.Peek(Kind::Wrapper,reinterpret_cast<std::uintptr_t>(source));
    const auto ticket=state.Begin(Kind::Wrapper,reinterpret_cast<std::uintptr_t>(destination),token);
    void* result=o_copy(destination,source,a3,a4);
    if(result==destination) state.Complete(ticket);
    return result;
}
static void __fastcall Dtor(void* wrapper) { state.Remove(Kind::Wrapper,reinterpret_cast<std::uintptr_t>(wrapper)); o_dtor(wrapper); }
static bool __fastcall Buffer(void* buffer,void* event) {
    auto* box=reinterpret_cast<void*>(reinterpret_cast<std::uintptr_t>(buffer)-0x80);
    Event key;
    if(OnThread() && RawKey(event,&key)) {
        Count(diagnostics.buffer_enter);
        if(!dc_chat_input::OwnsKeyboardEvent(buffer,buffer,event)) {Count(diagnostics.ownership_rejected);return o_buffer(buffer,event);}
        if(!RawEnterAllowed(box)) {Count(diagnostics.raw_rejected);return o_buffer(buffer,event);}
        message_box=box;
        std::string draft;
        const bool readable=RawBoxLen(box)>=0 && RawBoxLen(box)<=8000 && ReadBoxUtf8(box,draft) && draft.size()<=8000;
        const auto token=state.Peek(Kind::Wrapper,reinterpret_cast<std::uintptr_t>(event));
        const auto context=Current();
        if(!token.serial) Count(diagnostics.token_missing);
        if(context.campaign.empty() || context.player.empty() || context.target.empty() ||
           context.revision.empty() || context.session.empty()) Count(diagnostics.context_missing);
        if(!readable) Count(diagnostics.draft_unreadable);
        const bool queued=state.Queue(token,context,draft,readable);
        Count(queued?diagnostics.queued:diagnostics.queue_rejected);
        return true;
    }
    return o_buffer(buffer,event);
}
static void __fastcall Mouse(void* self,void* wrapper,void* context) { state.Mouse(); o_mouse(self,wrapper,context); }
static bool ChatEvent(const std::string& line,std::map<std::string,std::string>& f) {
    if(line.rfind("DC_PROBE|",0)!=0 || line.size()>512) return false;
    std::istringstream stream(line.substr(9)); std::string field;
    while(std::getline(stream,field,'|')) {
        const auto split=field.find('='); if(split==std::string::npos || !f.emplace(field.substr(0,split),field.substr(split+1)).second) return false;
    }
    return f.size()==8 && dc_slider_protocol::Campaign(f["campaign"]) && dc_slider_protocol::Tag(f["tag"]) && dc_slider_protocol::Tag(f["target"]) &&
        dc_slider_protocol::Number(f["day"],2000000,true) && dc_slider_protocol::Number(f["revision"],1000000) &&
        dc_slider_protocol::Number(f["epoch"],1000000) && dc_slider_protocol::Number(f["turn"],1000000,true) &&
        (f["op"]=="select" || f["op"]=="send" || f["op"]=="confirm");
}
static std::string ChatContext(const std::map<std::string,std::string>& f) {
    return f.at("campaign")+" "+f.at("tag")+" "+f.at("day")+" "+f.at("target")+" "+f.at("revision")+" "+f.at("epoch")+" "+f.at("turn");
}
static void Observe(const std::string& line) {
    dc_secret::Observe(line);
    if(!OnThread()) return;
    if(line.rfind("DC_LOAD|",0)==0 || line.find("Resetting game")!=std::string::npos || line.find("|op=panel_close|")!=std::string::npos) {
        state.Invalidate(); game_context={}; game_epoch.clear(); accepted_context.clear();accepted_draft.clear(); ++panel_generation;
        return;
    }
    std::map<std::string,std::string> f;
    if(!ChatEvent(line,f) || dc_slider_binding::protocol.ChatSession(f["epoch"]).empty()) return;
    game_context={f["campaign"],f["tag"],f["target"],f["revision"],dc_slider_binding::protocol.ChatSession(),panel_generation,std::stoull(f["turn"])};
    game_epoch=f["epoch"];
    if(f["op"]=="select") {accepted_context.clear();accepted_draft.clear();}
    if(f["op"]=="send") {
        accepted_context=ChatContext(f); accepted_draft.clear(); released=false;
        if(admitting) {accepted_draft=admission_draft;admission_observed=true;Count(diagnostics.admission_observed);}
        else {
            void* box=nullptr;
            { std::lock_guard<std::recursive_mutex> lock(g_ebLock); auto* t=FindBox("dc_local_input"); if(t) box=t->box; }
            if(box && RawBoxLen(box)>=0 && RawBoxLen(box)<=8000 && ReadBoxUtf8(box,accepted_draft)) message_box=box;
        }
        accepted_box=message_box; accepted_generation=panel_generation;
        if(accepted_draft.size()>8000 || accepted_draft.find('\0')!=std::string::npos) accepted_draft.clear();
    }
}
static bool RawPlayer(char* tag) {
    __try { const char* p=RawPlayerTag(); if(!p) return false; std::memcpy(tag,p,3); tag[3]=0; return true; }
    __except(EXCEPTION_EXECUTE_HANDLER) { return false; }
}
static void Tick() {
    if(!OnThread()) return;
    auto current=Current(); auto intent=state.TakeIntent(current);
    if(!intent) return;
    if(!Focused(message_box)) {Count(diagnostics.focus_rejected);return;}
    char player[4]; if(!RawPlayer(player) || current.player!=player) {Count(diagnostics.player_rejected);return;}
    if(game_epoch.empty()) {Count(diagnostics.epoch_missing);return;}
    const auto split=current.campaign.find('-');
    const auto guard="check_variable = { dc_id_a = "+current.campaign.substr(0,split)+" } check_variable = { dc_id_b = "+current.campaign.substr(split+1)+
        " } check_variable = { dc_local_native_epoch = "+game_epoch+" } check_variable = { dc_local_target_revision = "+current.revision+
        " } check_variable = { dc_local_send_turn = "+std::to_string(current.turn)+" } var:dc_local_target_country = { tag = "+current.target+" } ";
    admission_draft=intent->draft; admitting=true; admission_observed=false;
    Count(diagnostics.admission);
    struct Finish { ~Finish() {admitting=false;admission_draft.clear();} } finish;
    Query(current.player+" = { if = { limit = { "+guard+" } dc_local_request_send = yes } }");
    if(!admission_observed) Count(diagnostics.admission_unconfirmed);
}
static std::string Command(const std::string& command) {
    if(command=="bridge.chat.diagnostics") return OnThread()?DiagnosticSnapshot():"FAIL wrong chat thread";
    if(!OnThread() || accepted_context.empty() || dc_slider_binding::protocol.ChatSession(game_epoch).empty()) return "FAIL chat snapshot unavailable";
    const std::string read="bridge.chat.read ", complete="bridge.chat.complete ", release="bridge.chat.release ";
    if(command==read+accepted_context) return "OK "+EscapeLine(accepted_draft);
    if(command==complete+accepted_context) {
        if(!accepted_box || accepted_box!=message_box || accepted_generation!=panel_generation) return "FAIL stale chat field";
        std::string live;
        if(!ReadBoxUtf8(accepted_box,live)) return "FAIL unreadable chat field";
        if(live==accepted_draft && !RawBoxSetText(accepted_box,"")) return "FAIL chat draft not cleared";
        return "OK completed";
    }
    if(command==release+accepted_context && !released) {
        released=true;
        std::istringstream stream(accepted_context); std::string campaign,tag,day,target,revision,epoch,turn;
        stream>>campaign>>tag>>day>>target>>revision>>epoch>>turn;
        const auto split=campaign.find('-');
        const auto result=Query(tag+" = { if = { limit = { check_variable = { dc_id_a = "+campaign.substr(0,split)+
            " } check_variable = { dc_id_b = "+campaign.substr(split+1)+" } check_variable = { dc_local_native_epoch = "+epoch+
            " } check_variable = { dc_local_target_revision = "+revision+" } var:dc_local_target_country = { tag = "+target+
            " } check_variable = { dc_local_send_turn = "+turn+" } } clr_country_flag = dc_local_busy add_to_variable = { dc_local_dirty = 1 } } }");
        accepted_draft.clear(); accepted_context.clear();
        return result.rfind("OK ",0)==0?"OK released":"FAIL chat release failed";
    }
    return "FAIL stale chat context";
}
static bool Prepare() {
    struct Hook { std::uintptr_t rva; void* callback; void** original; const char* bytes; };
    const Hook hooks[]={
        {0x21304c0,reinterpret_cast<void*>(&Wnd),reinterpret_cast<void**>(&o_wnd),"4c 89 4c 24 20 55 41 54 41 55 41 56 41 57 48 8d 6c 24 c9 48 81 ec d0 00 00 00"},
        {0x2150920,reinterpret_cast<void*>(&Producer),reinterpret_cast<void**>(&o_producer),"48 89 6c 24 18 56 57 41 55 41 56 41 57 48 83 ec 60 45 32 ff 4d 63 f0 0f b6 f2"},
        {0x2142450,reinterpret_cast<void*>(&Enqueue),reinterpret_cast<void**>(&o_enqueue),"48 89 6c 24 18 56 48 83 ec 30 48 8b f1 e8 ae f8 02 00 8b 15 60 15 3c 01"},
        {0x2141b50,reinterpret_cast<void*>(&Add),reinterpret_cast<void**>(&o_add),"44 89 4c 24 20 44 89 44 24 18 53 56 57 48 83 ec 50 48 8b f9 48 63 da 48 8d 0d da 49 ff 00"},
        {0x2136e40,reinterpret_cast<void*>(&Atomic),reinterpret_cast<void**>(&o_atomic),"f0 0f c1 11 8b c2 c3 cc cc cc cc cc cc cc cc cc"},
        {0x2141f70,reinterpret_cast<void*>(&Poll),reinterpret_cast<void**>(&o_poll),"41 57 48 83 ec 70 4c 8b f9 e8 02 21 01 00 48 8d 0d 4f 1a 3c 01 e8 16 4f ff ff"},
        {0x2140400,reinterpret_cast<void*>(&Remove),reinterpret_cast<void**>(&o_remove),"48 89 5c 24 08 57 48 83 ec 20 48 8b 51 60 48 8b d9 48 83 c1 60 48 8d 7b 68"},
        {0x23f7e30,reinterpret_cast<void*>(&Gui),reinterpret_cast<void**>(&o_gui),"48 8b c4 48 89 58 08 4c 89 40 18 55 56 57 41 54 41 55 41 56 41 57 48 8d a8 38 ff ff ff"},
        {0x22e6c20,reinterpret_cast<void*>(&Wrapper),reinterpret_cast<void**>(&o_wrapper),"48 89 5c 24 10 48 89 74 24 18 48 89 4c 24 08 57 48 83 ec 20 48 8b f2 48 8b d9"},
        {0xb8f550,reinterpret_cast<void*>(&Copy),reinterpret_cast<void**>(&o_copy),"48 89 5c 24 10 48 89 6c 24 18 48 89 4c 24 08 56 57 41 56 48 83 ec 20 49 8b e9"},
        {0x22e6f90,reinterpret_cast<void*>(&Dtor),reinterpret_cast<void**>(&o_dtor),"40 53 48 83 ec 20 48 8b 51 40 48 8b d9 48 83 fa 0f 76 2d 48 8b 49 28 48 ff c2"},
        {0x2371e00,reinterpret_cast<void*>(&Buffer),reinterpret_cast<void**>(&o_buffer),"48 89 5c 24 08 48 89 6c 24 10 48 89 74 24 20 57 41 54 41 55 41 56 41 57"},
        {0x22bf850,reinterpret_cast<void*>(&Mouse),reinterpret_cast<void**>(&o_mouse),"48 8b c4 4c 89 40 18 48 83 ec 68 48 89 58 10 48 89 70 f0 48 89 78 e8 48 8b f9"}
    };
    for(const auto& hook:hooks) {
        std::istringstream stream(hook.bytes); unsigned byte; std::vector<unsigned char> bytes;
        while(stream>>std::hex>>byte) bytes.push_back(static_cast<unsigned char>(byte));
        if(!dc_chat_input::Matches(hook.rva,bytes.data(),bytes.size())) return false;
    }
    for(const auto& hook:hooks) if(MH_CreateHook(g_base+hook.rva,hook.callback,hook.original)!=MH_OK) return false;
    dc_slider_binding::on_event=&Observe;
    return true;
}
} // namespace dc_enter_runtime
static void DcChatDestroyed(void* box) { dc_enter_runtime::Destroyed(box); }
