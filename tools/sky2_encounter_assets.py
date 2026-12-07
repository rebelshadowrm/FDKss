"""Join copied Sky2 MonsterSettingParam records to named Scene placements."""

import argparse
import hashlib
import json
from pathlib import Path

import fdk_json
import table_inspect


def join_placements(scene, records):
    if not isinstance(scene, dict) or not isinstance(scene.get("Actor"), list):
        raise ValueError("Expected a Sky2 Scene Actor array")

    areas = []
    by_name = {}
    for index, actor in enumerate(scene["Actor"]):
        if not isinstance(actor, dict):
            raise ValueError("Expected an object in the Scene Actor array")
        if actor.get("type") != "MonsterArea":
            continue
        name, position = actor.get("name"), actor.get("translation")
        if (not isinstance(name, str) or not name or not isinstance(position, dict)
                or any(type(position.get(axis)) not in (float, int) for axis in "xyz")):
            raise ValueError("MonsterArea is missing its stored name or translation")
        row = dict(actor_index=index, name=name, translation=[position[axis] for axis in "xyz"])
        for key in ("id", "scale", "shape", "flag", "navi_name"):
            if key in actor:
                row[key] = actor[key]
        areas.append(row)
        by_name.setdefault(name, []).append(index)

    settings = []
    for index, record in enumerate(records):
        fields = record.get("fields")
        if (not isinstance(fields, dict) or any(
                key not in fields or (fields[key] is not None and not isinstance(fields[key], str))
                for key in ("battle", "string1"))):
            raise ValueError("Expected decoded MonsterSettingParam name fields")
        candidates = by_name.get(fields["battle"], [])
        state = "unique" if len(candidates) == 1 else "ambiguous" if candidates else "unmatched"
        settings.append(dict(table_index=index, actor_template=fields["string1"], area_name=fields["battle"],
                             state=state, actor_indices=list(candidates), fields=fields))
    return dict(areas=areas, settings=settings)


def bounded_bytes(path, limit):
    with path.open("rb") as file:
        data = file.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Copied asset exceeds the decoder's input limit")
    return data


def inspect(scene_path, table_path):
    scene_bytes = bounded_bytes(scene_path, fdk_json.MAX_SIZE)
    table_bytes = bounded_bytes(table_path, table_inspect.MAX_SIZE)
    schemas, manifest = table_inspect.load_game_schemas("sky2")
    table = table_inspect.decode(table_bytes, schemas, "sky2", manifest)
    if len(table["headers"]) != 1:
        raise ValueError("Expected one Sky2 MonsterSettingParam section")
    section = table["headers"][0]
    schema = section.get("schema") or {}
    if (section["name"], section["status"], schema.get("variant")) != (
            "MonsterSettingParam", "decoded", "FALCOM_PC_SORA2"):
        raise ValueError("Expected the pinned Sky2 MonsterSettingParam layout")

    result = join_placements(fdk_json.decode(scene_bytes), section["records"])
    return dict(format="fdkss.sky2.encounter-assets", version=1, game="sky2",
                scene_sha256=hashlib.sha256(scene_bytes).hexdigest(), table_sha256=table["input_sha256"],
                section_schema=schema, **result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene", type=Path, help="Copied binary Scene resource with MonsterArea Actors")
    parser.add_argument("monster_table", type=Path, help="Copied t_mon_*.tbl from the same Sky2 map")
    parser.add_argument("--output", type=Path, required=True, help="New JSON report")
    args = parser.parse_args()
    try:
        result = inspect(args.scene, args.monster_table)
        with args.output.open("x", encoding="utf-8") as file:
            json.dump(result, file, ensure_ascii=False, allow_nan=False, indent=2)
            file.write("\n")
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, str(error) + "\n")
    print(f"Inspected {len(result['areas'])} placements and {len(result['settings'])} settings.")


if __name__ == "__main__":
    main()
