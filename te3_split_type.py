#!/usr/bin/env python3
"""
Split a Total Editor 3 map (.te3) into separate maps by block type (texture).

    python te3_split_type.py <map.te3>

Writes, next to the input:
    <map>_water.te3   every water block      (water_1 / water_2 - for a Water object in Unity)
    <map>_ice.te3     every ice block        (ice - for the slippery object)
    <map>_base.te3    everything else, with holes where those blocks were, plus ALL the entities
                      (hole markers, pickups, item boxes... - they must only be in one of the exports)

A block goes to a type if either of its two textures is one of that type's textures; water wins over ice. All three
keep the full map size, so their exports line up exactly when placed at the same position in Unity (like the
Dinosaur Zoo's pond). Each lists only the shapes and textures it uses. A type with no blocks isn't written (and an
old file of that name is left alone). Existing files are overwritten.

To add a type later (e.g. wet slippery metal for the sea base), add a line to TYPES below. Standard library only.
"""
import fnmatch
import json
import os
import sys

from te3_split_z import read_tiles, write_tiles

# (suffix, texture file names) - checked in this order, so a block with textures of two types goes to the first.
# Names are matched against the texture's file name, ignoring case; * is a wildcard.
TYPES = [
    ('water', ['water_*.png', 'water.png']),
    ('ice', ['ice.png']),
]
BASE_SUFFIX = 'base'


def texture_types(texture_paths):
    """For each texture index, the TYPES entry it belongs to (or None)."""
    result = []
    for path in texture_paths:
        name = os.path.basename(path).lower()
        found = None
        for suffix, patterns in TYPES:
            if any(fnmatch.fnmatchcase(name, p.lower()) for p in patterns):
                found = suffix
                break
        result.append(found)
    return result


def build(doc, blocks, with_entities):
    """A copy of the map with only these blocks (shapes/textures pruned and renumbered), same size and key order."""
    tiles = doc['tiles']
    used_shapes = sorted({b[1] for b in blocks})
    used_textures = sorted({t for b in blocks for t in (b[2], b[3]) if t >= 0})
    shape_map = {old: new for new, old in enumerate(used_shapes)}
    texture_map = {old: new for new, old in enumerate(used_textures)}
    remapped = [(cell, shape_map[shape], texture_map.get(t1, t1), texture_map.get(t2, t2), yaw, pitch)
                for cell, shape, t1, t2, yaw, pitch in blocks]

    out = {}
    for key, value in doc.items():
        if key == 'ents':
            out[key] = list(value) if with_entities else []
        elif key == 'tiles':
            new_tiles = {}
            for tkey, tvalue in tiles.items():
                if tkey == 'data':
                    new_tiles[tkey] = write_tiles(remapped, tiles['width'] * tiles['height'] * tiles['length'])
                elif tkey == 'shapes':
                    new_tiles[tkey] = [tiles['shapes'][i] for i in used_shapes]
                elif tkey == 'textures':
                    new_tiles[tkey] = [tiles['textures'][i] for i in used_textures]
                else:
                    new_tiles[tkey] = tvalue
            out[key] = new_tiles
        else:
            out[key] = value
    return out


def main(argv):
    if len(argv) != 2:
        print(__doc__.strip())
        return 2
    path = argv[1]
    with open(path, 'r', encoding='utf-8') as f:
        doc = json.load(f)
    tiles = doc['tiles']
    kinds = texture_types(tiles['textures'])

    groups = {suffix: [] for suffix, _ in TYPES}
    groups[BASE_SUFFIX] = []
    order = [suffix for suffix, _ in TYPES]
    for block in read_tiles(tiles):
        tex_kinds = {kinds[t] for t in (block[2], block[3]) if 0 <= t < len(kinds)}
        target = next((s for s in order if s in tex_kinds), BASE_SUFFIX)
        groups[target].append(block)

    base, ext = os.path.splitext(path)
    ext = ext or '.te3'
    total = sum(len(g) for g in groups.values())
    print(f"Split {os.path.basename(path)} by type ({total} blocks, {len(doc.get('ents', []))} entities):")
    for suffix in order + [BASE_SUFFIX]:
        out_path = f"{base}_{suffix}{ext}"
        blocks = groups[suffix]
        if not blocks and suffix != BASE_SUFFIX:
            print(f"  {os.path.basename(out_path)}: no {suffix} blocks - not written")
            continue
        out = build(doc, blocks, with_entities=(suffix == BASE_SUFFIX))
        with open(out_path, 'w', encoding='utf-8', newline='') as f:
            json.dump(out, f, separators=(',', ':'), ensure_ascii=False)
        print(f"  {os.path.basename(out_path)}: {len(blocks)} blocks, {len(out['ents'])} entities, "
              f"{len(out['tiles']['shapes'])} shapes, {len(out['tiles']['textures'])} textures")
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
