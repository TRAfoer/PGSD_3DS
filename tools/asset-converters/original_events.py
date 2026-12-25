"""Compile original presentation graphs, localized text and Fam chooser rows."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/inspection"))
from zen_inventory import IoStore
from content_checks import table as read_text_table
from original_properties import Properties

OPS = {"unknown": 0, "root": 1, "comment": 2, "dialogue": 3, "wait": 4,
       "if": 5, "switch": 6, "case": 7, "random": 8, "weight": 9,
       "condition": 10, "sound": 11, "bgm": 12, "stop_bgm": 13,
       "animation": 14, "run": 15, "label": 16, "jump": 17, "wait_input": 18,
       "image": 19, "movie": 20, "presentation": 21, "script_time": 22, "choice": 23}
PRESENT = {"fade":1,"dark":2,"camera_offset":3,"fov":4,"shake":5,"image":6,"hide_image":7,
           "image_move":8,"fullscreen":9,"hide_fullscreen":10,"player":11,"hide_player":12,
           "ui":13,"bgm_volume":14,"wait_fade":15,"dialogue_position":16,"world":17,
           "vignette":19,"dof":20,"sublevel":21,"fam_visible":22,"pause_movie":23,"wait_movie_time":24,"wait_movie":25,
           "comic":26,"player_location":27,"player_rotation":28,"drunk_enabled":29,"drunk_level":30}
UI_BITS = {"Board":1,"MainGameHud":2,"CoinUI":4,"Coin":4,"Frame":8,"BlackBelt":16,
           "InputGuide":32,"SelectGlassGuide":32,"Tutorial":64,"Ending":128,"GrowthScreen":256,
           "GrowthScreenLeftOnly":256,"LevelUp":512,"OverkillBonus":1024,"TipsList":2048}
VARS = {"CurrentPhase": 0, "GameLevel": 1, "FamTableLevel": 2, "CurrentTurn": 3,
        "RemainLife": 4, "FamAlcoholPercent": 5, "ResultIndex": 6,
        "ChallengeMode": 7, "AfterRetry": 8, "DemoBuild": 9, "LevelAdvanced": 10,
        "FamInRoom": 11, "FamDefeatSealedOnCheer": 12, "FamOverkill": 13,
        "KeyItemSpitOnWin": 14, "KeyItemsReturnOnWin": 15, "AdvanceConditionMetOnWin": 16,
        "FamRetreatOnWin": 17, "BarDrinkUsed": 18, "SearchResumed": 19,
        "LoseSearch": 20, "CanResumeSearch": 21}
COMPARE = {"Equal": 0, "Equals": 0, "NotEqual": 1, "Less": 2, "LessOrEqual": 3,
           "Greater": 4, "GreaterOrEqual": 5}
NODE = struct.Struct("<17I")
SCRIPT_HEADER = struct.Struct("<8s6I")
SCRIPT_RECORD = struct.Struct("<160s20s")
ANIMATION_RECORD = struct.Struct("<160s160s160s20s20s3I")
CHOOSER_RECORD = struct.Struct("<128s8i")


def fnv(text):
    value = 2166136261
    for byte in text.encode("utf8"):
        value = ((value ^ byte) * 16777619) & 0xffffffff
    return value


def asset_path(value):
    if isinstance(value, str):
        return value.split(".", 1)[0] if value.startswith("/Game/") else value
    if isinstance(value, dict):
        for key in ("ObjectPath", "AssetPathName"):
            if isinstance(value.get(key), str):
                return asset_path(value[key])
        for child in value.values():
            found = asset_path(child)
            if found and found.startswith("/Game/"):
                return found
    return ""


def raw_asset_path(value):
    if isinstance(value,str):return value if value.startswith('/Game/') else ''
    if isinstance(value,dict):
        for key in ('AssetPathName','ObjectPath'):
            if isinstance(value.get(key),str):return value[key]
        for child in value.values():
            found=raw_asset_path(child)
            if found:return found
    return ''


def sound_record(value,voices):
    package=asset_path(value)
    candidates={record['id']:record for record in voices.values() if record['package']==package}
    if len(candidates)==1:return next(iter(candidates.values()))
    export=raw_asset_path(value).rsplit('.',1)[-1]
    return next((record for record in candidates.values() if record.get('export')==export),None)


def reference_index(value, package):
    path = value.get("ObjectPath", "") if isinstance(value, dict) else ""
    prefix, _, number = path.rpartition(".")
    if prefix != package or not number.isdigit():
        raise ValueError(f"Expected local explicit export reference: {path}")
    return int(number)


def decode_texts(game):
    toc = game / game.name / "Content/Paks" / (game.name + "-Windows.utoc")
    store = IoStore(toc)
    result, reports = {}, []
    with store.ucas.open("rb") as handle:
        for index, path in sorted(store.paths.items()):
            if "/Content/Bacchus/Text/" not in path or not path.endswith(".uasset"):
                continue
            chunk = store.read(handle, index)
            header, = struct.unpack_from("<I", chunk, 4)
            languages, rows = read_text_table(chunk[header:])
            language, = (i for i, code in enumerate(languages) if code.casefold() == "zh-hans")
            name = path.rsplit("/", 1)[-1].removesuffix(".uasset")
            for key, cells in rows:
                result[(name, key)] = cells[language]
            reports.append(dict(table=name, rows=len(rows), language=languages[language],
                                source_blake3_20=store.chunks[index][3].hex()))
    return result, reports


def source_default_values(objects, source):
    """Recover omitted numeric defaults only when original DSL makes them unique."""
    missing, declared = defaultdict(list), defaultdict(Counter)
    for index, obj in enumerate(objects):
        typename = obj.get("Type", "")
        prefix = "BCS_ChobiCondition_"
        if not typename.startswith(prefix) and typename!='CBS_Condition_ResultIndex':
            continue
        name = typename.removeprefix(prefix).removeprefix('CBS_Condition_')
        props = obj.get("Properties", {})
        operation = props.get("Op", "::Equal").split("::")[-1]
        if "Value" in props:
            declared[(name, operation)][str(props["Value"])] += 1
        elif name in VARS and name not in tuple(VARS)[7:]:
            missing[(name, operation)].append(index)
    symbols = {"==": "Equal", "!=": "NotEqual", "<": "Less", "<=": "LessOrEqual", ">": "Greater", ">=": "GreaterOrEqual"}
    values = defaultdict(Counter)
    for name, symbol, number in re.findall(r"\b([A-Za-z][A-Za-z0-9_]*)\s*(==|!=|<=|>=|<|>)\s*(-?\d+)", source):
        values[(name, symbols[symbol])][number] += 1
    recovered = {}
    for key, indices in missing.items():
        remaining = values[key] - declared[key]
        if len(remaining) == 1 and sum(remaining.values()) >= len(indices):
            recovered.update((index, int(next(iter(remaining)))) for index in indices)
    return recovered


def compile_script(package, objects, texts, voices, animations, movie_durations=None):
    root, = (i for i, obj in enumerate(objects) if obj.get("Type") == "CBS_ScriptAsset")
    source = objects[root].get("Properties", {}).get("SourceText", "")
    recovered = source_default_values(objects, source)
    wait_values = Counter(float(value) for value in re.findall(r"(?m)^\s*@Wait\s+([0-9]+(?:\.[0-9]+)?)", source))
    declared_waits = Counter(float(obj.get("Properties", {})["Seconds"]) for obj in objects
                             if obj.get("Type") == "CBS_Command_Wait" and "Seconds" in obj.get("Properties", {}))
    remaining_waits = wait_values - declared_waits
    default_wait = next(iter(remaining_waits)) if len(remaining_waits) == 1 else None
    duration_defaults = {}
    for typename in {obj.get('Type','') for obj in objects}:
        command=typename.removeprefix('BCS_ChobiCommand_')
        values=Counter(float(value) for value in re.findall(r'(?m)^\s*@'+re.escape(command)+r'\s+([0-9]+(?:\.[0-9]+)?)',source))
        declared=Counter(float(obj.get('Properties',{})['duration']) for obj in objects
                         if obj.get('Type')==typename and 'duration' in obj.get('Properties',{}))
        remaining=values-declared
        if len(remaining)==1:duration_defaults[typename]=next(iter(remaining))
    pool = bytearray(b"\0")
    offsets = {"": 0}
    edges, nodes, unsupported = [], [], []

    def string(value):
        value = str(value or "")
        if value not in offsets:
            offsets[value] = len(pool)
            pool.extend(value.encode("utf8") + b"\0")
        return offsets[value]

    for index, obj in enumerate(objects):
        typename, props = obj.get("Type", "unknown"), obj.get("Properties", {})
        node = [0] * 17
        node[15] = string(typename)
        groups, op = [], "unknown"
        command = typename.removeprefix('BCS_ChobiCommand_').removeprefix('BP_ChobiCommand_').removesuffix('_C')
        presentation, values, resource, presentation_flags = None, [0.0]*8, '', 0
        duration=float(props.get('duration',props.get('Duration',duration_defaults.get(typename,0))))
        values[4]=duration*1000
        if command in ('FadeIn','FadeOut','WhiteOut','HideWhiteOut','ComicBlackOut','HideComicBlackOut'):
            presentation='fade'
            color=props.get('Color',{})
            white=command in ('WhiteOut','HideWhiteOut')
            values[:3]=[color.get(c,255 if white else 0)/255 for c in 'RGB']
            values[3]=0 if command in ('FadeIn','HideWhiteOut','HideComicBlackOut') else color.get('A',255)/255
            presentation_flags=4 if props.get('Wait',command in ('FadeIn','FadeOut')) else 0
        elif command in ('SetScreenDark','ResetScreenDark'):
            presentation='dark';values[0]=float(props.get('DarkAdd',0))
        elif command in ('SetCameraOffset','ResetCameraOffset'):
            presentation='camera_offset';offset=props.get('Location',{})
            values[:3]=[float(offset.get(c,0)) for c in 'XYZ']
            values[5:8]=[float(props.get('Rotation',{}).get(c,0)) for c in ('Pitch','Yaw','Roll')]
            presentation_flags=(4 if props.get('Wait',False) else 0)|(32 if props.get('OverrideLocation',True) else 0)
            if command=='ResetCameraOffset' or 'Rotation' in props or props.get('OverrideRotation',False):presentation_flags|=16
        elif command=='SetCameraFOV':presentation='fov';values[3]=float(props.get('FOV',90))
        elif command=='CameraShake':presentation='shake';resource=asset_path(props.get('Rig'))
        elif command=='SetBGMVolume':presentation='bgm_volume';values[0]=float(props.get('Volume',1))
        elif command=='WaitCameraFade':presentation='wait_fade'
        elif command in ('SetVignette','ResetVignette'):
            presentation='vignette';values[0]=float(props.get('Intensity',0))
        elif command in ('SetDepthOfField','ResetDepthOfField'):
            presentation='dof';values[0]=float(props.get('Fstop',0))
        elif command in ('ChangeComicImage','ShowScreenImage','ShowComicImageOverlay'):
            presentation='image';resource=asset_path(props.get('Image'))
        elif command in ('HideScreenImage','HideComicImage','HideComicImageOverlay'):
            presentation='hide_image'
        elif command=='MoveComicImage':
            presentation='image_move';values[:2]=[float(props.get('Offset',{}).get(c,0)) for c in 'XY']
            values[2]=float(props.get('Scale',1))
        elif command=='SetComicDialoguePosition':
            presentation='dialogue_position';values[:2]=[float(props.get('Position',{}).get(c,0)) for c in 'XY']
        elif command in ('PlayMovie','PlayFullscreenMovie','PlaySkillMovie'):
            presentation='fullscreen';resource=asset_path(props.get('Movie'))
            if '/Movie/' in resource:resource=resource.split('/Movie/',1)[1]+'.mp4'
            presentation_flags=(4 if props.get('Wait',True) else 0)|(8 if props.get('Loop',False) else 0)
            media=next((a for a in animations if a['source']==resource),None)
            if media:values[4]=media['duration_ms']
            if movie_durations and resource in movie_durations:values[4]=movie_durations[resource]
            node[10]=string(asset_path(props.get('Script')))
        elif command in ('HideFullscreenMovie','StopMovie'):
            presentation='hide_fullscreen'
        elif command=='PauseMovie':presentation='pause_movie';values[0]=float(props.get('Pause',True))
        elif command=='WaitMovieTime':presentation='wait_movie_time';values[0]=float(props.get('Seconds',0))*1000
        elif command=='WaitFullscreenMovie':presentation='wait_movie'
        elif command=='PlayPlayerAnim':
            presentation='player';path=asset_path(props.get('Anim'))
            resource=hashlib.sha1(path.encode()).hexdigest()[:16] if path else ''
            values[0]=float(props.get('MaxFrame',-1));values[1]=float(props.get('AutoRemove',True));values[2]=float(props.get('Loop',False))
        elif command=='HidePlayerAnim':presentation='hide_player'
        elif command in ('ShowSearchFam','HideSearchFam'):
            presentation='fam_visible';values[0]=float(command.startswith('Show'))
        elif command in ('StartComic','StartComicNoSkip','EndComic'):
            presentation='comic';values[0]=float(command!='EndComic');values[1]=float(command!='StartComicNoSkip')
        elif command=='SetPlayerLocation':
            presentation='player_location';values[:3]=[float(props.get('Location',{}).get(c,0)) for c in 'XYZ']
        elif command=='SetPlayerRotation':
            presentation='player_rotation';values[:3]=[float(props.get('Rotation',{}).get(c,0)) for c in ('Pitch','Yaw','Roll')]
        elif command=='EnableDrunkEffect':presentation='drunk_enabled';values[0]=float(props.get('Enabled',True))
        elif command=='SetDrunkEffectLevel':presentation='drunk_level';values[0]=float(props.get('Level',0))
        elif command in ('ShowSubLevel','HideSubLevel'):
            presentation='sublevel';resource=asset_path(props.get('Level'));values[0]=float(command.startswith('Show'))
        elif command.startswith(('Show','Hide')) and command.removeprefix('Show').removeprefix('Hide') in UI_BITS:
            presentation='ui';values[0]=UI_BITS[command.removeprefix('Show').removeprefix('Hide')]
            values[1]=float(command.startswith('Show'));resource=asset_path(props) or command
        if typename == "CBS_ScriptAsset": op, groups = "root", ["Commands"]
        elif typename in ("CBS_Command_Comment", "CBS_Command_Log"): op = "comment"
        elif typename in ("BCS_ChobiCommand_Dialogue", "BCS_ChobiCommand_DialogueNoVoice", "BCS_ChobiCommand_VoiceSyncDialogue"):
            op = "dialogue"
            value = props.get("Text", {})
            if isinstance(value, dict):
                key = value.get("Key", "")
                text = texts.get((value.get("TableId", ""), key), value.get("SourceString") or value.get("LocalizedString") or "")
            else: key, text = "", value
            node[12], node[13] = string(text), string(key)
            voice = voices.get(key.casefold()) if typename != "BCS_ChobiCommand_DialogueNoVoice" else None
            explicit = asset_path(props.get("Voice"))
            if explicit:
                voice = next((v for v in voices.values() if v["package"] == explicit), None)
            if voice:
                node[8] = voice["id"] + 1
                node[9] = round(voice["seconds"] * 1000)
                node[14] = string(voice["package"])
            else:
                node[9] = max(250, len(text) * 45)
            node[1] = 2 if props.get("Auto", False) else 0
            if typename=='BCS_ChobiCommand_VoiceSyncDialogue':node[1]|=32
        elif typename == "CBS_Command_Wait":
            seconds = props.get("Seconds", default_wait)
            if seconds is not None:
                op = "wait"
                node[8] = round(float(seconds)*1000)
        elif typename == 'BCS_ChobiCommand_WaitScriptTime':
            op='script_time';node[8]=round(float(props.get('Seconds',duration_defaults.get(typename,0)))*1000)
        elif typename == "CBS_Command_If": op, groups = "if", ["Conditions", "ThenCommands", "ElseCommands"]
        elif typename == "CBS_Command_Switch": op, groups = "switch", ["Cases"]
        elif typename == "CBS_Command_Case": op, groups = "case", ["Conditions", "Commands"]
        elif typename == "CBS_Command_Random": op, groups = "random", ["Candidates"]
        elif typename == "CBS_Command_Weight":
            op, groups = "weight", ["Commands"]
            node[8] = max(1, round(float(props.get("Weight", 1))*1000))
        elif typename.startswith("BCS_ChobiCondition_") or typename == "CBS_Condition_ResultIndex":
            variable = typename.removeprefix("BCS_ChobiCondition_").removeprefix("CBS_Condition_")
            if variable in VARS:
                op = "condition"
                node[8] = VARS[variable]
                node[9] = COMPARE.get(props.get("Op", "::Equal").split("::")[-1], 0)
                if "Value" in props: node[10] = int(props["Value"]) & 0xffffffff
                elif VARS[variable] >= 7: node[10] = 1
                elif index in recovered: node[10] = recovered[index] & 0xffffffff
                else: op = "unknown"
                node[1] = int(props.get("bNegate", False))
        elif typename in ("BCS_ChobiCommand_PlaySE", "BCS_ChobiCommand_PlayBGM"):
            op = "bgm" if typename.endswith("PlayBGM") else "sound"
            sound = asset_path(props.get("Sound"))
            voice = sound_record(props.get('Sound'),voices)
            if voice:
                node[8], node[9] = voice["id"] + 1, round(voice["seconds"] * 1000)
                node[11]=int(voice.get('category')=='Voice')
            node[14] = string(sound)
            node[1] = 4 if props.get("Wait", False) else 0
        elif typename == "BCS_ChobiCommand_StopBGM": op = "stop_bgm"
        elif typename in ("BCS_ChobiCommand_PlayFamAnim", "BCS_ChobiCommand_PlaySearchFamAnim", "BCS_ChobiCommand_PlayFamAnimNoVoice", "BCS_ChobiCommand_PlayFamAnimKeepCamera"):
            op = "animation"
            value = props.get("Anim", {})
            tag = value.get("Tag", {}).get("TagName", "") if isinstance(value, dict) else ""
            node[14] = string(tag or asset_path(value))
            node[1] = 4 if props.get("Wait", True) else 0
            if typename.endswith('PlayFamAnimNoVoice'):node[1]|=16
        elif typename == "CBS_Command_RunScript":
            op, groups = "run", ["SubCommands"]
            node[14] = string(asset_path(props.get("Script")))
        elif typename == "CBS_Command_Label":
            op = "label"
            node[14] = string(props.get("Name", ""))
        elif typename == "CBS_Command_Jump":
            op = "jump"
            node[14] = string(props.get("Label", ""))
            path = props.get("TargetPath", [])
            if len(path) == 1 and path[0].get("Section") == "None":
                node[8] = int(path[0]["Index"]) + 1
        elif typename in ("BCS_ChobiCommand_WaitNext", "BCS_ChobiCommand_WaitConfirm", "BCS_ChobiCommand_AcceptDialogue"):
            op = "wait_input"
        elif typename in ('BCS_ChobiCommand_WaitChoice','BCS_ChobiCommand_WaitChoiceWithHelp'):
            selections=props.get('Choices',[])
            if 1<=len(selections)<=8:
                op='choice';entries=[]
                for option,value in enumerate(selections):
                    label=texts.get((value.get('TableId',''),value.get('Key','')),value.get('SourceString') or value.get('LocalizedString') or '')
                    help_value=props.get('Help',[])
                    entries.append((string(label),string(help_value[option] if option<len(help_value) else '')))
                node[8],node[9]=len(entries),len(pool)
                pool.extend(b''.join(struct.pack('<2I',*entry) for entry in entries))
                node[14]=string(asset_path(props.get('Widget')))
        elif typename in ("BCS_ChobiCommand_ChangeComicImage", "BCS_ChobiCommand_ShowScreenImage"):
            op = "image"
            node[14] = string(asset_path(props))
        elif typename in ("BCS_ChobiCommand_PlayMovie", "BCS_ChobiCommand_PlayFullscreenMovie"):
            op = "movie"
            node[14] = string(asset_path(props))
            node[1] = 4 if props.get("Wait", True) else 0
        if presentation:
            op='presentation';node[1]=presentation_flags
            node[8],node[9]=PRESENT[presentation],len(pool)
            pool.extend(struct.pack('<8f',*values))
            node[14]=string(resource)
        if op == "unknown":
            unsupported.append(dict(export=index, type=typename, properties=props))
            node[16] = string(json.dumps(props, ensure_ascii=False, separators=(",", ":")))
        node[0] = OPS[op]
        for group, property_name in enumerate(groups):
            references = props.get(property_name, [])
            node[2+group*2], node[3+group*2] = len(edges), len(references)
            edges.extend(reference_index(ref, package) for ref in references)
        nodes.append(node)
    if any(edge >= len(nodes) for edge in edges):
        raise ValueError(f"Script reference outside exports: {package}")
    blob = SCRIPT_HEADER.pack(b"PGSDEV01", 1, len(nodes), len(edges), len(pool), root, NODE.size)
    blob += b"".join(NODE.pack(*node) for node in nodes)
    blob += struct.pack(f"<{len(edges)}I", *edges) + pool
    return blob, dict(package=package, root_export=root, nodes=len(nodes), edges=len(edges),
                      recovered_source_defaults=recovered, unsupported=unsupported,
                      source_export_graph_sha256=hashlib.sha256(json.dumps(objects, ensure_ascii=False).encode()).hexdigest())


def compile_animations(properties, out, media):
    animations, by_package = [], {}
    for package in sorted(properties.packages):
        for obj in properties.package(package):
            if obj.get("Type") != "BCS_FamAnimationDataAsset": continue
            p = obj.get("Properties", {})
            data = p.get("FamAnimationData", {})
            source = properties.object(data.get("MediaSource"))
            path = source.get("Properties", {}).get("FilePath", "") if source else ""
            path = path.split("/Movie/", 1)[-1] if "/Movie/" in path else ""
            clip = next((c for c in media["clips"] if c["source"] == path), None)
            front, back = asset_path(data.get("FlipbookFront")), asset_path(data.get("FlipbookBack"))
            sprite_duration = 0
            for flipbook in (front, back):
                exported = properties.package(flipbook) if flipbook else []
                if exported:
                    flip = exported[0].get("Properties", {})
                    fps = flip.get("FramesPerSecond", 15.0)
                    duration = sum(frame.get("FrameRun", 1) for frame in flip.get("KeyFrames", [])) / fps
                    sprite_duration = max(sprite_duration, round(duration*1000))
            loop = data.get("MediaPlayerOptions", {}).get("Loop", "").endswith("::Enabled") or data.get("bLooping", False)
            script = asset_path(p.get("Script"))
            record = dict(package=package, source=path, script=script, loop=loop,
                          duration_ms=round(clip["duration_120hz"] * 1000 / 120) if clip else sprite_duration,
                          front_id=hashlib.sha1(front.encode()).hexdigest()[:16] if front else "",
                          back_id=hashlib.sha1(back.encode()).hexdigest()[:16] if back else "",
                          front_package=front, back_package=back,
                          supported=clip is not None or bool(front or back), original_properties=p)
            by_package[package] = len(animations)
            animations.append(record)
    rows = []
    chooser = properties.package("/Game/Bacchus/Gameplay/Character/Fam/Anim/CT_MovieSource_Fam_V3")

    def descend(index, tags, limits, depth=0):
        if depth > 8: raise ValueError("Chooser cycle or excessive depth")
        props = chooser[index].get("Properties", {})
        for row_index, result in enumerate(props.get("CookedResults", [])):
            row_tags, row_limits = tags, list(limits)
            valid = True
            for column in props.get("ColumnsStructs", []):
                chain = column.get("InputValue", {}).get("Binding", {}).get("PropertyBindingChain", [])
                if not chain:
                    cells = column.get("RowValues", [])
                    if row_index < len(cells) and isinstance(cells[row_index], list):
                        cell_tags = set(cells[row_index])
                        row_tags = cell_tags if row_tags is None else row_tags & cell_tags
                elif chain[0] in ("AlcoholCurrent", "CurrentGameLevel", "CurrentPhase"):
                    cell = column["RowValues"][row_index]
                    offset = {"CurrentPhase": 0, "CurrentGameLevel": 2, "AlcoholCurrent": 4}[chain[0]]
                    lower = (-2147483647 if cell.get("bNoMin", False) else round(cell["min"])) if isinstance(cell, dict) else round(cell)
                    upper = (2147483647 if cell.get("bNoMax", False) else round(cell["max"])) if isinstance(cell, dict) else round(cell)
                    row_limits[offset] = max(row_limits[offset], lower)
                    row_limits[offset+1] = min(row_limits[offset+1], upper)
                elif chain[0] == "bIsMultipleOfTenRound":
                    value = column["RowValuesWithAny"][row_index].split("::")[-1]
                    row_limits[6] = {"MatchAny": -1, "MatchFalse": 0, "MatchTrue": 1}[value]
                else: valid = False
            if not valid or row_tags == set(): continue
            if "Chooser" in result:
                descend(reference_index(result["Chooser"], "/Game/Bacchus/Gameplay/Character/Fam/Anim/CT_MovieSource_Fam_V3"), row_tags, row_limits, depth+1)
            else:
                package = asset_path(result.get("Asset"))
                if package not in by_package: continue
                for tag in sorted(row_tags or []): rows.append((tag, row_limits + [by_package[package]]))
    descend(0, None, [-2147483647,2147483647]*3 + [-1])
    binary = struct.pack("<8s4I", b"PGSDAN01", len(animations), len(rows), ANIMATION_RECORD.size, CHOOSER_RECORD.size)
    for a in animations:
        binary += ANIMATION_RECORD.pack(a["package"].encode(), a["source"].encode(), a["script"].encode(),
                                        a["front_id"].encode(), a["back_id"].encode(),
                                        int(a["loop"]), a["duration_ms"], int(a["supported"]))
    for tag, values in rows: binary += CHOOSER_RECORD.pack(tag.encode(), *values)
    (out / "animations.bin").write_bytes(binary)
    (out / "animations.json").write_text(json.dumps(dict(assets=animations, chooser_rows=rows), ensure_ascii=False, indent=2)+"\n", encoding="utf8")
    return animations, rows


def convert(game, out):
    out = Path(out).resolve()
    properties = Properties(out / "properties")
    events = out / "events"
    (events / "scripts").mkdir(parents=True, exist_ok=True)
    texts, text_reports = decode_texts(Path(game).resolve())
    audio = json.loads((out / "audio/index.json").read_bytes())
    voices = {record["resource"].casefold():record for record in audio["records"]}
    for record in audio['records']:voices.setdefault(record['package'].rsplit('/',1)[-1].casefold(),record)
    media = json.loads((out / "media/index.json").read_bytes())
    animations, chooser_rows = compile_animations(properties, events, media)
    script_records, reports = [], []
    for package in sorted(properties.packages):
        objects = properties.package(package)
        if not any(obj.get("Type") == "CBS_ScriptAsset" for obj in objects): continue
        binary, report = compile_script(package, objects, texts, voices, animations,
                                       {clip['source']:round(clip['duration_120hz']*1000/120) for clip in media['clips']})
        file_id = hashlib.sha1(package.encode()).hexdigest()[:16]
        (events / "scripts" / (file_id + ".evb")).write_bytes(binary)
        (events / "scripts" / (file_id + ".json")).write_text(json.dumps(dict(source_objects=objects, **report), ensure_ascii=False, indent=2)+"\n", encoding="utf8")
        script_records.append((package, file_id))
        reports.append(report)
    index = struct.pack("<8s2I", b"PGSDEVI1", len(script_records), SCRIPT_RECORD.size)
    index += b"".join(SCRIPT_RECORD.pack(package.encode(), file_id.encode()) for package, file_id in script_records)
    (events / "index.bin").write_bytes(index)
    unsupported = Counter(item["type"] for script in reports for item in script["unsupported"])
    report = dict(scripts=len(reports), script_nodes=sum(r["nodes"] for r in reports),
                  animation_assets=len(animations), playable_movie_assets=sum(bool(a["source"]) for a in animations),
                  playable_flipbook_assets=sum(bool(a["front_id"] or a["back_id"]) for a in animations),
                  chooser_rows=len(chooser_rows), text_tables=text_reports, localized_keys=len(texts),
                  voice_key_candidates=sum(key.casefold() in voices for _, key in texts),
                  unsupported_types=dict(unsupported), script_reports=reports,
                  notes=["Ordering and branches use explicit object references, never export order.",
                         "Unimplemented commands stop the runtime VM unless a host adapter explicitly handles them.",
                         "Voice defaults match text keys against the original configured voice directory; explicit Voice paths take precedence."])
    (events / "coverage.json").write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
    (events / "text-zh-hans.json").write_text(json.dumps({table+":"+key:value for (table,key),value in texts.items()}, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
    print(f"Original events: {len(reports)} scripts, {report['script_nodes']} objects, {len(animations)} animation assets, {len(texts)} localized rows")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / ".local/original-full")
    args = parser.parse_args()
    convert(args.game, args.out)
