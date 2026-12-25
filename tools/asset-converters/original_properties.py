"""Resolve checked JSON exports by their original package/export identifiers."""
from functools import lru_cache
import json
from pathlib import Path


class Properties:
    def __init__(self, folder):
        self.folder=Path(folder)
        self.index=json.loads((self.folder / "index.json").read_text(encoding="utf8"))
        self.packages={}
        for path,record in self.index.items():
            if "/Content/" not in path:
                continue
            prefix,tail=path.split("/Content/",1)
            mount="/Engine/" if prefix=="Engine" else "/"+prefix.rsplit("/",1)[-1]+"/" if "/Plugins/" in prefix else "/Game/"
            self.packages[mount+tail.rsplit(".",1)[0]]=record

    @lru_cache(maxsize=512)
    def package(self, name):
        record=self.packages.get(name)
        if not record or record.get("status") not in ("exported","complete"):
            return []
        return json.loads((self.folder / record["file"]).read_text(encoding="utf8"))

    def object(self, reference):
        path=reference.get("ObjectPath") if isinstance(reference,dict) else reference
        if not path:
            return None
        package,_,index=path.rpartition(".")
        objects=self.package(package if index.isdigit() else path)
        if index.isdigit():
            return objects[int(index)] if int(index)<len(objects) else None
        return next((item for item in objects if item.get("Name")==path.rsplit("/",1)[-1]),None)

    def inherited(self, obj, depth=0):
        if not obj or depth>16:
            return {}
        result=self.inherited(self.object(obj.get("Template")),depth+1) if obj.get("Template") else {}
        result.update(obj.get("Properties",{}))
        return result


def package_path(reference):
    path=reference.get("ObjectPath","") if isinstance(reference,dict) else reference or ""
    package,_,tail=path.rpartition(".")
    return package if tail.isdigit() else path
