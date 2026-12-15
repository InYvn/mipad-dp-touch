"""Small, versioned local workspace file. Never overwrite unreadable data."""
import json
import os
from pathlib import Path
import stat
import tempfile

from .layout import Refused
from .workspace import Member, Plan, valid_name


MAX_PLANS = 12
MAX_BYTES = 65536


def _distinct(pairs):
    fields = dict(pairs)
    if len(fields)!=len(pairs):
        raise ValueError("duplicate key")
    return fields


def _member(data):
    if type(data) is not dict or set(data) != {"bundle","name","side","box"}:
        raise ValueError("invalid window")
    box = data["box"]
    return Member(data["bundle"],data["name"],data["side"],
                  tuple(box) if isinstance(box,list) else box)


def _decode(raw):
    if raw is None:
        return {}
    data = json.loads(raw.decode("utf-8"),object_pairs_hook=_distinct)
    if (type(data) is not dict or set(data)!={"version","plans"}
            or type(data["version"]) is not int or data["version"]!=1
            or type(data["plans"]) is not list or len(data["plans"]) > MAX_PLANS):
        raise ValueError("unknown format")
    result = {}
    for item in data["plans"]:
        if (type(item) is not dict or set(item)!={"name","members","tiled"}
                or not valid_name(item["name"],24) or item["name"] in result
                or type(item["members"]) is not list or not item["members"]):
            raise ValueError("invalid workspace")
        result[item["name"]] = Plan(tuple(_member(m) for m in item["members"]),item["tiled"])
    return result


def _encode(plans):
    items = []
    for name,plan in plans.items():
        members = [dict(bundle=m.bundle,name=m.name,side=m.side,box=m.box) for m in plan.members]
        items.append(dict(name=name,tiled=plan.tiled,members=members))
    raw = json.dumps(dict(version=1,plans=items),ensure_ascii=False,allow_nan=False,
                     separators=(",",":")).encode("utf-8")
    if len(raw)>MAX_BYTES or _decode(raw)!=plans:
        raise Refused("工作区无法保存，请检查应用和名称。")
    return raw


def _read(path):
    try:
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        fd = os.open(path,flags)
    except FileNotFoundError:
        return None
    with os.fdopen(fd,"rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size>MAX_BYTES:
            raise ValueError("bad file")
        data = stream.read(MAX_BYTES+1)
        if len(data)>MAX_BYTES:
            raise ValueError("oversized")
        return data


class Library:
    def __init__(self,directory):
        self.path = Path(directory)/"workspaces.json"
        try:
            self.raw = _read(self.path)
            self.plans = _decode(self.raw)
        except (ValueError,OSError,RecursionError,Refused) as e:
            raise Refused("无法读取本地工作区，已保留原文件。") from e

    def save(self,name,plan,*,replacing=None):
        if not valid_name(name,24) or not isinstance(plan,Plan) or not plan.members:
            raise Refused("请选应用并填写 1–24 字的名称。")
        if name in self.plans and name!=replacing:
            raise Refused("名称已存在，请换一个名称。")
        if replacing is not None and replacing not in self.plans:
            raise Refused("找不到原工作区，请重新选择。")
        plans = {k:v for k,v in self.plans.items() if k!=replacing}
        if len(plans)>=MAX_PLANS:
            raise Refused("已保存 12 个工作区，请先移除一个。")
        self._commit({name:plan,**plans})

    def delete(self,name):
        if name not in self.plans:
            raise Refused("找不到要移除的工作区。")
        self._commit({k:v for k,v in self.plans.items() if k!=name})

    def _commit(self,plans):
        # Save first, then publish the new in-memory selection. No metadata,
        # undo history, paths or window titles are persisted with a layout.
        tmp = None
        try:
            raw = _encode(plans)
            with tempfile.NamedTemporaryFile(dir=self.path.parent,prefix=".workspace-",
                                             delete=False) as f:
                tmp = f.name
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            if _read(self.path)!=self.raw:
                raise Refused("文件已在其他地方更改，请重启 App 后再试。")
            os.replace(tmp,self.path)
            tmp = None
            self.plans,self.raw = plans,raw
        except (OSError,ValueError,RecursionError) as e:
            raise Refused("工作区未能写入，已保留原文件。") from e
        finally:
            if tmp is not None:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
