"""Verify explicit original script ordering, conditions and presentation references."""
import json
from pathlib import Path
import struct
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools/asset-converters'))
from original_events import compile_script, NODE, SCRIPT_HEADER, OPS, source_default_values, sound_record


class OriginalEvents(unittest.TestCase):
    def objects(self):
        package='/Game/Test/Script'
        def ref(i):return {'ObjectPath':package+'.'+str(i)}
        # Export1 occurs after export2 in Commands. Export order must not win.
        return [
            {'Type':'CBS_ScriptAsset','Properties':{'Commands':[ref(2),ref(1)],'SourceText':'CASE CurrentPhase <= 1'}},
            {'Type':'BCS_ChobiCommand_Dialogue','Properties':{'Auto':True,'Text':{'TableId':'Table','Key':'LINE'}}},
            {'Type':'CBS_Command_Wait','Properties':{'Seconds':2.2}},
        ]

    def compile(self,objects=None):
        return compile_script('/Game/Test/Script',objects or self.objects(),{('Table','LINE'):'原作台词'},
                              {'line':dict(id=182,seconds=4.301,package='/Game/Audio/Voice/LINE')},[])

    def test_explicit_order_not_export_order(self):
        blob,report=self.compile()
        header=SCRIPT_HEADER.unpack_from(blob)
        edge_offset=SCRIPT_HEADER.size+header[2]*NODE.size
        self.assertEqual(struct.unpack_from('<2I',blob,edge_offset),(2,1))
        self.assertEqual(report['root_export'],0)

    def test_actual_text_key_voice_and_exact_wait(self):
        blob,report=self.compile()
        dialogue=NODE.unpack_from(blob,SCRIPT_HEADER.size+NODE.size)
        wait=NODE.unpack_from(blob,SCRIPT_HEADER.size+NODE.size*2)
        self.assertEqual(dialogue[0],OPS['dialogue'])
        self.assertEqual(dialogue[8:10],(183,4301))
        self.assertEqual(wait[8],2200)
        self.assertIn('原作台词'.encode(),blob)
        self.assertEqual(report['unsupported'],[])

    def test_unsupported_logic_remains_explicit(self):
        objects=self.objects()+[{'Type':'BCS_ChobiCommand_UnknownLogic','Properties':{'Value':4}}]
        blob,report=self.compile(objects)
        node=NODE.unpack_from(blob,SCRIPT_HEADER.size+NODE.size*3)
        self.assertEqual(node[0],OPS['unknown'])
        self.assertEqual(report['unsupported'][0]['type'],'BCS_ChobiCommand_UnknownLogic')
        self.assertIn(b'"Value":4',blob)

    def test_missing_condition_default_uses_original_source_evidence(self):
        objects=[{'Type':'BCS_ChobiCondition_CurrentPhase','Properties':{'Op':'::LessOrEqual'}},
                 {'Type':'BCS_ChobiCondition_CurrentPhase','Properties':{'Op':'::LessOrEqual','Value':3}}]
        self.assertEqual(source_default_values(objects,'CASE CurrentPhase <= 1\nCASE CurrentPhase <= 3'),{0:1})
        self.assertEqual(source_default_values(objects,'CASE CurrentPhase <= 1\nCASE CurrentPhase <= 2'),{})

    def test_external_export_reference_is_rejected(self):
        objects=self.objects()
        objects[0]['Properties']['Commands']=[{'ObjectPath':'/Game/Other.Script.4'}]
        with self.assertRaises(ValueError):self.compile(objects)

    def test_two_sound_exports_keep_explicit_object_identity(self):
        values={str(i):dict(id=i,package='/Game/Audio/Pair',export=name) for i,name in enumerate(('Left','Right'))}
        self.assertEqual(sound_record({'AssetPathName':'/Game/Audio/Pair.Right'},values)['id'],1)
        self.assertIsNone(sound_record({'AssetPathName':'/Game/Audio/Pair.Unknown'},values))


if __name__=='__main__':unittest.main()
