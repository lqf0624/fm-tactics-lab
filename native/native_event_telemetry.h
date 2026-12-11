// Optional read-only view of the original match accumulator in Steam 27.1.1 and 27.2.0.
// Called only from the existing host's observer and its one-tick loop.
#include <cmath>

// At the observation point RSI holds the event, RDX its reference, RBX the accumulator.
static constexpr uintptr_t micro_stat_rva=native_layout::steam_27_2_0 ? 0x4d086 : 0x56a06;
static bool micro_enabled=false;
static unsigned micro_events=0,micro_owner_ticks[2]={};
static int micro_last_owner=-2,micro_last_dead=-2,micro_last_period=-2;
static int micro_score[2]={};

template<class T> static bool micro_read(uintptr_t at,T& out){
    SIZE_T got=0;
    return at&&ReadProcessMemory(GetCurrentProcess(),(void*)at,&out,sizeof(out),&got)&&got==sizeof(out);
}
template<class T> static T micro_value(const unsigned char* p,unsigned off){T out;memcpy(&out,p+off,sizeof(out));return out;}
static void micro_float(float x){if(std::isfinite(x))fprintf(log_file,"%.9g",x);else fputs("null",log_file);}
static void micro_bytes(const unsigned char* p,unsigned size){
    static constexpr char hex[]="0123456789abcdef";char out[512];
    for(unsigned i=0;i<size;i++){out[2*i]=hex[p[i]>>4];out[2*i+1]=hex[p[i]&15];}
    fputc('"',log_file);fwrite(out,1,size*2,log_file);fputc('"',log_file);
}
static bool micro_lookup(uintptr_t ref,int& id,uintptr_t& record){
    struct Ref{uint32_t ownership;int id;uintptr_t owner;} r={};
    struct Bounds{uintptr_t start,end;} bounds={};
    struct Entry{int id;uint32_t padding;uintptr_t record;} entry={};
    if(!micro_read(ref,r)||!micro_read(r.owner,bounds)||bounds.end<bounds.start||
       (bounds.end-bounds.start)%16||(bounds.end-bounds.start)>64*1024*1024)return false;
    id=r.id;size_t n=(bounds.end-bounds.start)/16,lo=0,hi=n;
    while(lo<hi){size_t mid=lo+(hi-lo)/2;
        if(!micro_read(bounds.start+16*mid,entry))return false;
        if(entry.id<id)lo=mid+1;else hi=mid;
    }
    if(lo>=n||!micro_read(bounds.start+16*lo,entry)||entry.id!=id)return false;
    record=entry.record;return record!=0;
}
static bool micro_xg_payload(const unsigned char* r,std::array<unsigned char,0x38>& out){
    auto first=micro_value<uintptr_t>(r,0x48),last=micro_value<uintptr_t>(r,0x50);
    if(last<first||(last-first)%8||(last-first)>256)return false;
    for(auto i=first;i<last;i+=8){
        uintptr_t p=0,vt=0,col=0;uint32_t descriptor=0;
        if(!micro_read(i,p)||!micro_read(p,vt)||vt<(uintptr_t)native_base+8||
           !micro_read(vt-8,col)||!micro_read(col+12,descriptor)||descriptor>0x9000000)continue;
        std::array<char,32> name={};
        if(micro_read((uintptr_t)native_base+descriptor+16,name)&&!strncmp(name.data(),".?AVXG_SHOT_DATA@",16))
            return micro_read(p,out);
    }return false;
}
static void micro_start(bool enabled){
    micro_enabled=enabled;
    micro_events=0;micro_last_owner=micro_last_dead=micro_last_period=-2;
    micro_owner_ticks[0]=micro_owner_ticks[1]=0;micro_score[0]=micro_score[1]=0;
    if(micro_enabled)fprintf(log_file,"{\"event\":\"micro_schema\",\"version\":1,\"producer\":\"original_stat_accumulator_%llx\",\"read_only\":true}\n",(unsigned long long)micro_stat_rva);
}
static void micro_boundary(unsigned char* match,int home,int away){
    if(!micro_enabled)return;
    micro_score[0]=home;micro_score[1]=away;
    int owner=-1;unsigned dead=match[native_layout::match(0x12d70)],period=match[native_layout::match(0x1556a)];
    for(unsigned s=0;s<2;s++){
        auto team=*(unsigned char**)(match+native_layout::match(0x15380)+8*s);
        auto stats=*(unsigned char**)(team+native_layout::team(0x690));
        unsigned now=*(unsigned*)(stats+0x7c);
        if(now>micro_owner_ticks[s])owner=owner<0?s:2;
        micro_owner_ticks[s]=now;
    }
    if((owner>=0&&owner<=1&&owner!=micro_last_owner)||int(dead)!=micro_last_dead||int(period)!=micro_last_period){
        unsigned positive=*(void**)(match+native_layout::match(0x15428))==*(void**)(match+native_layout::match(0x15380))?0:1;
        fprintf(log_file,"{\"event\":\"micro_boundary\",\"tick\":%d,\"clock\":%d,\"period\":%u,\"deadball\":%u,\"owner\":%d,\"positive_side\":%u}\n",
            *(int*)(match+native_layout::match(0x154ec)),*(int*)(match+native_layout::match(0x15464)),period,dead,owner,positive);
    }
    if(owner>=0&&owner<=1)micro_last_owner=owner;
    micro_last_dead=dead;micro_last_period=period;
}
static void micro_record(unsigned char* match,const CONTEXT* c){
    std::array<unsigned char,0x70> r={};int id=-1;
    if(!micro_read(c->Rsi,r)||!micro_read(c->Rdx,id))return;
    unsigned side=r[0x6a],index=r[0x6b];
    if(side>1)return;
    auto team=*(unsigned char**)(match+native_layout::match(0x15380)+8*side);uintptr_t owned=0;
    if(!micro_read(c->Rbx+0x70+8*side,owned)||owned!=*(uintptr_t*)(team+native_layout::team(0x690)))return;
    unsigned kind=r[0x68];
    // Keep every observed football action and its canonical identity.
    if(kind>60)return;
    auto terminal=r;int terminal_id=id;unsigned depth=0;bool resolved=true;
    while((terminal[0x6e]&1)&&micro_value<uintptr_t>(terminal.data(),0x30)){
        uintptr_t next=0;int next_id=-1;
        if(++depth>96||!micro_lookup(micro_value<uintptr_t>(terminal.data(),0x30),next_id,next)||next_id==terminal_id||!micro_read(next,terminal)){
            resolved=false;break;
        }
        terminal_id=next_id;
        if(terminal[0x68]<=29)break;
    }
    std::array<unsigned char,0x38> xg={};bool has_xg=kind==21&&micro_xg_payload(r.data(),xg);
    uint32_t native_id=0;uint32_t pos=0;
    if(index<team[native_layout::team(0x72d)]){
        auto person=*(unsigned char**)(team+0x138+8*index);
        if(person){native_id=*(unsigned*)(person+0x50);pos=*(unsigned*)(person+native_layout::player_input(*(int*)(team+native_layout::team(0x718))==0?0xce0:0xdb8));}
    }
    int period=match[native_layout::match(0x1556a)];unsigned positive=*(void**)(match+native_layout::match(0x15428))==*(void**)(match+native_layout::match(0x15380))?0:1;
    fprintf(log_file,"{\"event\":\"micro_stat\",\"seq\":%u,\"id\":%d,\"tick\":%d,\"clock\":%d,\"period\":%d,\"side\":%u,\"index\":%u,\"native_id\":%u,\"position\":%u,\"phase\":%d,\"kind\":%u,\"subtype\":%u,\"positive_side\":%u,\"deadball\":%u,\"score\":[%d,%d],\"raw\":",
        ++micro_events,id,*(int*)(match+native_layout::match(0x154ec)),*(int*)(match+native_layout::match(0x15464)),period,side,index,native_id,pos,*(int*)(team+native_layout::team(0x718)),kind,r[0x69],positive,match[native_layout::match(0x12d70)],micro_score[0],micro_score[1]);
    micro_bytes(r.data(),0x30);fprintf(log_file,",\"flags\":%u,\"result\":[%d,%u,%u,%u,%u,%u],\"resolved\":%s,\"xg_data\":",
        micro_value<uint32_t>(r.data(),0x64),terminal_id,terminal[0x68],terminal[0x69],terminal[0x6a],terminal[0x6b],depth,resolved?"true":"false");
    if(has_xg)micro_bytes(xg.data()+8,0x30);else fputs("null",log_file);
    fputs("}\n",log_file);
}
static void micro_finish(unsigned char* match){
    if(!micro_enabled)return;
    auto context=*(unsigned char**)(match+native_layout::match(0x14ea0));
    for(unsigned s=0;s<2;s++){
        auto stats=*(unsigned char**)(context+0x70+8*s);
        auto begin=*(unsigned char***)(stats+0x250),end=*(unsigned char***)(stats+0x258);
        auto team=*(unsigned char**)(match+native_layout::match(0x15380)+8*s);
        for(auto pp=begin;pp!=end;pp++){
            auto p=*pp;const auto key=*(uint32_t*)(p+0x18);
            for(unsigned i=0;i<team[native_layout::team(0x72d)];i++){
                auto actor=*(unsigned char**)(team+0x138+8*i);
                if(!actor||person_key(actor)!=key)continue;
                fprintf(log_file,"{\"event\":\"micro_player_final\",\"side\":%u,\"index\":%u,\"native_id\":%u,\"raw\":",s,i,*(unsigned*)(actor+0x50));
                micro_bytes(p,0x100);fputs("}\n",log_file);break;
            }
        }
    }
    fprintf(log_file,"{\"event\":\"micro_complete\",\"version\":1,\"stat_rows\":%u}\n",micro_events);
}
