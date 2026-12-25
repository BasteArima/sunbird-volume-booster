// Volume Booster for Sunbird, Windows x64. No private Sunbird structures.
// Public ABI prefix from crates/runtime/src/native.rs (v1).
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <intrin.h>
#include <algorithm>
#include <atomic>
#include <charconv>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <map>
#include <mutex>
#include <string>
#include <string_view>
#include <system_error>
#include <utility>
using namespace std;
namespace fs = std::filesystem;
using Word = uintptr_t;
using Reply = void(*)(void*,const char*,size_t);
struct Api {
    uint32_t version;
    Word context;
    void (*log)(Word,uint32_t,const char*,size_t);
    int (*hook)(Word,void*,void*,void**);
    int (*unhook)(Word,void*);
    int (*query)(Word,const char*,size_t,Reply,void*);
};
static_assert(sizeof(Word)==8 && offsetof(Api,query)==40);
#define API extern "C" __declspec(dllexport)
struct Site { unsigned rva; const char *sig; size_t length; };
struct Engine { Site add, volume, gain; };
struct Profile {
    const char* version;
    unsigned stamp, size, mediaStamp, mediaSize, getterReturn, sliderReturn;
    Site menu,builder,slider,get,set,convert;
    Engine remote,local;
};
#include "profiles.h"

struct Module {
    char* base;
    void* at(unsigned rva) const { return base+rva; }
    bool matches(unsigned stamp,unsigned size) const {
        if (!base) return false;
        auto dos=reinterpret_cast<IMAGE_DOS_HEADER*>(base);
        if (dos->e_magic!=IMAGE_DOS_SIGNATURE) return false;
        auto nt=reinterpret_cast<IMAGE_NT_HEADERS64*>(base+dos->e_lfanew);
        return nt->Signature==IMAGE_NT_SIGNATURE && nt->FileHeader.Machine==IMAGE_FILE_MACHINE_AMD64
            && nt->FileHeader.TimeDateStamp==stamp && nt->OptionalHeader.SizeOfImage==size;
    }
    bool has(Site s) const { return !memcmp(at(s.rva),s.sig,s.length); }
    bool has(Engine e) const { return has(e.add)&&has(e.volume)&&has(e.gain); }
    bool calls(unsigned after,Site s) const {
        int32_t d;
        memcpy(&d,base+after-4,4);
        return (unsigned char)base[after-5]==0xe8 && after+d==s.rva;
    }
    bool valid(const Profile& p) const {
        return matches(p.stamp,p.size) && has(p.menu) && has(p.builder) && has(p.slider)
            && has(p.get) && has(p.set) && has(p.convert) && has(p.remote)
            && calls(p.getterReturn,p.get) && calls(p.sliderReturn,p.slider);
    }
};
static Api api;
static Module app;
static const Profile *profile;
static atomic<bool> live{false};
static atomic<int> mediaState{0}; // 0 waiting, 1 active, negative if unavailable
static atomic<float> limit{200}, lastGain{1};
static atomic<unsigned> writes{0}, gainCalls{0};
static mutex lockData;
using Levels=map<uint64_t,float>;
static Levels levels;
static fs::path file;
static bool writable=false;

static bool parse(string_view s,Levels& out) {
    auto take=[&](char c){
        while(!s.empty() && strchr(" \r\n\t",s.front())) s.remove_prefix(1);
        if(s.empty() || s.front()!=c) return false;
        s.remove_prefix(1);return true;
    };
    if(!take('{')) return false;
    if(!take('}')) {
        do {
            if(!take('"')) return false;
            uint64_t id=0;
            auto [p,e]=from_chars(s.data(),s.data()+s.size(),id);
            if(e!=errc{} || !id) return false;
            s.remove_prefix(p-s.data());
            if(!take('"') || !take(':')) return false;
            while(!s.empty() && strchr(" \r\n\t",s.front())) s.remove_prefix(1);
            float value=0;
            auto [q,err]=from_chars(s.data(),s.data()+s.size(),value);
            if(err!=errc{} || !isfinite(value) || value<200 || value>1000) return false;
            s.remove_prefix(q-s.data());
            out[id]=value;
        } while(take(','));
        if(!take('}')) return false;
    }
    return s.find_first_not_of(" \r\n\t")==string_view::npos;
}
static void loadLevels() {
    lock_guard guard(lockData);
    levels.clear();writable=false;
    string home;
    if(api.query(api.context,"home",4,[](void* slot,const char* s,size_t n){
        static_cast<string*>(slot)->assign(s,n);
    },&home) || home.empty()) return;
    auto dir=fs::u8path(home)/L"storage";
    fs::create_directories(dir);
    file=dir/L"volume-booster-v2.json";
    // The v1 file stays untouched, including after resetting the new copy.
    auto source=fs::exists(file)?file:dir/L"volume-booster-users.json";
    if(fs::exists(source)) {
        if(fs::file_size(source)>1024*1024) return;
        ifstream stream(source,ios::binary);
        string data((istreambuf_iterator<char>(stream)),{});
        Levels tmp;
        if(stream.bad() || !parse(data,tmp)) return;
        levels.swap(tmp);
    }
    writable=true;
}
static void save() noexcept {
    if(!writable) return;
    try {
        auto tmp=file;tmp+=L".tmp";
        ofstream out(tmp,ios::binary|ios::trunc);
        out.imbue(locale::classic());
        out.precision(8);out<<"{";
        bool comma=false;
        for(auto [id,v]:levels) {
            if(comma) out<<",";
            out<<'"'<<id<<"\":"<<v;comma=true;
        }
        out<<"}";out.close();
        if(!out || !MoveFileExW(tmp.c_str(),file.c_str(),MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH))
            writable=false;
    } catch(...) {writable=false;}
}
static float saved(Word id,float base) {
    if(!live || !(base>=199.9f)) return 0;
    lock_guard guard(lockData);
    auto it=levels.find(id);
    return it==levels.end()?0:min(limit.load(),it->second);
}
static float storeLevel(Word id,float value) noexcept {
    if(!live || !isfinite(value) || !id || limit<=200) return value;
    try {
        lock_guard guard(lockData);
        value=min(limit.load(),value);
        ++writes;
        if(value<=200) {
            if(levels.erase(id)) save();
            return value;
        }
        // Keep Discord in range. Alternating the top two levels also makes
        // repeated moves above the cap dispatch a fresh local volume event.
        const bool flip=(writes.load()&1)!=0;
        if(levels[id]!=value) {levels[id]=value;save();}
        return flip?199.95f:200.0f;
    } catch(...) {return min(value,200.f);}
}

using Get=float(*)(void*,Word);
using Slider=void*(*)(void*,float,float,float);
using Set=void(*)(void*,Word,Word,float);
using Convert=float(*)(float);
static Get originalGet;
static Slider originalSlider;
static Set originalSet;
static Convert originalConvert;
// The two exact return addresses distinguish User Volume from Stream Volume.
// The marker lives only on the rendering thread, not in shared UI state.
struct Pending {bool user=false;float restored=0;};
static thread_local Pending pending;
static float onGet(void* self,Word id) {
    float base=originalGet(self,id);
    if(_ReturnAddress()==app.at(profile->getterReturn))
        pending={true,saved(id,base)};
    return base;
}
static void adjustSlider(float& hi,float& value) {
    auto state=exchange(pending,Pending{});
    if(!state.user || !live || limit<=200 || fabsf(hi-200)>0.01f) return;
    hi=limit.load();
    if(state.restored>200) value=clamp(state.restored,200.f,hi);
}
static void* onSlider(void* dst,float lo,float hi,float value) {
    if(_ReturnAddress()==app.at(profile->sliderReturn)) adjustSlider(hi,value);
    return originalSlider(dst,lo,hi,value);
}
static void onSet(void* self,Word flags,Word id,float value) {
    originalSet(self,flags,id,storeLevel(id,value));
}
static float onConvert(float value) {
    if(live && limit>200 && value>200 && isfinite(value)) return min(limit.load(),value);
    return originalConvert(value);
}

using Volume=void(*)(void*,const char*,size_t,float);
using Add=void(*)(void*,const char*,size_t,Word,Word,Word,Word,float);
struct Path { Add add; Volume volume,gain; };
static Path engines[2];
static float gainFor(const char* id,size_t len,float value) {
    if(!id || !len || len>20 || value<199.9f || !live) return 1;
    Word n=0;
    auto [p,e]=from_chars(id,id+len,n);
    if(e!=errc{} || p!=id+len || !n) return 1;
    return max(1.f,saved(n,value)/200.f);
}
template<int I> static void onAdd(void* self,const char* id,size_t n,Word a,Word b,Word c,Word d,float v) {
    auto& x=engines[I];
    auto g=gainFor(id,n,v);
    x.add(self,id,n,a,b,c,d,v);
    if(g>1 && live) {
        x.gain(self,id,n,g);lastGain=g;++gainCalls;
    }
}
template<int I> static void onVolume(void* self,const char* id,size_t n,float v) {
    auto& x=engines[I];
    auto g=gainFor(id,n,v);
    x.volume(self,id,n,v);
    if(live && limit>200) {
        x.gain(self,id,n,g);lastGain=g;++gainCalls;
    }
}
template<class T> static bool attach(Module mod,Site site,T fn,T& original) {
    return api.hook(api.context,mod.at(site.rva),reinterpret_cast<void*>(fn),
        reinterpret_cast<void**>(&original))==0 && original;
}
template<int I> static bool connect(Module mod,Engine e) {
    auto& x=engines[I];
    x.gain=reinterpret_cast<Volume>(mod.at(e.gain.rva));
    if(!attach(mod,e.add,onAdd<I>,x.add)) return false;
    if(attach(mod,e.volume,onVolume<I>,x.volume)) return true;
    api.unhook(api.context,mod.at(e.add.rva));
    return false;
}
static void checkMedia() {
    if(mediaState!=0) return;
    Module m{reinterpret_cast<char*>(GetModuleHandleW(L"discord_media_core.dll"))};
    if(!m.base) return;
    if(!m.matches(profile->mediaStamp,profile->mediaSize) || !m.has(profile->local))
        mediaState=-1;
    else mediaState=connect<1>(m,profile->local)?1:-2;
    if(mediaState<0) live=false;
}
API int sunbird_native_init(const Api* in) {
    if(!in || in->version!=1 || !in->hook || !in->unhook || !in->query) return -1;
    api=*in;live=false;limit=200;mediaState=0;writes=0;gainCalls=0;lastGain=1;
    app={reinterpret_cast<char*>(GetModuleHandleW(nullptr))};
    profile=nullptr;
    for(auto& p:profiles) if(app.valid(p)) {profile=&p;break;}
    if(!profile) return -3;
    try {loadLevels();} catch(...) {writable=false;}
    auto& p=*profile;
    // On nonzero init Sunbird removes all registered hooks for this library.
    if(!attach(app,p.get,onGet,originalGet)) return -4;
    if(!attach(app,p.slider,onSlider,originalSlider)) return -5;
    if(!attach(app,p.set,onSet,originalSet)) return -6;
    if(!attach(app,p.convert,onConvert,originalConvert)) return -7;
    if(!connect<0>(app,p.remote)) return -8;
    checkMedia();
    if(mediaState<0) return mediaState==-1?-9:-10;
    live=true;
    return 0;
}
API void sunbird_native_unload() {live=false;limit=200;}
API void vb_set_config(const char* arg,size_t n,Reply,void*) {
    if(!arg || n<3 || arg[1]!=',') return;
    float m=1;
    auto [p,e]=from_chars(arg+2,arg+n,m);
    if(p==arg+n && e==errc{} && isfinite(m))
        limit=arg[0]=='1'?200*clamp(m,1.f,5.f):200;
}
API void vb_clear_boosts(const char*,size_t,Reply reply,void* slot) {
    lock_guard guard(lockData);
    levels.clear();save();
    reply(slot,writable?"ok":"io",2);
}
API void vb_status(const char*,size_t,Reply reply,void* slot) {
    checkMedia();
    char buf[256];
    lock_guard guard(lockData);
    snprintf(buf,sizeof(buf),"%s | max %.0f%% | media=%d | saved=%zu | changes=%u | gain=%.2fx (%u)%s",
        profile->version,live?limit.load():200.f,mediaState.load(),levels.size(),writes.load(),
        lastGain.load(),gainCalls.load(),writable?"":" | storage error");
    reply(slot,buf,strlen(buf));
}
