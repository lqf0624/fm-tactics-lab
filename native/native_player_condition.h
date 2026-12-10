// In-match physical condition (0..10000, shown in game as 0..100%).
// The engine copies the pre-match condition, rounded down to 100, into the
// runtime actor at kickoff and drains it during play. Verified on Steam
// 27.1.1 and 27.2: starters end around 60-70%, goalkeepers around 85%.
static constexpr unsigned condition_interval_clock=3600; // 15 match minutes at 4 clock units per second
static constexpr unsigned condition_buckets=9;            // 0', 15', ... 120'
static uint16_t condition_samples[2][26][condition_buckets];
static int condition_last_bucket=-1;
static uint16_t condition_live(unsigned char* actor){
    return *(uint16_t*)(actor+native_layout::player_runtime(0x1bc8));
}
static void condition_sample(unsigned char* match){
    if(!native_layout::steam_27_1)return;
    int bucket=*(int*)(match+LM(0x15464))/(int)condition_interval_clock;
    if(bucket<=condition_last_bucket||bucket>=(int)condition_buckets)return;
    for(unsigned side=0;side<2;side++){
        auto team=*(unsigned char**)(match+LM(0x15380)+8*side);
        for(unsigned i=0;i<team[LT(0x72d)]&&i<26;i++){
            auto actor=*(unsigned char**)(team+0x138+8*i);
            auto value=actor?condition_live(actor):0;
            // Fill skipped intervals (coarse ticks) with the current value.
            for(int b=condition_last_bucket+1;b<=bucket;b++)condition_samples[side][i][b]=value;
        }
    }
    condition_last_bucket=bucket;
}
static void desktop_player_condition(unsigned char* match){
    if(!native_layout::steam_27_1)return;
    fprintf(log_file,"{\"event\":\"native_player_condition\",\"schema\":1,\"scale\":10000,\"interval_minutes\":15,\"players\":[");
    bool comma=false;
    for(unsigned side=0;side<2;side++){
        auto team=*(unsigned char**)(match+LM(0x15380)+8*side);
        for(unsigned i=0;i<team[LT(0x72d)]&&i<26;i++){
            auto actor=*(unsigned char**)(team+0x138+8*i);if(!actor)continue;
            fprintf(log_file,"%s{\"side\":%u,\"roster_index\":%u,\"native_id\":%u,\"pre_match\":%u,\"end\":%u,\"samples\":[",comma?",":"",side,i,
                    *(unsigned*)(actor+0x50),*(uint16_t*)(actor+native_layout::player_input(0xc8a)),condition_live(actor));
            for(int b=0;b<=condition_last_bucket;b++)fprintf(log_file,"%s%u",b?",":"",condition_samples[side][i][b]);
            fputs("]}",log_file);comma=true;
        }
    }
    fputs("]}\n",log_file);fflush(log_file);
}
