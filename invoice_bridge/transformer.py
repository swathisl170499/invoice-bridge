"""Deterministic source JSON to XML mapping with one-level repeated groups."""
import re
from xml.etree import ElementTree as ET
from .catalog import NAMESPACES

NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]*")


def tag(name):
    if ":" in name:
        prefix,local = name.split(":",1)
        if prefix not in NAMESPACES or not NAME.fullmatch(local):
            raise ValueError("Unknown namespace or invalid XML name: "+name)
        return "{"+NAMESPACES[prefix]+"}"+local
    if not NAME.fullmatch(name): raise ValueError("Invalid XML name: "+name)
    return name


def path_parts(path):
    if not isinstance(path,str) or not path.startswith("/") or len(path)>300:
        raise ValueError("Target paths must be absolute XML paths.")
    parts = path[1:].split("/")
    if not parts or len(parts)>30 or any(not p for p in parts):
        raise ValueError("Invalid target path.")
    for i,p in enumerate(parts):
        if p.startswith("@"):
            if i != len(parts)-1 or i == 0: raise ValueError("Attributes must be terminal.")
            tag(p[1:])
        else: tag(p)
    return parts


def check_mapping(mapping):
    if not isinstance(mapping,list) or len(mapping)>500: raise ValueError("Source mapping must contain at most 500 entries.")
    seen, root, groups = set(), None, {}
    for entry in mapping:
        if not isinstance(entry,dict): raise ValueError("Invalid source mapping entry.")
        path = entry.get("path")
        parts = path_parts(path)
        if root is None: root = parts[0]
        if parts[0] != root or path in seen: raise ValueError("Mappings require a single root and unique target paths.")
        seen.add(path)
        if ("source" in entry) == ("value" in entry): raise ValueError("Specify exactly one source or value.")
        source = entry.get("source","")
        if not isinstance(source,str) or len(source)>300 or source.count("[]")>1:
            raise ValueError("Invalid source path.")
        if "source" in entry and not source: raise ValueError("Source path is required.")
        if "value" in entry and not isinstance(entry["value"],(str,int,float,bool)):
            raise ValueError("Constant values must be scalar.")
        repeat = entry.get("repeat","")
        if "[]" in source:
            if not isinstance(repeat,str) or not repeat or not path.startswith(repeat+"/"):
                raise ValueError("Array sources require a target repeat path.")
            group = source.split("[]",1)[0]
            if repeat in groups and groups[repeat] != group:
                raise ValueError("A repeat path must use one source array.")
            groups[repeat] = group
            rp = path_parts(repeat)
            if len(rp)<2 or rp[-1].startswith("@"): raise ValueError("Invalid repeat path.")
        elif repeat: raise ValueError("Repeat requires an array source path.")
    for entry in mapping:
        for repeat in groups:
            if entry["path"].startswith(repeat+"/") and entry.get("repeat") != repeat:
                raise ValueError("Every field within a repeated group must use the same source array.")
    return mapping


def get_value(obj, path):
    for key in path.split(".") if path else []:
        if not isinstance(obj,dict) or key not in obj: raise ValueError("Missing source field: "+path)
        obj = obj[key]
    return obj


def to_xml(source, mapping):
    if not isinstance(source,dict): raise ValueError("Source must be a JSON object.")
    check_mapping(mapping)
    if not mapping: raise ValueError("This revision has no source mapping.")
    for prefix,uri in NAMESPACES.items(): ET.register_namespace("" if prefix=="ubl" else prefix,uri)
    root = ET.Element(tag(path_parts(mapping[0]["path"])[0]))
    nodes = {}
    assigned = set()
    for entry in mapping:
        parts = path_parts(entry["path"])
        source_path = entry.get("source","")
        repeat = entry.get("repeat","")
        if "[]" in source_path:
            group,tail = source_path.split("[]",1)
            values = get_value(source,group)
            if not isinstance(values,list) or len(values)>1000: raise ValueError("Repeated source must be an array of at most 1000 objects.")
            values = [get_value(v,tail.lstrip(".")) for v in values]
        else:
            values = [get_value(source,source_path) if "source" in entry else entry["value"]]
        for index,value in enumerate(values):
            if value is None or not isinstance(value,(str,int,float,bool)):
                raise ValueError("Mapped values must be non-null scalars.")
            node = root
            for pos,part in enumerate(parts[1:],1):
                if part.startswith("@"):
                    node.set(tag(part[1:]),str(value))
                    break
                prefix = "/"+"/".join(parts[:pos+1])
                group_index = index if repeat and (prefix == repeat or prefix.startswith(repeat+"/")) else -1
                key = (prefix,group_index)
                if key not in nodes: nodes[key] = ET.SubElement(node,tag(part))
                node = nodes[key]
            else:
                key = (entry["path"],index)
                if key in assigned: raise ValueError("Duplicate XML value.")
                assigned.add(key)
                node.text = str(value).lower() if isinstance(value,bool) else str(value)
    return ET.tostring(root,encoding="unicode")
