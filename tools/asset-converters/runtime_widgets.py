"""Bind the exported UMG controls used by the 400x225 scene viewport."""
from copy import deepcopy
import argparse
import json
from pathlib import Path
import struct

from original_widgets import Widgets, NATIVE, OUTPUT, key_hash
from menu_bindings import menu_layers, navigation_layers


def props(document,name):
    return next(o["Properties"] for o in document if o["Name"]==name)


def pack_cards(image):
    """Retain the exact filtered pixels, including the rose edges on each card."""
    from PIL import Image
    packed=Image.new("RGBA",(512,512))
    for i in range(48):
        group,rank=divmod(i,4)
        x,y=i%8*90,i//8*160
        card=image.crop((x,y,x+90,y+160))
        if not rank:
            base=card
            packed.paste(base,(group%5*90,group//5*160))
        else:
            restored=base.copy()
            if group<11:
                # The patch is opaque in RGBA4. Match original_ui.c.
                patch=card.crop((22,5,84,35))
                assert patch.getchannel("A").getextrema()[0]>=248
                slot=group*3+rank-1
                packed.paste(patch,(450,slot*30) if slot<16 else (180+(slot-16)%4*62,320+(slot-16)//4*30))
                restored.paste(patch,(22,5))
            assert restored.tobytes()==card.tobytes(),f"Card {i} has new artwork outside the rank patch"
    return packed


def draw_sources(folder,w):
    props_dir=folder/"properties"
    index=json.loads((props_dir/"index.json").read_bytes())
    # WB_MainGame_SkillCard_Draw changes the glass (basic) or drink (special)
    # into its actual awarded card. Remove only the transparent margins.
    from original_ui import PREFIX, ALIASES
    sources=[]
    for i in range(13):
        resource=PREFIX+ALIASES["cup.idle"]
        if i:
            name=f"/DA_Drink_{i*10:04d}.uasset"
            path,=(props_dir/v["file"] for k,v in index.items() if k.endswith(name))
            resource=json.loads(path.read_bytes())[0]["Properties"]["Icon"]["ObjectPath"].split(".")[0]
        l,t,r,b=w.image(resource).getbbox()
        h=60 if i else 39
        width=round((r-l)*h/(b-t))
        sources.append(dict(kind="image",resource=resource,source_rect=(l,t,r,b),
                            rect=(i%4*64+(64-width)//2,i//4*64+(64-h)//2,width,h),
                            tint=(255,255,255,255)))
    # Repack the right half without increasing the 512x256 resident sheet.
    ring=PREFIX+"Effect/Glass/T_MAT_CIRCLE"
    sources.append(dict(kind="image",resource=ring,source_rect=(112,112,688,688),
                        rect=(256,0,192,192),tint=(255,255,255,255)))
    numbers=PREFIX+"UI/Common/Number/T2DA_Number"
    question=numbers+"#10"
    w.assets[question]=dict(w.assets[numbers],files=[w.assets[numbers]["files"][10]])
    sources.append(dict(kind="image",resource=question,rect=(448,0,64,88),tint=(255,255,255,255)))
    # The last two cells hold the original status frame and duel brush.
    for i,key in enumerate((PREFIX+"UI/Common/Texture/title03_Button_Normal_",
                            next(k for k in w.assets if k.endswith("Hand_focus_obi_1W_Dup_0")))):
        sources.append(dict(kind="image",resource=key,rect=(256+128*i,192,128,64),
                            tint=(255,255,255,255)))
    return sources


def battle_cards(folder,out,export,w):
    """Pack 40 active faces and 8 temporary status faces in a single RGBA4 sheet."""
    props_dir=folder/"properties"
    index=json.loads((props_dir/"index.json").read_bytes())
    tables=[json.loads(p.read_bytes()) for p in (folder/"texts").glob("*.json")]
    strings,=(table for table in tables if "SYS_00TRK_01_01" in table)
    def text(ref):
        return json.dumps(strings[ref["Key"]]["zh-hans"],ensure_ascii=False)
    faces=[]
    entries=[]
    for i in [*range(1,11),*range(101,105),*range(201,205)]:
        name=f"/DA_SkillItemV2_{i:04d}.uasset"
        path,=(props_dir/v["file"] for k,v in index.items() if k.endswith(name))
        card=json.loads(path.read_bytes())[0]["Properties"]
        assert card["SkillItemID"]==i
        skill,=(s["Value"] for s in card["SkillDataMap"])
        ranks=sorted(skill["RankDataMap"],key=lambda s:int(s["Key"]))
        descriptions=[text(s["Value"]["SkillDescriptionMain"]) for s in ranks]
        assert len(descriptions)==len(skill["Icons"])==(4 if i<=10 else 1)
        entries.append("    {%s,{%s}}," % (text(card["ItemName"]),",".join(descriptions)))
        for icon in skill["Icons"]:
            j=len(faces)
            faces.append(dict(kind="image",resource=icon["ObjectPath"].split(".")[0],
                              rect=(j%8*90,j//8*160,90,160),tint=(255,255,255,255)))
    export("card_faces",faces,(720,960),(720,960))
    export("draw_sources",draw_sources(folder,w),(512,256),(512,256))
    drinks,=(table for table in tables if 'SYS_02BOT_10_00' in table)
    names=[drinks[f'SYS_02BOT_{i*10}_00']['zh-hans'] for i in range(1,13)]
    (out/"drink_names.h").write_text("static const char *const drink_names[]="+
        "{0,"+",".join(json.dumps(n,ensure_ascii=False) for n in names)+"};\n",encoding="utf8")
    before,=(props_dir/v["file"] for k,v in index.items() if k.endswith("/WB_MainGame_BeforeStart_V2.uasset"))
    cards=json.loads(before.read_bytes())
    fan=[]
    for i in range(3):
        card=props(cards,f"Card_3{i+1}")
        offset=card["Init Translation"]
        fan.append("    {%s,%s,%s}," % (card["Angle"],offset["X"],offset["Y"]))
    (out/"battle_cards.h").write_text("/* DA_SkillItemV2 active and status cards in atlas order. */\n"
                                     "static const CardText card_text[]={{0},\n"+"\n".join(entries)+"\n};\n"
                                     "static const float fan_layout[3][3]={\n"+"\n".join(fan)+"\n};\n",
                                     encoding="utf8")


def compile_layers(folder,challenge_output=None,dual=False,battle_touch=False):
    w=Widgets(folder)
    paths={k.rsplit("/",1)[-1]:k for k in w.widgets}
    out=challenge_output or folder/"ui"/"runtime"
    out.mkdir(parents=True,exist_ok=True)
    index=[]
    report={}

    def document(name):
        return w.widgets[paths[name]]

    def page(name,doc=None):
        if doc is None:doc=document(name)
        tree=next(o for o in doc if o["Type"]=="WidgetTree")
        w.primitives=[]
        w.warnings=[]
        w.walk(doc,w.resolve(doc,tree["Properties"]["RootWidget"]),(0,0,*NATIVE),paths[name])
        return w.primitives

    # Both playable builds understand trimmed sheets. Keep the original
    # exporter format for the standalone template audit.
    trim=challenge_output is not None
    if dual:
        from lower_menu import CANVAS, LCD, menu_alias, reflow, write_header
        write_header(out/"lower_layout.h")

    def export(alias,items,canvas,viewport):
        assert items and alias not in report,alias
        filename=f"layer_{key_hash(alias):08x}"
        image=w.render(items,canvas,viewport)
        if alias=="card_faces":
            image=pack_cards(image)
            viewport=image.size
        bounds=image.getchannel("A").getbbox()
        if not bounds:raise ValueError(f"No visible source art: {alias}")
        left=top=0
        if trim and alias not in ('card_faces','draw_sources') and not alias.startswith('soul_faces_'):
            # Keep a transparent texel round filtered edges. Record the canvas
            # origin so a small HUD element still lands on the exact same pixel.
            l,t,r,b=bounds
            left,top=max(0,l-1),max(0,t-1)
            image=image.crop((left,top,min(image.width,r+1),min(image.height,b+1)))
        image.save(out/(filename+".png"))
        # Preserve the original smoky panel and gradient in the coloured
        # focus brush. The lower cache only keeps visible menu layers.
        fmt="rgba8" if alias.startswith("lcd_") else "rgba4"
        (out/(filename+".t3s")).write_text(f"-f {fmt} -z lzss {filename}.png\n",encoding="ascii")
        index.append((key_hash(alias),filename,(left,top,*viewport) if trim else ()))
        report[alias]={"file":filename+".png","primitives":items}
        if trim:
            report[alias].update(canvas=canvas,viewport=viewport,origin=(left,top))

    def emit(alias,items):
        export(alias,items,NATIVE,OUTPUT)
        if dual and menu_alias(alias):
            export("lcd_"+alias,reflow(alias,items),CANVAS,LCD)

    # Select one locale. The three logo brushes share a WidgetSwitcher.
    logo=document("WB_Title_Logo")
    switch=next(o for o in logo if o["Type"]=="WidgetSwitcher")
    switch["Properties"]["ActiveWidgetIndex"]=next(i for i,(_,c) in enumerate(w.slots(logo,switch))
                                                   if c["Name"]=="Logozn")
    buttons=["Button_NewGame","Button_Continue","Button_Setting","Button_Exit"]
    if challenge_output:
        # WB_Title.VerticalBox_0 (197, 198, 195, 196, 194). The blueprint's
        # RefreshChallengeButton normally reveals the child of slot 195.
        buttons.insert(2,"Button_Challenge")
        props(document("WB_Title"),"Button_Challenge")["Visibility"]="ESlateVisibility::Visible"
    for i,button in enumerate(buttons):
        title=deepcopy(document("WB_Title"))
        p=props(title,button)
        p["Button Style"]["Normal"]=p["Button Style"]["Hovered"]
        p["TextDefaultColor"]=p["TextNavigatedColor"]
        # The runtime version is not the template's design-time DEMO label.
        props(title,"Version")["Visibility"]="ESlateVisibility::Hidden"
        items=page("WB_Title",title)
        if battle_touch and i==0:
            from lower_menu import gallery_title
            for row in range(6):
                export("lcd_title_"+str(row),list(gallery_title(items,row)),CANVAS,LCD)
            export("lcd_gallery",[p for p in report["lcd_title_0"]["primitives"]
                                  if p["source_widget"]=="Frame"],CANVAS,LCD)
        if battle_touch:
            export("title_"+str(i),items,NATIVE,OUTPUT)
        else:
            emit("title_"+str(i),items)

    if challenge_output:
        def confirmation(alias,message,i,button):
            confirm=deepcopy(document("WB_Setting_Confirm"))
            props(confirm,"MessageText")["Text"]=message
            # A Slate border sizes to its content plus padding. The generic
            # template renderer otherwise uses the background's raw PNG size.
            props(confirm,"MessageBorder")["Background"].pop("ImageSize",None)
            box=props(confirm,"SizeBox_0")
            box["HeightOverride"]=box["MinDesiredHeight"]
            dim=props(confirm,"Dim")
            dim["Brush"]["DrawAs"]="ESlateBrushDrawType::Image"
            dim["Brush"]["TintColor"]=dim["ColorAndOpacity"]
            template=props(document("WB_TutorialDialogButton"),"Default__WB_TutorialDialogButton_C")
            selected=props(confirm,button)
            selected["Button Style"]=dict(template["Button Style"],Normal=template["Button Style"]["Hovered"])
            selected["TextDefaultColor"]=template["TextNavigatedColor"]
            emit(alias+"_"+str(i),page("WB_Setting_Confirm",confirm))
        game=props(document("WB_GameMenu"),"Default__WB_GameMenu_C")
        title_defaults=props(document("WB_Title"),"Default__WB_Title_C")
        challenge=deepcopy(props(document("WB_Setting_Confirm"),"MessageText")["Text"])
        challenge["Key"]="SYS_05BTN_TTL_081"
        for i,button in enumerate(("YesButton","NoButton")):
            confirmation("challenge_confirm",challenge,i,button)
            confirmation("pause_title",game["ConfirmTitleMessage"],i,button)
            confirmation("pause_quit",game["ConfirmQuitMessage"],i,button)
            confirmation("title_quit",title_defaults["ExitConfirmMessage"],i,button)

    # The framework supplies the level and table level as 1 in art_context.
    # Turn is separate and changes on each deal. Never paint template values.
    counter=document("WB_MainGame_RountTurnCount")
    for name in ("TextBlock_Level","TextBlock_Round"):
        p=props(counter,name)
        p["Text"]=w.text(p).replace("{0}","1")
    main=page("WB_MainGame")
    def component(items,name):
        return [p for p in items if p["source"].endswith("/"+name)]
    emit("menu_open",component(main,"WB_GameMenu_OpenButton"))
    emit("status_check",component(main,"WB_MainGame_StatusCheckButton"))
    emit("status_back",page("WB_MainGame_StatusCheck"))
    emit("round_info",[p for p in component(main,"WB_MainGame_RountTurnCount")
                       if p["source_widget"]!="TextBlock_Turn_Count"])
    if challenge_output:
        # A live level/round replaces both numeric labels on the same strip.
        emit("battle_round",[p for p in component(main,"WB_MainGame_RountTurnCount")
                             if p["source_widget"] in ("Image_29","TextBlock_Turn")])
        emit("search_round",[p for p in page("WB_SearchLevelRoundBanner")
                             if p["source_widget"]=="Image_Obi"])
        # WB_Coin is normally collapsed. Its nested guide button stays with
        # the strip, while Money_text is supplied by the current save.
        challenge=deepcopy(document("WB_MainGame"))
        props(challenge,"WB_Coin")["Visibility"]="ESlateVisibility::Visible"
        scene=page("WB_MainGame",challenge)
        coin=[p for p in scene if "/WB_Coin" in p["source"] and p["source_widget"]!="Money_text"]
        emit("challenge_coin",coin)

        # Reserve one base digit and two special/total digits for the UMG
        # auto-sized columns. Only the labels are baked into the artwork.
        bonus=deepcopy(document("WB_MainGame_DrinkDeckBonus"))
        labels={}
        for name,key,suffix,digits in (("Basic",11,"","0"),("SameAlcohol",12," ×","0.0"),
                                        ("Special",13,"","00")):
            field="TextBlock_"+name
            labels[field]=w.translations[f"SYS_05BTN_ING_{key:03}"]+" :"+suffix
            props(bonus,field)["Text"]=labels[field]+" "+digits
        props(bonus,"TextBlock_CoinBonus")["Text"]="+ 00"
        panel=[p for p in page("WB_MainGame_DrinkDeckBonus",bonus)
               if p["source_widget"]!="TextBlock_CoinBonus"]
        for item in panel:
            if item["source_widget"] in labels:item["text"]=labels[item["source_widget"]]
        hand=component(page("WB_Choise"),"WB_MainGame_HandCheckButton")
        for item in hand:
            item["tint"]=(*item["tint"][:3],round(item["tint"][3]*.2))
        guide=[p for p in scene if "/WB_MainGame_RountTurnCount" in p["source"]
               and p["source_widget"]=="OpenButton"]
        assert coin and hand and guide
        emit("challenge_bonus",coin+panel+hand+guide)
    # Each glyph uses the source face, size and slot. The bound current turn
    # comes from the same state as the script VM, never the designer's "1".
    for digit in range(10):
        props(counter,"TextBlock_Turn_Count")["Text"]=str(digit)
        emit("turn_"+str(digit),[p for p in page("WB_MainGame") if p["source_widget"]=="TextBlock_Turn_Count"])
        assert report["turn_"+str(digit)]["primitives"][0]["rect"][2]==18
    guide=document("WB_MainGame_SelectGlassGuide")
    curve=next(o["Properties"]["FloatCurve"] for o in guide if o["Type"]=="MovieSceneFloatSection"
               and "In_INST" in o["Outer"]["ObjectName"])
    assert [key["Value"] for key in curve["Times"]]==[0,9000]
    assert [key["Value"] for key in curve["Values"]]==[0,1]
    props(guide,"Overlay_Root")["RenderOpacity"]=curve["Values"][-1]["Value"]
    emit("select_glass",component(page("WB_MainGame"),"WB_MainGame_SelectGlassGuide"))
    assert not page("WB_SearchMode"),"New default search controls must be bound"
    shared=deepcopy(document("WB_SharedDialogue"))
    props(shared,"BK")["Visibility"]="ESlateVisibility::HitTestInvisible"
    emit("dialogue_shadow",[p for p in page("WB_SharedDialogue",shared) if p["source_widget"]=="BK"])
    if challenge_output:
        from trick_menu import trick_layers
        navigation_layers(w,emit)
        trick_layers(w,emit)
        if battle_touch:
            from lower_menu import table_layers
            table_layers(panel,export)
            # Keep the same ornaments and native 4:3 rails as the pause menu.
            # Only the panel is shared. The live hand, cups and text are drawn in C.
            art=report["lcd_trick_0"]["primitives"]
            frame=[p for p in art if p["source_widget"] in
                   ("Dim","BackgroundImage","Frame","HeadingFrameImage")]
            export("lcd_battle",frame,CANVAS,LCD)
            battle_cards(folder,out,export,w)
            import sys
            sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
            import soul_rules
            soul_rules.widgets(folder,out,export)
    else:
        for muted in (False,True):
            menus=menu_layers(w,muted)
            emit("sound_off" if muted else "sound_on",menus["settings_sound"])
            if not muted:emit("game_menu",menus["pause_menu"])
    # WB_ChoiseSimple instantiates these SizeBoxes in its centred VerticalBox.
    choice=document("WB_ChoiseSimpleButton")
    cdo=props(choice,"Default__WB_ChoiseSimpleButton_C")
    for name,style in (("choice","Normal"),("choice_focus","Hovered")):
        props(choice,"NavText")["Visibility"]="ESlateVisibility::Hidden"
        props(choice,"NavButton")["WidgetStyle"]["Normal"]=cdo["Button Style"][style]
        width,height=(cdo[k] for k in ("In Width Override","In Height Override"))
        root=w.resolve(choice,next(o for o in choice if o["Type"]=="WidgetTree")["Properties"]["RootWidget"])
        w.primitives=[]
        w.walk(choice,root,((NATIVE[0]-width)/2,(NATIVE[1]-height)/2,width,height),paths["WB_ChoiseSimpleButton"])
        emit(name,w.primitives)
    if battle_touch:
        from lower_menu import write_touch_regions
        write_touch_regions(out/"menu_hits.h",report)
        from gallery import write_gallery
        write_gallery(folder,out/"gallery_data.h")
    assert len({k for k,_,_ in index})==len(index)
    fmt="<I32s4H" if trim else "<I32s"
    (out/"index.bin").write_bytes(struct.pack("<8sI",b"PGSDWG02" if trim else b"PGSDWG01",len(index))+
        b"".join(struct.pack(fmt,key,file.encode(),*rect) for key,file,rect in sorted(index)))
    (out/"layouts.json").write_text(json.dumps(dict(canvas=NATIVE,viewport=OUTPUT,layers=report),
                                               ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(f"Bound {len(index)} UMG layers to {OUTPUT[0]}x{OUTPUT[1]}" + (" and 320x240" if dual else ""))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--assets",type=Path,required=True)
    parser.add_argument("--challenge-output",type=Path,help="Build the unlocked title and live round HUD here")
    parser.add_argument("--dual-menu",action="store_true",help="Also compile the lower-screen 4:3 layout")
    parser.add_argument("--battle-touch",action="store_true",help="Include the experimental battle panel")
    parser.add_argument("--draw-sheet",type=Path,help="Refresh just the shared battle texture for an embedded relink")
    args=parser.parse_args()
    if args.draw_sheet:
        w=Widgets(args.assets)
        w.render(draw_sources(args.assets,w),(512,256),(512,256)).save(args.draw_sheet)
        parser.exit()
    if args.dual_menu and not args.challenge_output:parser.error("Use a separate --challenge-output for dual menus")
    if args.battle_touch and not args.dual_menu:parser.error("Battle touch requires --dual-menu")
    compile_layers(args.assets,args.challenge_output,args.dual_menu,args.battle_touch)
