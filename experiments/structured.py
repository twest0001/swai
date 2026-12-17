"""Conservative three-way mapping merge, for historical evaluation only."""
import json


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key")
    return result


def mapping_merge(ext, blobs):
    if ext not in (".json", ".yaml", ".yml"):
        return None
    try:
        if ext == ".json":
            docs = [json.loads(b, object_pairs_hook=unique) for b in blobs]
            dump = lambda doc: json.dumps(doc, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        else:
            import yaml
            # Only canonical safe data. Round-trip check rejects comments, anchors,
            # directives, multiple documents, duplicate keys and Unity headers.
            if any(b"!u!" in b or b"%YAML" in b or b"&" in b or b"*" in b for b in blobs):
                return None
            try:
                docs = [yaml.safe_load(b) for b in blobs]
            except yaml.YAMLError:
                return None
            dump = lambda doc: yaml.safe_dump(doc, sort_keys=False, allow_unicode=True)
        if not all(type(d) is dict and dump(d).encode() == b for d,b in zip(docs, blobs)):
            return None
        base, left, right = docs
        if not (base.keys() <= left.keys() and base.keys() <= right.keys()):
            return None
        out = dict(left)
        for key in right:
            if key in base and dump(base[key]) == dump(right[key]):
                continue
            if key in left and (key not in base or dump(base[key]) != dump(left[key])):
                return None
            out[key] = right[key]
        return dump(out).encode()
    except (ValueError, TypeError, RecursionError, UnicodeError):
        return None
