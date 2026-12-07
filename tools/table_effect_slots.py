"""Inventory serialized Kyoto ItemParam effect slots without gameplay labels."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

import table_inspect


def inventory(data, *, game, effect_id=None, schemas_root=None):
    if game != 'kyoto':
        raise ValueError('Effect-slot inventory currently requires the kyoto profile')
    if effect_id is not None and (type(effect_id) is not int or not 0 <= effect_id <= 0xffffffff):
        raise ValueError('Expected unsigned 32-bit raw effect ID')
    schemas, pin = table_inspect.load_game_schemas(game, schemas_root)
    inspected = table_inspect.decode(data, schemas, game, pin, strict_schema=False)
    sections = [h for h in inspected['headers'] if h['name'] == 'ItemParam']
    if not sections:
        raise ValueError('No ItemParam directory section')
    rows=[]
    counts=Counter()
    records=0
    identities=[]
    for header in sections:
        if header['status'] != 'decoded':
            raise ValueError('ItemParam requires a decoded same-game schema')
        identity=header['schema']
        if (identity.get('source'), identity.get('explicit_game'), header['record_size']) != ('KuroTools','Kyoto',176):
            raise ValueError('Unsupported ItemParam effect-slot schema')
        identities.append(dict(directory_index=header['directory_index'], schema=identity))
        for record_index,record in enumerate(header['records']):
            fields=record['fields']
            effects=fields.get('effects')
            if not isinstance(effects,list) or len(effects)!=5:
                raise ValueError('Expected five serialized effect slots')
            records+=1
            for slot,effect in enumerate(effects,1):
                if set(effect)!={'id','value1','value2','value3'}:
                    raise ValueError('Unsupported serialized effect-slot fields')
                counts[effect['id']]+=1
                if effect_id is None or effect['id']==effect_id:
                    rows.append(dict(directory_index=header['directory_index'],
                        name_occurrence=header['name_occurrence'], record_index=record_index,
                        item_id=fields['id'], slot=slot, effect=dict(effect)))
    return dict(format='fdkss.table_effect_slots', version=1, game=game,
        input_sha256=hashlib.sha256(data).hexdigest(), schemas=identities,
        records=records, total_slots=sum(counts.values()), selected_slots=len(rows),
        effect_id_filter=effect_id,
        raw_id_counts=[dict(id=key,slots=counts[key]) for key in sorted(counts)], rows=rows,
        runtime_semantics_verified=False,
        limits='Raw serialized IDs and schema annotations only. Slot numbers are one-based; record/directory indices are zero-based. Repeated IDs are not merged into item identities. No damage/healing or runtime attribution is inferred.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('table',type=Path)
    parser.add_argument('--game',choices=['kyoto'],required=True)
    parser.add_argument('--effect-id',type=int,help='Select this raw unsigned ID, including zero')
    parser.add_argument('--output',type=Path,required=True,help='New JSON output file')
    parser.add_argument('--schemas',type=Path)
    args=parser.parse_args()
    try:
        if args.output.exists() or args.output.is_symlink():
            raise ValueError('Expected new output path')
        if args.table.stat().st_size>table_inspect.MAX_SIZE:
            raise ValueError('File exceeds table budget')
        data=args.table.read_bytes()
        report=inventory(data,game=args.game,effect_id=args.effect_id,schemas_root=args.schemas)
        if args.table.read_bytes()!=data:
            raise ValueError('Table input changed during inventory')
        args.output.parent.mkdir(parents=True,exist_ok=True)
        with args.output.open('x',encoding='utf-8') as stream:
            stream.write(json.dumps(report,indent=2)+'\n')
    except (ValueError,OSError) as error:
        parser.exit(1,str(error)+'\n')
    print(f"Inventoried {report['total_slots']} slots; selected {report['selected_slots']}: {args.output}")


if __name__=='__main__':main()
