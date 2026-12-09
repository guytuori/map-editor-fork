#!/usr/bin/env python3
"""
Split a Total Editor 3 map (.te3) in two along the Z axis.

    python te3_split_z.py <map.te3> <z>

Writes <map>_1.te3 next to the input with every block and entity whose Z cell is less than <z>, and <map>_2.te3
with everything from <z> on (<z> is the first Z that no longer has blocks in _1 - the "z:" number Total Editor's
cursor shows). Both halves keep the full map size, so exported and placed at the same position in Unity they line
up exactly - the same as selecting one side in Total Editor and deleting it. Each half only lists the shapes and
textures it still uses (like Total Editor does when it saves), so each export is smaller.

Existing _1 / _2 files are overwritten. Standard library only - no pip installs needed.
"""
import base64
import json
import os
import struct
import sys

INT16_MAX = 32767
TILE = struct.Struct('<hhhBB')      # shape, texture 1, texture 2, yaw, pitch
RUN = struct.Struct('<h')


def read_tiles(tiles):
    """Yields (cell index, shape, tex1, tex2, yaw, pitch) for every block, in cell order."""
    data = base64.b64decode(tiles['data'])
    pos = 0
    cell = 0
    while pos < len(data):
        (value,) = RUN.unpack_from(data, pos)
        if value < 0:
            cell += -value
            pos += 2
            continue
        shape, tex1, tex2, yaw, pitch = TILE.unpack_from(data, pos)
        pos += TILE.size
        yield cell, shape, tex1, tex2, yaw, pitch
        cell += 1


def write_tiles(blocks, cell_count):
    """
    Encodes blocks [(cell, shape, tex1, tex2, yaw, pitch), ...] (in cell order) exactly the way Total Editor's
    TileGrid::GetTileDataBase64 does: empty cells as runs of at most 32767, and the last cell always closing the data.
    """
    out = bytearray()
    run = 0

    def add_empty(count):
        nonlocal run
        while count > 0:
            if run < INT16_MAX:
                take = min(count, INT16_MAX - run)
                run += take
                count -= take
            else:
                out.extend(RUN.pack(-INT16_MAX))
                run = 1
                count -= 1

    next_cell = 0
    last = cell_count - 1
    for cell, shape, tex1, tex2, yaw, pitch in blocks:
        add_empty(cell - next_cell)
        if run > 0:
            # (Total Editor counts the last cell into the run even when it has a block - copied as is.)
            out.extend(RUN.pack(-(run + 1 if cell == last else run)))
            run = 0
        out.extend(TILE.pack(shape, tex1, tex2, yaw, pitch))
        next_cell = cell + 1

    if next_cell <= last:
        # Empty cells up to (not including) the last one, then the last cell closes the run.
        add_empty(last - next_cell)
        if run > 0:
            out.extend(RUN.pack(-(run + 1)))
    return base64.b64encode(bytes(out)).decode('ascii')


def half(doc, blocks, keep_cell, keep_entity):
    tiles = doc['tiles']
    kept = [b for b in blocks if keep_cell(b[0])]

    # Only the shapes and textures this half still uses, in their original order (as Total Editor saves).
    used_shapes = sorted({b[1] for b in kept})
    used_textures = sorted({t for b in kept for t in (b[2], b[3]) if t >= 0})
    shape_map = {old: new for new, old in enumerate(used_shapes)}
    texture_map = {old: new for new, old in enumerate(used_textures)}
    remapped = [(cell, shape_map[shape], texture_map.get(t1, t1), texture_map.get(t2, t2), yaw, pitch)
                for cell, shape, t1, t2, yaw, pitch in kept]

    out = {}
    for key, value in doc.items():                      # same key order as the original file
        if key == 'ents':
            out[key] = [e for e in value if keep_entity(e)]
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
    return out, len(kept), len(out.get('ents', []))


def main(argv):
    if len(argv) != 3:
        print(__doc__.strip())
        return 2
    path = argv[1]
    try:
        split_z = int(argv[2])
    except ValueError:
        print(f"The Z value must be a whole number (the cell, as Total Editor's cursor shows it), not '{argv[2]}'.")
        return 2

    with open(path, 'r', encoding='utf-8') as f:
        doc = json.load(f)
    tiles = doc['tiles']
    width, length = tiles['width'], tiles['length']
    if not 0 < split_z < length:
        print(f"Z {split_z} is outside the map (it's 0 to {length - 1} along Z), so one half would be empty.")
        return 2

    blocks = list(read_tiles(tiles))
    cell_z = lambda cell: (cell // width) % length            # cell = x + z*width + y*width*length

    def entity_z(entity):
        return int(entity['position'][2] // 2)                # entities sit at cell centres, 2 m per cell

    base, ext = os.path.splitext(path)
    results = []
    for suffix, keep_cell, keep_entity in (
            ('_1', lambda c: cell_z(c) < split_z, lambda e: entity_z(e) < split_z),
            ('_2', lambda c: cell_z(c) >= split_z, lambda e: entity_z(e) >= split_z)):
        out, block_count, entity_count = half(doc, blocks, keep_cell, keep_entity)
        out_path = base + suffix + (ext or '.te3')
        with open(out_path, 'w', encoding='utf-8', newline='') as f:
            json.dump(out, f, separators=(',', ':'), ensure_ascii=False)
        results.append((out_path, block_count, entity_count, len(out['tiles']['shapes']), len(out['tiles']['textures'])))

    print(f"Split {os.path.basename(path)} at Z {split_z} ({len(blocks)} blocks, {len(doc.get('ents', []))} entities):")
    for out_path, block_count, entity_count, shape_count, texture_count in results:
        print(f"  {os.path.basename(out_path)}: {block_count} blocks, {entity_count} entities, "
              f"{shape_count} shapes, {texture_count} textures")
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
