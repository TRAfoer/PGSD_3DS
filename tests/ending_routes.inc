/* Input-driven route checks. The test player knows the shuffled order and
 * evaluates possible picks on a copy. The live round still uses production
 * shuffles, selection, prices, card draws, animation steps and settlement.
 * Room movement and GPU rendering are outside this harness. */
static bool decline_recall;

static unsigned rev, deals, skipped;

static void draw(void) {
    assert(original_drinks_fam_deal(&r,s.rule,s.fam.partner,s.effects.drinks,s.effects.boost));
    story_dealt(&s,original_drinks_special_count());
    ++deals;
}

static void sync_deal(void) {
    if (rev==s.deal_revision) return;
    rev=s.deal_revision;
    draw();
}

static void advance(void) {
    bool rr=s.reroll_pending;
    step();
    if (rr && !s.reroll_pending) draw();
    sync_deal();
}

static void boot(bool fresh,bool challenge,unsigned seed) {
    original_events_leave_match();
    rev=0;
    r=(Round) {.rng=seed};
    story_title(&s,&r,".",fresh,challenge);
    s.interactive_cards=true;
    for (int i=0;i<60 && original_events_main_busy();i++) step();
    story_enter(&s);
    if (!fresh) {until(FLOW_SEARCH);return;}
    if (challenge) {
        until(FLOW_CHALLENGE_ENTRY);
        for (int i=0;i<1200 && !s.control;i++) step();
        assert(s.control);
        story_interact(&s);
    } else{
        until(FLOW_OPENING);
        for (int i=0;i<1200 && !s.control;i++) step();
        assert(s.control);
        story_interact(&s);
        for (int i=0;i<1200 && !original_events_waiting_glass();i++) step();
        assert(original_events_select_glass());
        for (int i=0;i<1200 && !original_events_choice_count();i++) step();
        assert(original_events_choose(0));
    }
    sync_deal();
}

enum { WIN, LOSE, TRIP, ICE, ROOM, KISS };

static int slot(unsigned id) {
    for (unsigned i=0;i<s.cards.count;i++)if (s.cards.cards[i].id==id)return i;
    return -1;
}

static void play(int goal,const char *pick) {
    unsigned rr=0;
    sync_deal();
    for (unsigned t=0;t<50000;t++) {
        if (s.state==FLOW_DONE || s.state==FLOW_SEARCH) {
            fprintf(stderr,"route ending=%u level=%u wins=%u candles=%u player=%d/%d fam=%d/%d "
                           "coins=%u flags=%x tips=%x kiss=%d nights=%u\n",
                    s.ending,s.save.level,s.save.level_wins,s.save.lives,r.player_heat,r.player_limit,
                    r.cpu_heat,r.cpu_limit,s.save.coins,s.save.flags,s.save.tips,s.used_kiss,s.save.nights);
            assert(!s.save_failed);
            return;
        }
        if (original_events_choice_count()) {
            unsigned idx=0;
            for (unsigned i=0;i<original_events_choice_count();i++) {
                const char *text=original_events_choice_text(i);
                if (decline_recall && !strcmp(text,"畏惧现实的痛苦")) {idx=i;break;}
                if (pick && !strcmp(text,pick)) {idx=i;pick=NULL;break;}
            }
            fprintf(stderr,"PICK %s\n",original_events_choice_text(idx));
            assert(original_events_choose(idx));
        } else if (s.state==FLOW_RULE) {
            bool change;
            if ((goal==ROOM && r.cpu_heat+16>=r.cpu_limit) || goal==TRIP)
                change=!story_has_rule(&s,2);
            else if (goal==ICE) change=!story_has_rule(&s,3);
            else change=!(story_has_rule(&s,3)||story_has_rule(&s,11)||story_has_rule(&s,6));
            if (s.save.level>=4) change=story_has_rule(&s,17) || story_has_rule(&s,8) ||
                (story_has_rule(&s,13) && !story_has_rule(&s,11)) ||
                (story_has_rule(&s,14) && r.cpu_heat+15>=r.cpu_limit);
            if (!change || rr++>14 || !story_fam_choose(&s,true)) {assert(story_fam_choose(&s,false));rr=0;}
        } else if (story_can_play(&s)) {
            if (s.state==FLOW_TRICKS) {
                int c=slot(TRICK_COOL),k=slot(TRICK_KISS);
                bool cool=goal==ICE || (goal!=LOSE && goal!=TRIP && s.cards.overuse<2 &&
                    (goal!=KISS || s.used_kiss || r.cpu_heat+24<r.cpu_limit) &&
                    r.player_heat>=r.player_limit-8);
                bool kiss=goal==KISS && r.cpu_heat+20>=r.cpu_limit && k>=0;
                if (!(kiss && story_play_trick(&s,k,0)) && !(cool && c>=0 && story_play_trick(&s,c,0)))
                    story_pass_tricks(&s);
            } else if (r.phase==ROUND_RESULT) {
                if (!s.cards.drawing || s.now-s.cards.draw_started>DRAW_END_MS) {
                    story_action(&s,round_key(&r,ROUND_A));
                    if (s.state==FLOW_PLAY) draw();
                }
            } else if (r.phase==ROUND_GROUP) {
                if (s.state==FLOW_DISCARD) {
                    assert(!s.hand && s.cards.count>s.cards.capacity);
                    unsigned need=s.cards.count-s.cards.capacity;
                    for (int reserve=0;reserve<2 && need;++reserve) {
                        for (unsigned i=0;i<s.cards.count && need;++i) {
                            unsigned id=s.cards.cards[i].id;
                            if ((id==TRICK_COOL || (goal==KISS && id==TRICK_KISS))!=reserve) continue;
                            assert(story_toggle_discard(&s,i));
                            --need;
                        }
                    }
                    assert(story_confirm_discard(&s));
                    advance();
                    assert(s.state==FLOW_PLAY && s.hand==HAND_WAIT);
                }
                int valid=0;
                for (int i=0;i<3;i++) {
                    Round copy=r;
                    round_key(&copy,ROUND_A);
                    copy.focus=i;
                    round_key(&copy,ROUND_A);
                    int a=r.cups[i],b=r.cups[copy.cpu_pick];
                    if (goal==ROOM || goal==WIN) {
                        if (a<=1 && b>=5)valid=1;
                        if (goal==ROOM && r.cpu_heat>=r.cpu_limit-6 && !story_has_rule(&s,2)) valid=(b<=1 && a<=1);
                        if (goal==ROOM && r.cpu_heat>=r.cpu_limit-5 && story_has_rule(&s,2))valid=(b>=15 && a<=3);
                    } else if (goal==KISS) {
                        if (slot(TRICK_KISS)<0 && !s.used_kiss && r.player_heat+9<=r.player_limit)valid|=(r.drink_ids[i]==70 && r.player_heat+a<r.player_limit);
                        else valid|=(a<=1 && b>=5);
                    } else if (goal==ICE)valid|=(b<=1 && a<=1);
                    else if (goal==TRIP)valid|=(a>=5 && b<=1);
                    else valid=1;
                }
                if (s.save.level>=4 && story_has_rule(&s,17) && !story_has_rule(&s,6)) {
                    valid=0;
                    for (int i=0;i<3;i++) {
                        Round copy=r;round_key(&copy,ROUND_A);copy.focus=i;round_key(&copy,ROUND_A);
                        if (r.cups[i]>r.cups[copy.cpu_pick])valid=1;
                    }
                }
                unsigned bound=goal==ICE ? 2 : goal==KISS ? 7 : 4;
                if (s.save.level==4)bound=10;
                if (!valid && s.rerolls<bound && s.save.coins>=story_reroll_cost(&s)) {
                    /* As in main.c, this enables ROUND_X. story_action charges the real wallet. */
                    r.coins=1;
                    story_action(&s,round_key(&r,ROUND_X));
                } else story_confirm_bottles(&s);
            } else if (r.phase==ROUND_PICK) {
                int best=-99999,which=0;
                for (int i=0;i<3;i++) {
                    Round copy=r;copy.focus=i;
                    assert(round_key(&copy,ROUND_A)==ROUND_LOCK);
                    int a=r.cups[i],b=r.cups[copy.cpu_pick],p=r.player_heat+a,f=r.cpu_heat+b;
                    int score=b*3-a*5;
                    if (goal==LOSE || goal==TRIP)score=a*4-b*3;
                    if (goal==ICE)score=-b*4+(r.player_heat<3 ? a : -a);
                    if (goal==KISS && !s.used_kiss && r.cpu_heat+20>=r.cpu_limit) {
                        score=-b*3+(slot(TRICK_KISS)>=0 ? a*4 : -a*2);
                        if (r.drink_ids[i]==70 && slot(TRICK_KISS)<0)score+=200;
                        if (f>=r.cpu_limit)score-=1000;
                    }
                    if (goal==ROOM && f>=r.cpu_limit)score+= f>=r.cpu_limit+10 ? 3000 : -1000;
                    if (goal==TRIP && p>=r.player_limit)score+= p>=r.player_limit+10 ? 3000 : -1000;
                    if (goal!=TRIP && goal!=LOSE && p>=r.player_limit && !s.cards.kiss)score-=4000;
                    if (s.save.level>=4 && story_has_rule(&s,17) && a<=b)score-=1000;
                    if (s.save.level>=4 && story_has_rule(&s,13))score-=b*6;
                    if (score>best) {best=score;which=i;}
                }
                while (r.focus!=which)assert(round_key(&r,ROUND_RIGHT)==ROUND_MOVE);
                story_action(&s,round_key(&r,ROUND_A));
            }
        }
        advance();
    }
    fprintf(stderr,"TIMEOUT %d %d %u %s\n",s.state,r.phase,r.number,original_events_script());abort();
}

static void buy(unsigned slot_id,unsigned spot) {
    see_offer(slot_id,spot);
    assert(story_soul_buy(&s));
    until(FLOW_SOUL_RESULT);
    story_soul_close(&s);
    if (s.state==FLOW_KEY)path_to(FLOW_SEARCH,NULL);
}

static void again(int goal) {
    assert(s.state==FLOW_SEARCH);
    story_interact(&s);
    play(goal,NULL);
}

static void climb(void) {
    play(WIN,NULL);
    for (int level=1;level<=2;++level) {
        for (int i=0;s.save.level_wins<3 && i<9;i++)again(WIN);
        assert(s.save.level==(unsigned)level && s.save.level_wins==3);
        buy(SOUL_OFFERS,16);
        story_interact(&s);
        if (level==1)play(WIN,NULL);
    }
}

static void night(bool art) {
    assert(s.save.flags&EVENT_FAM_IN_ROOM);
    story_interact(&s);
    play(WIN,"进入房间");
    if (s.state==FLOW_DONE)return;
    assert(s.save.inspected&IN_FAM_ROOM);
    if (art) {assert(story_painting(&s,0));path_to(FLOW_SEARCH,NULL);}
    /* Mirror the ROOM_EXIT action from notebook.inc. */
    s.save.inspected&=~IN_FAM_ROOM;
    story_inspect(&s,0,false);
}

static int ending_route(int route) {
    decline_recall=route==12;
    bool no_skips=route==13;
    int id=decline_recall ? 9 : no_skips ? 11 : route;
    /* The new paid reroll curve changes which deals this strategy can afford. */
    static const unsigned seeds[]={0,7331,2,7331,1,8,3,7331,7331,3,3,7331,7331,7331};
    assert(route>0 && (unsigned)route<sizeof seeds/sizeof *seeds);
    unsigned seed=seeds[route];
    assert(original_events_init());
    boot(true,id==11,seed);
    assert(!s.save.endings && !s.save.nights && !s.save.coins);
    if (id==1) {play(LOSE,NULL);for (int i=0;i<3;++i)again(LOSE);}
    if (id==6) {climb();play(ICE,NULL);}
    if (id==5) {climb();play(TRIP,NULL);if (s.lower)again(TRIP);}
    if (id==2||id==7||id==9||id==10) {
        climb();play(ROOM,NULL);
        for (int n=0;n<18 && s.state!=FLOW_DONE;n++) {
            if (s.save.flags&EVENT_FAM_IN_ROOM) {
                night(id==7);
                if (id!=2 || s.state==FLOW_DONE)break;
            }
            again(ROOM);
        }
        if (id==7 && (s.save.tips&(1u<<9))) {
            again(LOSE);
            assert(s.lower && story_painting(&s,1));path_to(FLOW_SEARCH,NULL);
            again(WIN);
            assert(!s.lower && story_painting(&s,2));path_to(FLOW_DONE,NULL);
        }
    }
    if ((id==9||id==10) && s.state==FLOW_SEARCH && s.save.nights==1) {
        for (int j=0;j<45 && s.state==FLOW_SEARCH && !(s.save.flags&(1u<<19));j++) {
            if (s.save.flags&EVENT_FAM_IN_ROOM) {story_interact(&s);play(WIN,"准备好了");}
            if (!s.lower && !story_card_unlocked(&s,TRICK_KISS))
                for (unsigned i=0;i<story_soul_count(&s);i++)
                    if (((s.save.offers>>(8*i))&255)==9 && s.save.coins>=50)buy(i,1u<<(i+1));
            again(story_card_unlocked(&s,TRICK_KISS) ? KISS : WIN);
        }
        if (s.state==FLOW_SEARCH && (s.save.flags&(1u<<19))) {
            if (s.save.flags&EVENT_FAM_IN_ROOM) {story_interact(&s);play(WIN,"准备好了");}
            story_interact(&s);
            play(WIN,"想封闭地狱");
            for (int j=0;j<7 && s.state==FLOW_SEARCH && s.save.level==4;j++) {
                if (s.save.flags&EVENT_FAM_IN_ROOM) {story_interact(&s);play(WIN,"准备好了");}
                if (s.lower && story_soul_count(&s) && s.save.coins>=10)buy(0,1u<<16);
                story_interact(&s);
                play(WIN,id==9 ? "封闭地狱" : "继续干杯");
            }
        }
    }
    if (id==11) {
        play(WIN,NULL);
        for (int j=0;j<110 && s.state==FLOW_SEARCH;j++) {
            if (s.lower && story_soul_count(&s) && s.save.coins>=10)buy(0,1u<<16);
            if (!no_skips && !s.lower && s.save.coins>=800 && s.save.level_wins+10<99) {talk(2);skipped+=10;}
            else if (!no_skips && !s.lower && s.save.coins>=400 && s.save.level_wins+5<99) {talk(1);skipped+=5;}
            else story_interact(&s);
            play(WIN,NULL);
        }
    }
    if (id==3||id==4||id==8) {
        climb();play(WIN,NULL);
        if (id==4) {
            for (int i=0;i<3;i++) {
                if (!s.lower)again(LOSE);
                assert(s.lower);buy(0,1u<<16);again(WIN);
            }
        }
        for (unsigned n=0;n<8 && s.save.level_wins<3;++n)again(WIN);
        if (s.save.flags&EVENT_FAM_IN_ROOM)night(false);
        story_interact(&s);play(WIN,"想开门");
        if (id==8 && s.ending==3) {
            boot(false,false,0);
            story_interact(&s);play(WIN,"想封闭地狱");
        }
    }
    unsigned expected=decline_recall ? 8 : (unsigned)id;
    StorySave disk;
    assert(s.state==FLOW_DONE && s.ending==expected && !s.save_failed);
    assert(s.challenge ? story_challenge_load(&disk,".") : story_save_load(&disk,"."));
    assert((disk.endings & disk.run_endings) & (1u<<(expected-1)));
    if (id==2) assert(disk.nights==3);
    if (id==4) assert(story_soul_owned(&s,38) && story_soul_owned(&s,39) && story_soul_owned(&s,40));
    if (id==6) assert(s.cards.overuse==3);
    if (id==7) assert((disk.tips&0x9200)==0x9200);
    if (id==8) assert(!(disk.flags&(1u<<19)) && (disk.endings&4));
    if (id==9 || id==10) assert((disk.flags&(1u<<19)) && story_card_unlocked(&s,TRICK_KISS));
    if (id==11) {
        assert(disk.level_wins==99 && disk.wins+skipped==99);
        assert(no_skips ? disk.wins==99 : skipped>0);
    }
    printf("PASS ending=%u seed=%u deals=%u wins=%u skips=%u losses=%u nights=%u%s\n",
           expected,seed,deals,disk.wins,skipped,disk.losses,disk.nights,decline_recall ? " with fragment" : "");
    original_events_close();
    return 0;
}
