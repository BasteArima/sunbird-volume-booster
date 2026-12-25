// Standalone test. Maps both PE files as non-executable images. No Discord process needed.
#include "booster.cpp"
#include <cassert>
#include <iostream>

struct Image {
    HANDLE source, mapping;
    Module mod;
    explicit Image(const wchar_t* path) {
        source=CreateFileW(path,GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_DELETE,nullptr,
            OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,nullptr);
        assert(source!=INVALID_HANDLE_VALUE);
        mapping=CreateFileMappingW(source,nullptr,PAGE_READONLY|SEC_IMAGE_NO_EXECUTE,0,0,nullptr);
        assert(mapping);
        mod.base=(char*)MapViewOfFile(mapping,FILE_MAP_READ,0,0,0);
        assert(mod.base);
    }
    ~Image(){UnmapViewOfFile(mod.base);CloseHandle(mapping);CloseHandle(source);}
};
static float observed=0;
static int added=0;
static int volumeEvents=0;
static void testGain(void*,const char*,size_t,float g){observed=g;}
static void testVolume(void*,const char*,size_t,float){++volumeEvents;}
static void testAdd(void*,const char*,size_t,Word,Word,Word,Word,float){++added;}
static string home;
static int queryHome(Word,const char*,size_t,Reply reply,void* slot){
    reply(slot,home.c_str(),home.size());return 0;
}
int wmain(int argc,wchar_t** argv) {
    if(argc!=4) return 2;
    Image a(argv[1]),m(argv[2]);
    int matches=0;
    for(const auto& p:profiles) {
        if(!a.mod.valid(p)) continue;
        ++matches;
        assert(m.mod.matches(p.mediaStamp,p.mediaSize) && m.mod.has(p.local));
        auto bad=p;bad.sliderReturn++;
        assert(!a.mod.valid(bad));
        bad=p;bad.get.rva++;
        assert(!a.mod.valid(bad));
        assert(!m.mod.matches(p.mediaStamp+1,p.mediaSize));
        cout<<"Verified 12 sites + both call targets on "<<p.version<<endl;
    }
    if(matches!=1) {cerr<<"Unsupported Discord build"<<endl;return 3;}
    auto dir=fs::path(argv[3]);
    assert(fs::create_directories(dir/L"storage"));
    home=dir.u8string();api.query=queryHome;
    auto legacy=dir/L"storage"/L"volume-booster-users.json";
    ofstream(legacy)<<"{\"123\":466.66,\"765\":350.5}";
    loadLevels();assert(writable && levels.size()==2);
    Levels tmp;
    assert(!parse("{\"123\":NaN}",tmp) && !parse("{\"bad\":1}",tmp));
    live=true;
    vb_set_config("1,5",3,nullptr,nullptr);
    assert(limit==1000);
    float hi=200, value=200;
    adjustSlider(hi,value);assert(hi==200 && value==200);
    pending={true,saved(123,200)};
    adjustSlider(hi,value);assert(hi==1000 && value==466.66f && !pending.user);
    engines[0]=engines[1]={testAdd,testVolume,testGain};
    storeLevel(123,600);
    loadLevels();assert(levels.at(123)==600);
    onAdd<0>(nullptr,"123",3,0,0,0,0,200);
    assert(observed==3 && added==1);
    onVolume<1>(nullptr,"123",3,199.95f);
    assert(observed==3 && volumeEvents==1);
    assert(gainFor("123",3,150)==1 && gainFor("124",3,200)==1);
    assert(gainFor("a12",3,200)==1 && gainFor("12",2,200)==1);
    vb_set_config("1,1.5",5,nullptr,nullptr);
    assert(gainFor("123",3,200)==1.5f);
    vb_set_config("1,5",3,nullptr,nullptr);
    auto top=storeLevel(123,1200);assert(top>=199.9 && top<=200 && gainFor("123",3,top)==5);
    assert(storeLevel(123,90)==90 && !levels.count(123));
    onVolume<0>(nullptr,"123",3,90);assert(observed==1);
    vb_set_config("0,5",3,nullptr,nullptr);assert(gainFor("765",3,200)==1);
    vb_clear_boosts(nullptr,0,[](void*,const char* msg,size_t){assert(string(msg)=="ok");},nullptr);
    loadLevels();assert(levels.empty() && fs::file_size(legacy)>10);
    cout<<"PASS: isolated slider, persistence, gain, bounds, disable, reset and ABI checks"<<endl;
}
