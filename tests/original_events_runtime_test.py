"""Compile and exercise the actual event VM with synthetic source graphs."""
import os
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools/asset-converters'))
from original_events import compile_script,SCRIPT_RECORD,ANIMATION_RECORD,CHOOSER_RECORD

with TemporaryDirectory(prefix='events-',dir=ROOT/'build/tmp') as temp:
    folder=Path(temp)
    (folder/'scripts').mkdir()
    def ref(i):return {'ObjectPath':'/Game/Test/Script.'+str(i)}
    def dialogue(text,auto=True):return {'Type':'BCS_ChobiCommand_Dialogue','Properties':{'Auto':auto,'Text':{'SourceString':text}}}
    scripts={
        'Order':[
            {'Type':'CBS_ScriptAsset','Properties':{'Commands':[ref(2),ref(1)]}},
            {'Type':'BCS_ChobiCommand_Dialogue','Properties':{'Auto':True,'Text':{'TableId':'Test','Key':'VOICE'}}},
            {'Type':'CBS_Command_Wait','Properties':{'Seconds':2.2}},
        ],
        'Branch':[
            {'Type':'CBS_ScriptAsset','Properties':{'Commands':[ref(1)],'SourceText':'CASE CurrentPhase <= 1'}},
            {'Type':'CBS_Command_Switch','Properties':{'Cases':[ref(2),ref(3)]}},
            {'Type':'CBS_Command_Case','Properties':{'Conditions':[ref(4)],'Commands':[ref(5)]}},
            {'Type':'CBS_Command_Case','Properties':{'Commands':[ref(6)]}},
            {'Type':'BCS_ChobiCondition_CurrentPhase','Properties':{'Op':'::LessOrEqual'}},
            dialogue('first branch'),dialogue('other branch'),
        ],
        'Manual':[{'Type':'CBS_ScriptAsset','Properties':{'Commands':[ref(1)]}},dialogue('manual',False)],
        'Unknown':[{'Type':'CBS_ScriptAsset','Properties':{'Commands':[ref(1)]}}, {'Type':'BCS_ChobiCommand_UnknownLogic'}],
        'Fade':[{'Type':'CBS_ScriptAsset','Properties':{'Commands':[ref(1),ref(2),ref(3)]}},
                {'Type':'BCS_ChobiCommand_FadeOut','Properties':{'duration':2}},
                {'Type':'BCS_ChobiCommand_WaitCameraFade'},dialogue('after fade')],
        'Choice':[
            {'Type':'CBS_ScriptAsset','Properties':{'Commands':[ref(1),ref(2)],'SourceText':'CASE ResultIndex == 0\nCASE ResultIndex == 1'}},
            {'Type':'BCS_ChobiCommand_WaitChoice','Properties':{'Choices':[{'SourceString':'first option'},{'SourceString':'second option'}]}},
            {'Type':'CBS_Command_Switch','Properties':{'Cases':[ref(3),ref(4)]}},
            {'Type':'CBS_Command_Case','Properties':{'Conditions':[ref(5)],'Commands':[ref(7)]}},
            {'Type':'CBS_Command_Case','Properties':{'Conditions':[ref(6)],'Commands':[ref(8)]}},
            {'Type':'CBS_Condition_ResultIndex','Properties':{'Value':0}},
            {'Type':'CBS_Condition_ResultIndex','Properties':{}},
            dialogue('selected first'),dialogue('selected second'),
        ],
        'Sync':[
            {'Type':'CBS_ScriptAsset','Properties':{'Commands':[ref(1),ref(2),ref(3)]}},
            {'Type':'BCS_ChobiCommand_PlaySE','Properties':{'Sound':{'Path':{'AssetPathName':'/Game/Audio/Voice/VOICE.VOICE'}}}},
            {'Type':'CBS_Command_Wait','Properties':{'Seconds':1}},
            {'Type':'BCS_ChobiCommand_VoiceSyncDialogue','Properties':{'Auto':True,'Text':{'TableId':'Test','Key':'VOICE'}}},
        ],
    }
    entries=[]
    # The shipped Chobi scripts compare ResultIndex with 1..N. Retain the
    # zero-based fixture above for other script packs.
    from copy import deepcopy
    one=deepcopy(scripts["Choice"])
    one[0]["Properties"]["SourceText"]="CASE ResultIndex == 1\nCASE ResultIndex == 2"
    for j in (5,6):one[j]["Properties"]["Value"]=j-4
    scripts["OneBased"]=one
    scripts["Signals"]=[
        {'Type':'CBS_ScriptAsset','Properties':{'Commands':[ref(1),ref(2),ref(3),ref(4)]}},
        {'Type':'BCS_ChobiCommand_WaitNext'},
        {'Type':'BCS_ChobiCommand_WaitEvent','Properties':{'Tag':{'TagName':'test.open'}}},
        {'Type':'BCS_ChobiCommand_WaitSelectGlass'},
        dialogue("finished")]
    for index,(name,objects) in enumerate(scripts.items()):
        blob,_=compile_script('/Game/Test/Script',objects,{('Test','VOICE'):'source line'},
                              {'voice':dict(id=182,seconds=4.301,package='/Game/Audio/Voice/VOICE',category='Voice')},[])
        filename=f'{index:016x}'
        (folder/'scripts'/f'{filename}.evb').write_bytes(blob)
        entries.append(SCRIPT_RECORD.pack(name.encode(),filename.encode()))
    (folder/'index.bin').write_bytes(struct.pack('<8s2I',b'PGSDEVI1',len(entries),SCRIPT_RECORD.size)+b''.join(entries))
    record=ANIMATION_RECORD.pack(b'/Game/Anim/Test',b'Fam/test.mp4',b'',b'',b'',0,1000,1)
    row=CHOOSER_RECORD.pack(b'Bacchus.Anim.Test',0,4,1,5,0,100,-1,0)
    (folder/'animations.bin').write_bytes(struct.pack('<8s4I',b'PGSDAN01',1,1,ANIMATION_RECORD.size,CHOOSER_RECORD.size)+record+row)
    exe=folder/'test.exe'
    subprocess.run(['gcc','-std=c11','-O2','-Wall','-Wextra','-Werror','-Itests/events_stubs','-Isource',
                    'source/original_events.c','source/original_presentation.c','tests/original_events_runtime_test.c','-lm','-o',str(exe)],cwd=ROOT,check=True)
    env=dict(os.environ,PGSD_EVENT_ASSETS=str(folder))
    subprocess.run([str(exe)],cwd=ROOT,env=env,check=True)
