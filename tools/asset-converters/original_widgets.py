"""Compile original UMG template layouts from fully decoded local properties.

Canvas anchors, slot alignment, source brushes and fonts are retained. This
exports static templates; Blueprint event graphs and state bindings are kept in
the source dump and are not presented as an implemented UMG virtual machine.
"""
from copy import deepcopy
from functools import lru_cache
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct

from PIL import Image, ImageDraw, ImageFont, ImageChops

from original_ui import key_hash

ROOT = Path(__file__).resolve().parents[2]
NATIVE = (1920,1080)
OUTPUT = (400,225)
TEXT_TYPES = ("TextBlock","RichTextBlock","BCS_FitTextBlock")


def package_ref(value):
    path = value.get("ObjectPath","") if isinstance(value,dict) else value if isinstance(value,str) else ""
    if "'/Game/" in path:
        path=path.split("'",1)[1].rstrip("'")
    return path.rsplit(".",1)[0] if path.startswith("/Game/") else None


def color(value, default=(255,255,255,255)):
    if not isinstance(value,dict):
        return default
    value = value.get("SpecifiedColor",value)
    if "Hex" in value:
        raw = value["Hex"]
        if len(raw) >= 6:
            rgb=raw[2:8] if len(raw)==8 else raw[:6]
            alpha=round(value.get("A",int(raw[:2],16)/255 if len(raw)==8 else 1)*255)
            return tuple(bytes.fromhex(rgb))+(alpha,)
    return tuple(round(max(0,min(1,value.get(k,1)))*255) for k in ("R","G","B","A"))


def margin(value):
    return [float(value.get(k,0)) for k in ("Left","Top","Right","Bottom")] if isinstance(value,dict) else [0,0,0,0]


def inset(rect,padding):
    x,y,w,h = rect
    l,t,r,b = margin(padding)
    return (x+l,y+t,max(0,w-l-r),max(0,h-t-b))


def canvas_rect(parent,layout,desired,auto=False):
    x,y,w,h = parent
    offsets = layout.get("Offsets",{})
    anchor = layout.get("Anchors",{})
    minimum,maximum = anchor.get("Minimum",{}),anchor.get("Maximum",{})
    ax,ay = minimum.get("X",0),minimum.get("Y",0)
    bx,by = maximum.get("X",ax),maximum.get("Y",ay)
    l,t,r,b = margin(offsets)
    width = w*(bx-ax)-l-r if bx != ax else (desired[0] if auto else r)
    height = h*(by-ay)-t-b if by != ay else (desired[1] if auto else b)
    alignment = layout.get("Alignment",{})
    return (x+w*ax+l-(width*alignment.get("X",0) if ax==bx else 0),
            y+h*ay+t-(height*alignment.get("Y",0) if ay==by else 0),
            max(0,width),max(0,height))


def align_rect(parent,desired,horizontal=0,vertical=0,padding=None):
    if isinstance(horizontal,str):
        horizontal=("Fill","Left","Center","Right").index(horizontal.split("_")[-1])
    if isinstance(vertical,str):
        vertical=("Fill","Top","Center","Bottom").index(vertical.split("_")[-1])
    x,y,w,h = inset(parent,padding or {})
    dw = w if horizontal == 0 else min(w,desired[0])
    dh = h if vertical == 0 else min(h,desired[1])
    l,t,r,b=margin(padding)
    if horizontal == 2: x = parent[0]+(parent[2]-dw)/2+l-r
    elif horizontal == 3: x += w-dw
    if vertical == 2: y = parent[1]+(parent[3]-dh)/2+t-b
    elif vertical == 3: y += h-dh
    return x,y,dw,dh


class Widgets:
    def __init__(self,folder):
        self.folder = Path(folder)
        self.catalog = json.loads((self.folder/"catalog.json").read_bytes())
        self.assets = self.catalog["assets"]
        survey = json.loads((ROOT/".local/zen/packages.json").read_bytes())
        index = json.loads((self.folder/"properties/index.json").read_bytes())
        self.widgets = {}
        self.missing = []
        for name,entry in survey.items():
            if entry["class"] == "WidgetBlueprintGeneratedClass" and name.startswith("/Game/Bacchus/"):
                status = index.get(entry["file"],{})
                if status.get("status") != "exported" or status.get("errors"):
                    raise ValueError(f"Widget properties not completely decoded: {name}")
                self.widgets[name] = json.loads((self.folder/"properties"/status["file"]).read_bytes())
        self.font = self.folder/"fonts/MiSans-Demibold.ttf"
        self.defaults={key:next((o.get("Properties",{}) for o in doc if o["Name"].startswith("Default__")),{})
                       for key,doc in self.widgets.items()}
        self.translations={}
        for name,entry in self.assets.items():
            if entry["class"] == "LocalizeTextData":
                data=json.loads((self.folder/entry["files"][0]).read_bytes())
                for key,values in data.items():
                    translated=next((v for lang,v in values.items() if lang.lower()=="zh-hans"),None)
                    if translated:self.translations[key]=translated
        self.primitives=[]
        self.warnings=[]

    def resolve(self,document,value):
        if not isinstance(value,dict): return None
        path = value.get("ObjectPath","")
        try:
            number=int(path.rsplit(".",1)[-1])
            return document[number]
        except (ValueError,IndexError):
            return None

    def slots(self,document,obj):
        result=[]
        for value in obj.get("Properties",{}).get("Slots",[]):
            slot=self.resolve(document,value)
            if slot:
                child=self.resolve(document,slot.get("Properties",{}).get("Content"))
                if child:
                    default=self.defaults.get(package_ref(child.get("Class")),{})
                    visibility=child.get("Properties",{}).get("Visibility",default.get("Visibility",""))
                    if obj["Type"]=="WidgetSwitcher" or not str(visibility).endswith("Collapsed"):
                        result.append((slot,child))
        return result

    @lru_cache(maxsize=64)
    def font_faces(self,path):
        from original_properties import Properties
        if not path: return {}
        if not hasattr(self,"font_properties"):
            self.font_properties=Properties(self.folder/"properties")
        doc=self.font_properties.package(path)
        if not doc:return {}
        composite=doc[0].get("Properties",{}).get("CompositeFont",{})
        faces={"default":composite.get("DefaultTypeface",{}),
               "fallback":composite.get("FallbackTypeface",{}).get("Typeface",{})}
        for entry in composite.get("SubTypefaces",[]):
            if entry.get("Cultures","").lower()=="zh-hans":
                faces["zh"]=entry.get("Typeface",{})
        result={}
        for lang,face in faces.items():
            for info in face.get("Fonts",[]):
                item=self.assets.get(package_ref(info["Font"].get("LocalFontFaceAsset")))
                if item:
                    result[lang]=self.folder/item["files"][0]
                    break
        return result

    def typeface(self,info,text,points):
        faces=self.font_faces(package_ref(info.get("FontObject")))
        lang="zh" if re.search(r"[\u3000-\u9fff\uff00-\uffef]",text) else "default"
        if text in ("◀","▶"):lang="fallback"
        path=faces.get(lang,faces.get("default",self.font))
        return ImageFont.truetype(str(path),max(1,round(points*96/72)))

    def desired(self,document,obj,depth=0):
        if depth>20: return (0,0)
        p=obj.get("Properties",{})
        cls=obj["Type"]
        class_path=package_ref(obj.get("Class"))
        if class_path in self.widgets:
            values={**self.defaults[class_path],**p}
            if "In Width Override" in values and "In Height Override" in values:
                return values["In Width Override"],values["In Height Override"]
            template=self.widgets[class_path]
            tree=next((x for x in template if x["Type"] == "WidgetTree" and x.get("Properties",{}).get("RootWidget")),None)
            if tree:
                root=self.resolve(template,tree["Properties"]["RootWidget"])
                return self.desired(template,root,depth+1)
        children=self.slots(document,obj)
        if cls=="WidgetSwitcher":
            index=p.get("ActiveWidgetIndex",0)
            children=children[index:index+1]
        if cls == "SizeBox":
            default=self.desired(document,children[0][1],depth+1) if children else (0,0)
            return (p.get("WidthOverride",default[0]),p.get("HeightOverride",default[1]))
        if cls in ("Image","Border"):
            brush=p.get("Brush",p.get("Background",{}))
            size=brush.get("ImageSize",{})
            if size:return size.get("X",0),size.get("Y",0)
        if cls=="Spacer":
            return tuple(p.get("Size",{}).get(k,0) for k in "XY")
        if cls in TEXT_TYPES:
            text=self.text(p)
            if not text:return (0,0)
            size=p.get("Font",{}).get("Size",24)
            font=self.typeface(p.get("Font",{}),text,size)
            lines=text.splitlines() or [""]
            return max(font.getlength(line) for line in lines),sum(font.getmetrics())*len(lines)
        sizes=[]
        for slot,child in children:
            width,height=self.desired(document,child,depth+1)
            l,t,r,b=margin(slot.get("Properties",{}).get("Padding"))
            sizes.append((width+l+r,height+t+b))
        if cls in ("VerticalBox","ScrollBox"):
            return max([x for x,y in sizes]+[0]),sum(y for x,y in sizes)
        if cls == "HorizontalBox":
            return sum(x for x,y in sizes),max([y for x,y in sizes]+[0])
        if sizes:return max(x for x,y in sizes),max(y for x,y in sizes)
        return (0,0)

    def text(self,p):
        value=p.get("Text",p.get("In Text",{}))
        if isinstance(value,str):return value
        if isinstance(value,dict):
            return self.translations.get(value.get("Key"),value.get("LocalizedString",value.get("SourceString",""))) or ""
        return ""

    def brush(self,obj,rect,brush,source):
        if str(brush.get("DrawAs","")).endswith("NoDrawType"):return
        resource=package_ref(brush.get("ResourceObject"))
        if resource:
            if resource in self.assets:
                self.primitives.append({"kind":"image","source_widget":obj["Name"],"source":source,
                    "resource":resource,"rect":list(rect),"tint":color(brush.get("TintColor")),
                    "draw_as":brush.get("DrawAs","Image"),"margin":brush.get("Margin",{})})
            else:self.warnings.append(f"Missing brush {resource}")
        elif brush.get("DrawAs","").endswith(("Box","Image","RoundedBox")):
            self.primitives.append({"kind":"rect","source_widget":obj["Name"],"source":source,
                                    "rect":list(rect),"tint":color(brush.get("TintColor"))})

    def walk(self,document,obj,rect,source,depth=0,overrides=None):
        # UMG paint transforms happen after slot arrangement. Scale the entire
        # subtree around the widget's pivot, including nested text and padding.
        p=obj.get("Properties",{})
        opacity=p.get("RenderOpacity",1)
        if opacity<=0:return
        start=len(self.primitives)
        self._walk(document,obj,rect,source,depth,overrides)
        transform=p.get("RenderTransform",{})
        pivot=p.get("RenderTransformPivot",{})
        if not transform and opacity==1:return
        for item in self.primitives[start:]:
            for i,axis in enumerate("XY"):
                centre=rect[i]+rect[i+2]*pivot.get(axis,.5)
                scale=transform.get("Scale",{}).get(axis,1)
                item["rect"][i]=centre+(item["rect"][i]-centre)*scale+transform.get("Translation",{}).get(axis,0)
                item["rect"][i+2]*=scale
                if i and item["kind"]=="text":item["size"]*=scale
            item["tint"]=(*item["tint"][:3],round(item["tint"][3]*opacity))

    def _walk(self,document,obj,rect,source,depth=0,overrides=None):
        if depth>40:
            self.warnings.append(f"Widget recursion: {source}")
            return
        obj=deepcopy(obj)
        p=obj.setdefault("Properties",{})
        if overrides:p.update(overrides)
        cls=obj["Type"]
        visibility=p.get("Visibility","")
        if isinstance(visibility,str) and visibility.endswith(("Collapsed","Hidden")):return
        if rect[2]<=0 or rect[3]<=0:return
        # Native template classes are resolved through the original class package.
        class_path=package_ref(obj.get("Class"))
        if class_path in self.widgets:
            template=self.widgets[class_path]
            tree=next((x for x in template if x["Type"] == "WidgetTree" and x.get("Properties",{}).get("RootWidget")),None)
            if tree:
                root=self.resolve(template,tree["Properties"]["RootWidget"])
                # ExposeOnSpawn text parameters are applied by the original button construction event.
                defaults=next((child.get("Properties",{}) for child in template if child["Name"].startswith("Default__")),{})
                instance=dict(defaults,**p)
                instance_text=instance.get("In Text",instance.get("InText",instance.get("ComponentText")))
                cloned=deepcopy(template)
                if instance_text or "Button Style" in instance:
                    for child in cloned:
                        cp=child.setdefault("Properties",{})
                        if child["Type"] in TEXT_TYPES and child["Name"] in ("NavText","Label","LabelText","TextBlock"):
                            if instance_text:cp["Text"]=instance_text
                            if "FontSize" in instance:cp.setdefault("Font",{})["Size"]=instance["FontSize"]
                            if "TextDefaultColor" in instance:cp["ColorAndOpacity"]={"SpecifiedColor":instance["TextDefaultColor"]}
                        elif child["Type"] in ("Button","UINavButtonBase") and "Button Style" in instance:
                            cp["WidgetStyle"]=instance["Button Style"]
                        elif child["Type"] == "SizeBox":
                            if "In Width Override" in instance:cp["WidthOverride"]=instance["In Width Override"]
                            if "In Height Override" in instance:cp["HeightOverride"]=instance["In Height Override"]
                root=cloned[template.index(root)]
                self.walk(cloned,root,rect,source+"→"+class_path,depth+1)
            return
        if cls == "Image":self.brush(obj,rect,p.get("Brush",{}),source)
        elif cls == "Border":self.brush(obj,rect,p.get("Background",{}),source)
        elif cls in ("Button","CheckBox","UINavButtonBase"):
            self.brush(obj,rect,p.get("WidgetStyle",{}).get("Normal",{}),source)
        elif cls in TEXT_TYPES:
            text=self.text(p)
            if text:
                font=p.get("Font",{})
                self.primitives.append({"kind":"text","source_widget":obj["Name"],"source":source,
                    "rect":list(rect),"text":text,"font":font,"size":font.get("Size",24),
                    "justification":p.get("Justification",0),"tint":color(p.get("ColorAndOpacity"))})
        children=self.slots(document,obj)
        if cls=="WidgetSwitcher":
            index=p.get("ActiveWidgetIndex",0)
            children=children[index:index+1]
        if cls == "CanvasPanel":
            children.sort(key=lambda pair:pair[0].get("Properties",{}).get("ZOrder",0))
        if cls in ("VerticalBox","HorizontalBox","ScrollBox"):
            horizontal=cls == "HorizontalBox"
            axis=2 if horizontal else 3
            desired=[self.desired(document,c,depth+1) for _,c in children]
            rules=[s.get("Properties",{}).get("Size",{}) for s,c in children]
            for i,(slot,_) in enumerate(children):
                l,t,r,b=margin(slot.get("Properties",{}).get("Padding"))
                dw,dh=desired[i]
                desired[i]=(dw+l+r,dh+t+b)
            automatic=sum(d[0 if horizontal else 1] for d,r in zip(desired,rules) if not str(r.get("SizeRule","")).endswith("Fill"))
            weight=sum(r.get("Value",1) for r in rules if str(r.get("SizeRule","")).endswith("Fill"))
            cursor=rect[0 if horizontal else 1]
            for (slot,child),size,rule in zip(children,desired,rules):
                props=slot.get("Properties",{})
                length=(max(0,rect[axis]-automatic)*rule.get("Value",1)/weight if weight else 0) if str(rule.get("SizeRule","")).endswith("Fill") else size[0 if horizontal else 1]
                child_rect=(cursor,rect[1],length,rect[3]) if horizontal else (rect[0],cursor,rect[2],length)
                child_rect=align_rect(child_rect,self.desired(document,child,depth+1),props.get("HorizontalAlignment",0),props.get("VerticalAlignment",0),props.get("Padding"))
                self.walk(document,child,child_rect,source,depth+1)
                cursor+=length
            return
        for slot,child in children:
            props=slot.get("Properties",{})
            desired=self.desired(document,child,depth+1)
            if slot["Type"] == "CanvasPanelSlot":
                child_rect=canvas_rect(rect,props.get("LayoutData",{}),desired,props.get("bAutoSize",False))
            else:
                default=1 if cls=="Overlay" else 2 if slot["Type"]=="ButtonSlot" else 0
                child_rect=align_rect(rect,desired,props.get("HorizontalAlignment",default),props.get("VerticalAlignment",default),props.get("Padding",p.get("Padding",{})))
            self.walk(document,child,child_rect,source,depth+1)

    @lru_cache(maxsize=12)
    def image(self,package):
        entry=self.assets[package]
        if entry["class"] == "PaperSprite":
            metadata=json.loads((self.folder/next(f for f in entry["files"] if f.endswith(".json"))).read_bytes())
            sprite=metadata["decoded"][0]
            texture=sprite["texture"]["package"]
            image=self.image(texture)
            from original_properties import Properties
            if not hasattr(self,"font_properties"):
                self.font_properties=Properties(self.folder/"properties")
            props=next((o.get("Properties",{}) for o in self.font_properties.package(package)
                        if o["Type"]=="PaperSprite"),{})
            dimension=props.get("BakedSourceDimension")
            if dimension:
                origin=props.get("BakedSourceUV",{})
                x,y=(round(origin.get(k,0)) for k in "XY")
                return image.crop((x,y,x+round(dimension["X"]),y+round(dimension["Y"])))
            u,v,r,b=sprite["uv_bounds"]
            return image.crop((round(u*image.width),round(v*image.height),round(r*image.width),round(b*image.height)))
        with Image.open(self.folder/entry["files"][0]) as im:return im.convert("RGBA")

    def render(self,primitives,canvas_size=NATIVE,output=OUTPUT):
        canvas=Image.new("RGBA",canvas_size)
        for item in primitives:
            x,y,w,h=item["rect"]
            if not all(abs(v)<100000 for v in (x,y,w,h)):continue
            w,h=max(1,min(8192,round(w))),max(1,min(8192,round(h)))
            if item["kind"] == "image":
                source=self.image(item["resource"])
                layer=source.resize((w,h),Image.Resampling.LANCZOS,box=item.get("source_rect"))
                if item["tint"] != (255,255,255,255):
                    layer=ImageChops.multiply(layer,Image.new("RGBA",layer.size,tuple(item["tint"])))
            elif item["kind"] == "rect":layer=Image.new("RGBA",(w,h),tuple(item["tint"]))
            else:
                text=re.sub(r"<[^>]*>","",item["text"])
                layer=Image.new("RGBA",(w,h))
                font=self.typeface(item["font"],text,item["size"])
                draw=ImageDraw.Draw(layer)
                bounds=draw.textbbox((0,0),text,font=font)
                width=bounds[2]-bounds[0]
                just=item["justification"]
                tx=(w-width)/2 if just in (1,"ETextJustify::Center") else w-width if just in (2,"ETextJustify::Right") else 0
                draw.text((tx,(h-bounds[3]-bounds[1])/2),text,font=font,fill=tuple(item["tint"]))
            canvas.alpha_composite(layer,(round(x),round(y)))
        return canvas.resize(output,Image.Resampling.LANCZOS)

    def compile(self,out):
        out=Path(out)
        out.mkdir(parents=True,exist_ok=True)
        records=[]
        report={}
        for name,document in sorted(self.widgets.items()):
            self.primitives=[]
            self.warnings=[]
            tree=next((x for x in document if x["Type"] == "WidgetTree" and x.get("Properties",{}).get("RootWidget")),None)
            if tree:
                root=self.resolve(document,tree["Properties"]["RootWidget"])
                self.walk(document,root,(0,0,*NATIVE),name)
            key=key_hash(name)
            filename=f"widget_{key:08x}"
            image=self.render(self.primitives)
            image.save(out/(filename+".png"))
            (out/(filename+".t3s")).write_text(f"-f rgba4 -z lzss {filename}.png\n",encoding="ascii")
            records.append((key,filename))
            alias=name.rsplit("/",1)[-1]
            records.append((key_hash(alias),filename))
            report[name]={"source_canvas":NATIVE,"output":OUTPUT,"file":filename+".png",
                "primitives":self.primitives,"warnings":sorted(set(self.warnings)),
                "source_document_sha256":hashlib.sha256(json.dumps(document,sort_keys=True).encode()).hexdigest(),
                "runtime_bindings":"Blueprint state/event bindings are not evaluated by static template rendering."}
        records.sort()
        if len({key for key,_ in records}) != len(records):raise ValueError("Widget ID hash collision")
        (out/"index.bin").write_bytes(struct.pack("<8sI",b"PGSDWG01",len(records))+
             b"".join(struct.pack("<I32s",key,filename.encode()) for key,filename in records))
        (out/"layouts.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
        print(f"Original UMG: {len(report)} templates, {sum(len(v['primitives']) for v in report.values())} source primitives")
        return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog",type=Path,default=ROOT/".local/original-full")
    parser.add_argument("--out",type=Path,default=ROOT/".local/original-full/ui/widgets")
    args=parser.parse_args()
    Widgets(args.catalog).compile(args.out)


if __name__ == "__main__":main()
